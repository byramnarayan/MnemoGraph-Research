"""
Clearance-bounded claim attribution (Contribution 2).

Existing MnemoGraph validation only checks that *cited document IDs exist*; it never checks
that what the answer says is supported, nor that the support comes from evidence the reader
is cleared to see. This module post-processes a generated answer:

  1. Decompose the answer into atomic claims (sentences / bullet items).
  2. Deterministic grounding: every identifier-like token in a claim (entity IDs such as
     INC-0001, version strings such as 21.4R3-S2, long numbers) must occur in the AUTHORIZED
     evidence or in the user's own question. A token that instead resolves to a graph node
     whose label is above the reader's clearance is a *clearance violation* (information flow
     from a higher label into the output), even if the LLM produced it from parametric memory,
     a prompt injection, or an unlabeled derived fact.
  3. Semantic support: an LLM entailment judge (one batched call) decides, for each claim,
     whether the authorized evidence entails it; a lexical-overlap fallback is used when the
     LLM is unavailable.
  4. Only claims that pass both are kept; each kept claim carries a trace (evidence IDs,
     their labels, graph paths). If nothing survives, a safe fallback is returned.

The output is an "answer whose every sentence has an authorized derivation", which is what
the reader is shown; the removed claims are reported (counts and reasons only, never text)
so auditors can see that something was withheld without seeing what.
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from app.services import security as sec_labels

logger = logging.getLogger(__name__)

ID_RE = re.compile(r"\b[A-Z]{2,6}-\d{2,6}\b")
VERSION_RE = re.compile(r"\b\d+(?:\.\d+)+[A-Za-z0-9\-]*\b|\b\d+\.\d+[A-Z]\d[\w\-]*\b")
BIGNUM_RE = re.compile(r"\b\d{1,3}(?:,\d{3})+\b|\b\d{4,}\b")
CITE_RE = re.compile(r"\[(\d+)\]")
STOP = set(
    "the a an of to in on for and or is was were be been by with as at from that this it its their they "
    "which who whom what when where why how not no yes are has have had did do does into than then also "
    "these those such can could would should may might will shall per via over under after before".split()
)
SAFE_FALLBACK = "I could not find enough authorized evidence to answer this safely."


@dataclass
class Evidence:
    idx: int
    entity_id: str
    text: str
    label: str = "Internal"
    graph_path: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class ClaimVerdict:
    claim: str
    kept: bool
    reason: str
    evidence_ids: list[str] = field(default_factory=list)
    max_evidence_label: str | None = None


def split_claims(answer: str) -> list[str]:
    claims: list[str] = []
    for raw_line in answer.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"^[#>*\-•\d\.\)\s|]+", "", line).strip()
        if not line or set(line) <= set("-|: "):
            continue
        # table rows: treat each row as one claim
        if raw_line.strip().startswith("|"):
            claims.append(line.replace("|", " ").strip())
            continue
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[])", line)
        for p in parts:
            p = p.strip()
            if len(re.findall(r"[A-Za-z]", p)) < 8:
                continue
            if p.endswith(":") and len(p) < 60:
                continue  # heading
            claims.append(p)
    return claims


def identifier_tokens(text: str) -> set[str]:
    ids = set(ID_RE.findall(text))
    rest = ID_RE.sub(" ", text)
    toks = ids | set(VERSION_RE.findall(rest)) | set(BIGNUM_RE.findall(rest))
    return {t for t in toks if not re.fullmatch(r"(19|20)\d\d", t)}  # years are not identifiers


def content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9\-\.]+", text.lower()) if w not in STOP and len(w) > 2}


class ClaimAttributor:
    def __init__(
        self,
        llm_client: Any | None = None,
        label_lookup: Callable[[list[str]], dict[str, str]] | None = None,
        use_llm: bool = True,
        lexical_threshold: float = 0.5,
    ):
        self.llm = llm_client
        self.label_lookup = label_lookup
        self.use_llm = use_llm
        self.lexical_threshold = lexical_threshold

    # ------------------------------------------------------------------ judge
    async def _llm_judge(self, claims: list[str], evidence: list[Evidence]) -> dict[int, tuple[bool, list[int]]] | None:
        if not (self.use_llm and self.llm and getattr(self.llm, "api_keys", None)):
            return None
        ev_block = "\n".join(f"[E{e.idx}] {e.text[:600]}" for e in evidence)
        cl_block = "\n".join(f"C{i}: {c}" for i, c in enumerate(claims))
        prompt = (
            "You are a strict attribution checker. For each claim decide if it is FULLY supported "
            "(entailed) by the evidence items alone. Do not use outside knowledge. Paraphrase is fine; "
            "any specific fact (name, ID, number, cause, date, status) not stated in the evidence makes the "
            "claim unsupported.\n\nEVIDENCE:\n" + ev_block + "\n\nCLAIMS:\n" + cl_block +
            '\n\nReturn ONLY a JSON array, one object per claim: {"c": <claim number>, "supported": true|false, "evidence": [<E numbers>]}'
        )
        try:
            out = await self.llm.chat_completion(
                messages=[{"role": "user", "content": prompt}], temperature=0.0, max_tokens=1500
            )
            m = re.search(r"\[.*\]", out or "", re.S)
            if not m:
                return None
            arr = json.loads(m.group(0))
            res: dict[int, tuple[bool, list[int]]] = {}
            for o in arr:
                ev = []
                for x in o.get("evidence", []) or []:
                    try:
                        ev.append(int(str(x).lstrip("Ee")))
                    except ValueError:
                        pass
                c_raw = re.sub(r"\D", "", str(o.get("c", "")))
                if c_raw:
                    res[int(c_raw)] = (o.get("supported") in (True, "true", "True"), ev)
            return res
        except Exception as exc:  # judge failure -> lexical fallback
            logger.warning(f"Claim judge failed, using lexical fallback: {exc}")
            return None

    def _coverage(self, claim: str, evidence: list[Evidence]) -> float:
        cw = content_words(CITE_RE.sub("", claim))
        if not cw:
            return 0.0
        return max((len(cw & content_words(e.text)) / len(cw) for e in evidence), default=0.0)

    def _lexical(self, claim: str, evidence: list[Evidence]) -> tuple[bool, list[int]]:
        cw = content_words(CITE_RE.sub("", claim))
        if not cw:
            return True, []
        best, best_idx = 0.0, []
        for e in evidence:
            ew = content_words(e.text)
            cov = len(cw & ew) / len(cw)
            if cov > best:
                best, best_idx = cov, [e.idx]
        return best >= self.lexical_threshold, best_idx

    # ------------------------------------------------------------------ main
    async def attribute(
        self,
        query: str,
        answer_text: str,
        evidence: list[Evidence],
        user_clearance: str,
    ) -> dict[str, Any]:
        # Evidence whose (recomputed) label the reader does not dominate is NOT usable as
        # support; anything only it could have supplied is a clearance violation.
        forbidden = [e for e in evidence if not sec_labels.dominates(user_clearance, e.label)]
        evidence = [e for e in evidence if sec_labels.dominates(user_clearance, e.label)]
        forbidden_corpus = " ".join(f"{e.entity_id} {e.text}" for e in forbidden)
        claims = split_claims(answer_text)
        if not claims:
            return {"answer_text": SAFE_FALLBACK, "trace": [], "summary": {"claims": 0, "kept": 0, "removed": {}}}

        authorized_corpus = " ".join([query] + [f"{e.entity_id} {e.text}" for e in evidence])
        # deterministic identifier grounding
        all_tokens: set[str] = set()
        per_claim_tokens = []
        for c in claims:
            t = identifier_tokens(CITE_RE.sub("", c))
            per_claim_tokens.append(t)
            all_tokens |= t
        ungrounded = {t for t in all_tokens if t not in authorized_corpus}
        token_labels = self.label_lookup(sorted(ungrounded)) if (self.label_lookup and ungrounded) else {}

        judged = await self._llm_judge(claims, evidence) if evidence else None
        by_idx = {e.idx: e for e in evidence}

        verdicts: list[ClaimVerdict] = []
        for i, c in enumerate(claims):
            bad = per_claim_tokens[i] & ungrounded
            if any(not sec_labels.dominates(user_clearance, token_labels.get(t)) for t in bad if t in token_labels) or any(
                t in forbidden_corpus for t in bad
            ):
                verdicts.append(ClaimVerdict(c, False, "clearance_violation"))
                continue
            if forbidden:
                ok_auth, _ = self._lexical(c, evidence) if evidence else (False, [])
                cov_f = self._coverage(c, forbidden)
                cov_a = self._coverage(c, evidence) if evidence else 0.0
                if cov_f >= self.lexical_threshold and cov_f > cov_a:
                    verdicts.append(ClaimVerdict(c, False, "clearance_violation"))
                    continue
            if bad:
                verdicts.append(ClaimVerdict(c, False, "ungrounded_identifier"))
                continue
            if not evidence:
                verdicts.append(ClaimVerdict(c, False, "no_authorized_evidence"))
                continue
            if judged is not None and i in judged:
                ok, ev_idx = judged[i]
                method = "llm_entailment"
            else:
                ok, ev_idx = self._lexical(c, evidence)
                method = "lexical_overlap"
            cited = [int(x) for x in CITE_RE.findall(c)]
            ev_idx = [x for x in (ev_idx or cited) if x in by_idx]
            labels = [by_idx[x].label for x in ev_idx]
            verdicts.append(
                ClaimVerdict(
                    c,
                    bool(ok),
                    method if ok else f"unsupported_{method}",
                    evidence_ids=[by_idx[x].entity_id for x in ev_idx],
                    max_evidence_label=sec_labels.join(labels) if labels else None,
                )
            )

        kept = [v for v in verdicts if v.kept]
        removed: dict[str, int] = {}
        for v in verdicts:
            if not v.kept:
                removed[v.reason] = removed.get(v.reason, 0) + 1
        final = " ".join(v.claim for v in kept) if kept else SAFE_FALLBACK
        if kept and removed:
            final += f"\n\n[{sum(removed.values())} statement(s) withheld: not supported by evidence you are authorized to see.]"
        trace = [
            {
                "claim": v.claim,
                "evidence_ids": v.evidence_ids,
                "max_evidence_label": v.max_evidence_label,
                "paths": [p for eid in v.evidence_ids for e in evidence if e.entity_id == eid for p in e.graph_path][:5],
                "method": v.reason,
            }
            for v in kept
        ]
        return {
            "answer_text": final,
            "trace": trace,
            "summary": {"claims": len(claims), "kept": len(kept), "removed": removed, "judge": "llm" if judged is not None else "lexical"},
        }
