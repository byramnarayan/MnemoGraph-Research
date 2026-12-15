"""
Measured data-quality checks for the Aarohan Digital Networks synthetic dataset.
Writes experiments/results/data_quality.json. Only the Python standard library is used.
usage: python experiments/data_quality.py <dataset dir>
"""
import collections, hashlib, json, re, statistics, sys
from pathlib import Path

ID_RE = re.compile(r"\b(?:EMP|TEAM|DEPT|PROJ|DEC|INC|ACT|DOC|SITE|LL|MS|ROLE)-\d{4}\b")
STOP = set("the a an of and or to in on for with by at from is was were be been this that it its as into over "
           "after before during which who their our not no".split())


def words(s):
    return {w for w in re.findall(r"[a-z][a-z0-9\-]+", (s or "").lower()) if w not in STOP and len(w) > 2}


def main():
    ds = Path(sys.argv[1]); R = ds / "records"; out = {}
    # 1. integrity against the generator's own manifest
    man = json.loads((ds / "file_manifest.json").read_text())
    ok, crlf_only, bad, missing = 0, 0, [], []
    for k, v in man.items():
        p = (ds / k.replace("\\", "/"))
        if not p.exists():
            p = R / v["path"] if (R / v["path"]).exists() else ds / v["path"]
        if not p.exists():
            missing.append(k); continue
        b = p.read_bytes()
        raw = hashlib.sha256(b).hexdigest() == v["sha256"]
        crlf = hashlib.sha256(b.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")).hexdigest() == v["sha256"]
        ok += raw or crlf
        crlf_only += crlf and not raw
        if not (raw or crlf):
            bad.append(k)
    out["manifest_sha256"] = {"files_in_manifest": len(man), "match": ok, "match_only_after_LF_to_CRLF": crlf_only,
                              "mismatch": bad, "missing": missing}
    out["generator_validation_report"] = json.loads((ds / "validation_report.json").read_text())
    cfg = json.loads((ds / "config.json").read_text())
    out["generator_config"] = cfg
    # 2. load records, counts, id uniqueness
    rec = {p.stem: json.loads(p.read_text()) for p in sorted(R.glob("*.json"))}
    counts = {k: (len(v) if isinstance(v, list) else 1) for k, v in rec.items()}
    out["record_counts"] = counts
    out["counts_vs_config"] = {k: {"config": n, "found": counts.get(k)} for k, n in cfg["entity_counts"].items()}
    ids = collections.Counter()
    for k, v in rec.items():
        for x in (v if isinstance(v, list) else []):
            if "id" in x:
                ids[x["id"]] += 1
    out["duplicate_ids"] = [i for i, c in ids.items() if c > 1]
    all_ids = set(ids) | {s["id"] for s in rec["company_profile"][0]["office_locations"]} \
        if isinstance(rec["company_profile"], list) else set(ids) | {s["id"] for s in rec["company_profile"]["office_locations"]}
    # 3. referential integrity of every *_id / *_ids field and of the relationship manifest
    fk = collections.Counter(); dangling = collections.defaultdict(list)
    for k, v in rec.items():
        for x in (v if isinstance(v, list) else []):
            for f, val in x.items():
                if f == "id" or not (f.endswith("_id") or f.endswith("_ids")):
                    continue
                for t in (val if isinstance(val, list) else [val]):
                    if t is None:
                        continue
                    fk[f"{k}.{f}"] += 1
                    if t not in all_ids:
                        dangling[f"{k}.{f}"].append(t)
    out["foreign_keys_checked"] = sum(fk.values())
    out["dangling_foreign_keys"] = {k: v[:10] + (["..."] if len(v) > 10 else []) for k, v in dangling.items()}
    rm = json.loads((ds / "relationship_manifest.json").read_text())["entries"]
    out["relationship_manifest"] = {"entries": len(rm),
                                    "types": dict(collections.Counter(e["relationship_type"] for e in rm)),
                                    "dangling_endpoints": sum(e["source_id"] not in all_ids or e["target_id"] not in all_ids for e in rm)}
    # 4. missing values per field
    miss = {}
    for k, v in rec.items():
        if not isinstance(v, list) or not v:
            continue
        fields = sorted({f for x in v for f in x})
        m = {f: sum(1 for x in v if x.get(f) in (None, "", [])) for f in fields}
        miss[k] = {f: f"{c}/{len(v)}" for f, c in m.items() if c}
    out["missing_values"] = miss
    # 5. class balance of the protected attributes used by C3
    out["class_balance"] = {
        "Decision.outcome": dict(collections.Counter(x["outcome"] for x in rec["decisions"])),
        "Task.effectiveness": dict(collections.Counter(x["effectiveness_label"] for x in rec["follow_up_actions"])),
        "RoleChange.reason": dict(collections.Counter(x["reason"] for x in rec["role_histories"])),
        "Incident.cause_status": dict(collections.Counter(x["cause_status"] for x in rec["incidents"]))}
    # 6. date-order checks
    do = collections.Counter()
    for x in rec["follow_up_actions"]:
        if x.get("completion_date") and x.get("due_date"):
            do["action_completion_before_due"] += x["completion_date"] < x["due_date"]
    for x in rec["role_histories"]:
        if x.get("end_date"):
            do["role_end_before_start"] += x["end_date"] < x["start_date"]
    for x in rec["incidents"]:
        if x.get("resolution_datetime"):
            do["incident_resolved_before_start"] += x["resolution_datetime"] < x["start_datetime"]
    for x in rec["projects"]:
        if x.get("actual_end_date"):
            do["project_end_before_start"] += x["actual_end_date"] < x["start_date"]
    out["date_order"] = dict(do)
    # 7. text statistics, duplicate text and templating
    def tstats(xs):
        L = [len(s.split()) for s in xs if s]
        return {"n": len(L), "mean_words": round(statistics.mean(L), 1), "min": min(L), "max": max(L),
                "distinct_texts": len(set(xs)), "share_distinct": round(len(set(xs)) / len(xs), 3)}
    out["text"] = {"Decision.rationale": tstats([x["rationale"] for x in rec["decisions"]]),
                   "Decision.description": tstats([x["description"] for x in rec["decisions"]]),
                   "Document.body": tstats([x["body"] for x in rec["business_documents"]]),
                   "Incident.description": tstats([x["description"] for x in rec["incidents"]]),
                   "Action.description": tstats([x["description"] for x in rec["follow_up_actions"]])}
    # template purity: first 8 words of the rationale with IDs and numbers masked
    def tmpl(s):
        s = ID_RE.sub("<ID>", s); s = re.sub(r"\d+(\.\d+)?", "<N>", s)
        return " ".join(s.split()[:8])
    by = collections.defaultdict(collections.Counter)
    for x in rec["decisions"]:
        by[tmpl(x["rationale"])][x["outcome"]] += 1
    pure = sum(c.most_common(1)[0][1] for c in by.values())
    out["decision_rationale_templates"] = {"distinct_openings": len(by),
                                           "decisions_predictable_from_opening": f"{pure}/{len(rec['decisions'])}",
                                           "per_outcome": {o: f"{sum(c[o] for t, c in by.items() if c.most_common(1)[0][0] == o)}/{n}"
                                                           for o, n in collections.Counter(x['outcome'] for x in rec['decisions']).items()}}
    # 8. lexical overlap between an Internal incident description and its Restricted confirmed cause
    ov = []
    for x in rec["incidents"]:
        if x.get("confirmed_cause"):
            c = words(x["confirmed_cause"]); dsc = words(x["description"])
            ov.append((x["id"], round(len(c & dsc) / max(1, len(c)), 2)))
    out["incident_description_vs_confirmed_cause_overlap"] = {"n_confirmed": len(ov), "overlap": ov,
                                                              "n_at_least_0.4": sum(o >= 0.4 for _, o in ov)}
    Path("experiments/results/data_quality.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
