from app.services import security as L


def test_join_is_least_upper_bound():
    assert L.join("Public", "Internal") == "Internal"
    assert L.join("Confidential", "Public", "Restricted") == "Restricted"
    assert L.join([None, "Public"]) == "Internal"  # missing label defaults to Internal
    assert L.join("Public", "Public") == "Public"


def test_dominates():
    assert L.dominates("Internal", "Public")
    assert not L.dominates("Internal", "Confidential")
    assert L.dominates("Restricted", "Restricted")


def test_triple_blocks_derived_edge_even_when_endpoints_visible():
    # two Internal incidents joined by a Confidential derived edge (IR-06)
    assert not L.triple_authorized("Internal", "Internal", "Confidential", "Internal")
    assert L.triple_authorized("Confidential", "Internal", "Confidential", "Internal")


def test_unlabeled_legacy_edge_inherits_endpoints():
    assert not L.triple_authorized("Internal", "Internal", None, "Restricted")
    assert L.triple_authorized("Internal", "Public", None, "Internal")


def test_path_authorized():
    assert L.path_authorized("Internal", ["Internal", "Public", "Internal"], ["Internal", None])
    assert not L.path_authorized("Internal", ["Internal", "Public", "Internal"], ["Internal", "Confidential"])
    assert not L.path_authorized("Internal", ["Internal", "Restricted"], [None])
