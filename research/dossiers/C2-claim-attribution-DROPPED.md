# Dossier C2 (dropped): Clearance-bounded claim attribution

Status: **removed from the code base** in commit `a6c0680` at the project owner's request, to make
room for C3. The implementation remains in git history (commits `4474ad4` to `81dee2e`). This page
records what was measured so the decision can be revisited; it is not part of the current paper.

## Idea

After the LLM answers, split the answer into atomic claims, recompute each evidence item's label as
the join of every entity ID it mentions, and keep a claim only if evidence the user may see supports
it. Claims supported only by hidden evidence were withheld and reported per claim.

## Literature position

Claim-level attribution and verification are well studied (RARR, RefChecker, KaLMA and others, found
through SciSpace in this project). The only new element was bounding support to the user's
clearance. This was the weakest novelty claim of the three, which is why it was dropped.

## Measured results before removal (historical; same benchmark as C1)

| Configuration (no LLM, Internal) | Answer leak | Full-response leak | Utility |
|---|---|---|---|
| C2 only | 0.0% (0–9.9) | 77.1% | 80.0% (64.1–90.0) |
| C1 + C2 | 0.0% (0–9.9) | 0.0% | 94.3% (81.4–98.4) |

C2 alone hid leaks from the answer text but not from the retrieved context, and over-blocked
(utility 80.0%). Its lexical judge removed 0% of injected wrong-value claims; only an LLM judge could
catch those, and that was not measured at scale. The benchmark rows are still present in
`backend/experiments/results/responses_nollm_summary.json` and `responses_llm_summary.json`; the
injection-test output (`c2_injection_lexical.json`) is in git history before `a6c0680`.
