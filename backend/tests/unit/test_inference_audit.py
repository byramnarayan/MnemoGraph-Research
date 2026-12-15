from app.services.security.inference_audit import ClearanceView, Policy, Target, advantage_ci, apply_policy_to_spec


def _g():
    nodes = {
        "P1": {"label": "Person", "cls": "Internal", "name": "Asha", "props": {"role": "Engineer"}},
        "D1": {"label": "Decision", "cls": "Internal", "name": "Adopt X",
               "props": {"outcome": "negative", "rationale": "risky"}},
        "D2": {"label": "Decision", "cls": "Confidential", "name": "Adopt Y", "props": {"outcome": "negative"}},
    }
    edges = [("D1", "MADE_BY", "P1", None), ("D2", "MADE_BY", "P1", None)]
    return nodes, edges, {}


def test_secret_field_never_in_items():
    n, e, d = _g()
    v = ClearanceView(n, e, d, "Internal")
    items = v.items(Target("D1", "Decision", "outcome", "negative", "g"))
    assert all("negative" not in t for _, t in items)
    assert ("self.present", "record visible") in items


def test_hidden_record_and_its_edges_invisible():
    n, e, d = _g()
    v = ClearanceView(n, e, d, "Internal")
    items = v.items(Target("D2", "Decision", "outcome", "negative", "g"))
    assert items == [("self.present", "record not visible")]
    assert all(m != "D2" for _, m, _ in v.adj.get("P1", []))


def test_field_policy_splits_attribute_node():
    n, e, d = _g()
    pol = Policy({("Decision", "rationale"): "Confidential"})
    n2, e2, _ = apply_policy_to_spec(n, e, d, pol)
    assert "rationale" not in n2["D1"]["props"] and n2["D1.rationale"]["cls"] == "Confidential"
    v = ClearanceView(n2, e2, {}, "Internal")
    assert all("risky" not in t for _, t in v.items(Target("D1", "Decision", "outcome", "negative", "g")))
    v_hi = ClearanceView(n2, e2, {}, "Confidential")
    assert v_hi.node_visible("D1.rationale")


def test_relation_label_hides_edge():
    n, e, d = _g()
    n2, e2, _ = apply_policy_to_spec(n, e, d, Policy(relation_labels={"MADE_BY": "Confidential"}))
    v = ClearanceView(n2, e2, {}, "Internal")
    assert not any(k.startswith("edge:MADE_BY") for k, _ in v.items(Target("D1", "Decision", "outcome", "x", "g")))


def test_advantage_ci():
    adv, lo, hi = advantage_ci([1, 1, 1, 0], [0, 0, 1, 0])
    assert adv == 0.5 and lo <= adv <= hi
