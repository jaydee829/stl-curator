from stl_curator.mmf_triage import review_set_receipt


def test_review_distinct_models_in_artwork() -> None:
    library = {1: {"title": "Island Huts (Set of 3)", "creator": "A"}}

    def review(local: list[str], remote: list[str]) -> dict:
        return review_set_receipt(library, "A", "Island Huts (Set of 2)", local, {1: remote})

    art = ["Bone Hut", "Rock Hut", "Tower"]
    assert review(["rock_hut", "Bone Hut"], art) == {
        "status": "subset",
        "candidates": [1],
        "additional": ["Tower"],
    }
    for local, remote in [
        ([], art),
        (["Rock Hut", "Rock_Hut"], art),
        (["Bone Hut", "Tent"], art),
        (["Rock Hut", "Bone Hut"], art[:2]),
        (["Rock Hut", "Bone Hut"], art[:2] + [""]),
    ]:
        assert review(local, remote)["status"] == "compare_artwork"


def test_keep_listing_conflicts_and_qualifiers() -> None:
    library = {
        i: {"title": title, "creator": creator}
        for i, title, creator in [
            (1, "Huts (Set of 3)", "A"),
            (2, "Huts (Set of 3)", "A"),
            (3, "Desert Huts (Set of 3)", "A"),
            (4, "Huts (Set of 3)", "B"),
        ]
    }
    assert review_set_receipt(
        library, "A", "Huts (Set of 2)", ["x", "y"], {1: ["x", "y", "z"]}
    ) == {"status": "review", "candidates": [1, 2]}
    assert review_set_receipt(library, "A", "Huts (Set of 3)", [], {})["status"] == "review"
    assert review_set_receipt(library, "A", "Huts", [], {})["candidates"] == []


def test_uncounted_listing_blocks_subset() -> None:
    library = {
        1: {"title": "Huts (Set of 3)", "creator": "A"},
        2: {"title": "Huts", "creator": "A"},
    }
    assert review_set_receipt(
        library, "A", "Huts (Set of 2)", ["x", "y"], {1: ["x", "y", "z"]}
    ) == {"status": "review", "candidates": [1, 2]}
