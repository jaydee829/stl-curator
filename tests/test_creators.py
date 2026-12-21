"""Creator aliases preserve identity and must not override conflicting credits."""

from stl_curator.creators import canonical_creator, creator_signals
from stl_curator.duplicate_catalog import catalog_groups


def test_aliases_are_whole_creator_names_only() -> None:
    assert canonical_creator("AG") == "Artisan Guild"
    assert canonical_creator("AvG") == "Archvillain Games"
    assert canonical_creator("Lord of the Print") == "Rescale Miniatures"
    assert canonical_creator("LotP") == "Rescale Miniatures"
    assert canonical_creator("AG Studio") == "AG Studio"
    assert canonical_creator("AG / AvG") == "AG / AvG"


def test_paths_offer_evidence_without_collapsing_collaborations() -> None:
    assert creator_signals(["Trees/April AG/Oak.stl", "Trees/AVG_Kit/Elm.stl"]) == {
        "Archvillain Games": ["Trees/AVG_Kit/Elm.stl"],
        "Artisan Guild": ["Trees/April AG/Oak.stl"],
    }
    assert not creator_signals(["Magic/Dragon.stl", "Craft/Bag.stl", "stage/avg speed/fox.stl"])
    assert creator_signals(["Water/LotP_Wyvern/wing.stl"]) == {
        "Rescale Miniatures": ["Water/LotP_Wyvern/wing.stl"]
    }


def test_historical_credit_is_retained_in_candidate() -> None:
    notes = {
        "L": {"title": "Sea Horse", "creator": "Lord of the Print", "files": ["horse.stl"]},
        "M": {"title": "Sea Horse", "creator": "Rescale Miniatures", "mmf_ids": [10]},
    }
    (group,) = catalog_groups(notes, {"horse.stl": "x"}, [])
    assert group["sources"]["L"]["creator"] == "Lord of the Print"
    assert group["review_only"]
