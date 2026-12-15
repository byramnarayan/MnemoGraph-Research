"""
Derivation-aware security labels (Contribution 1).

MnemoGraph stores a `classification` on nodes and vector payloads, but facts that are
*derived* (edges created by inference rules IR-06/IR-07/IR-10, entity merges, vector texts
rendered from graph neighbours) carried no label. A derived fact can reveal its premises, so
its label must dominate the labels of everything it was derived from.

Labels form a total order (a chain lattice):  Public < Internal < Confidential < Restricted.
  join(a, b)          = least upper bound (max on a chain)
  dominates(c, l)     = clearance c may read label l  (rank(l) <= rank(c))
  effective_label(..) = label of a node/edge, falling back to the join of its endpoints for
                        legacy edges written before labels existed (conservative default).
"""
from __future__ import annotations

from typing import Any, Iterable

LEVELS: dict[str, int] = {"Public": 0, "Internal": 1, "Confidential": 2, "Restricted": 3}
_BY_RANK = {v: k for k, v in LEVELS.items()}
DEFAULT_LABEL = "Internal"  # matches the existing PermissionResolver default


def normalize(label: Any) -> str:
    if label is None or label == "":
        return DEFAULT_LABEL
    if isinstance(label, int):
        return _BY_RANK.get(max(0, min(3, label)), DEFAULT_LABEL)
    s = str(label).strip().capitalize()
    return s if s in LEVELS else DEFAULT_LABEL


def rank(label: Any) -> int:
    return LEVELS[normalize(label)]


def join(*labels: Any) -> str:
    """Least upper bound of any number of labels (iterables are flattened)."""
    flat: list[Any] = []
    for l in labels:
        if isinstance(l, (list, tuple, set)):
            flat.extend(l)
        else:
            flat.append(l)
    if not flat:
        return DEFAULT_LABEL
    return _BY_RANK[max(rank(l) for l in flat)]


def dominates(clearance: Any, label: Any) -> bool:
    return rank(label) <= rank(clearance)


def effective_label(own: Any, *fallback_endpoints: Any) -> str:
    """Own label if present; otherwise the join of the endpoint labels (never weaker than them)."""
    if own not in (None, ""):
        return join(own, *fallback_endpoints) if fallback_endpoints else normalize(own)
    return join(*fallback_endpoints) if fallback_endpoints else DEFAULT_LABEL


def triple_authorized(clearance: Any, a_label: Any, r_label: Any, b_label: Any) -> bool:
    """A (a)-[r]-(b) triple is visible only if both endpoints AND the edge itself are visible."""
    return all(dominates(clearance, effective_label(x)) for x in (a_label, b_label)) and dominates(
        clearance, effective_label(r_label, a_label, b_label)
    )


def path_authorized(clearance: Any, node_labels: Iterable[Any], edge_labels: Iterable[Any]) -> bool:
    nodes = list(node_labels)
    edges = list(edge_labels)
    if not all(dominates(clearance, effective_label(n)) for n in nodes):
        return False
    for i, e in enumerate(edges):
        ends = nodes[i : i + 2] if i + 1 < len(nodes) else nodes[-1:]
        if not dominates(clearance, effective_label(e, *ends)):
            return False
    return True
