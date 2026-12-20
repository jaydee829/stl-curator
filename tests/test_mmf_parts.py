"""Regression cases for offline part evidence."""

import pytest

from stl_curator.mmf_parts import compare_parts


def test_match_keeps_pose_format_and_export_variant() -> None:
    listings = {1: {"Scout 1 Complete.stl": 30, "Scout 1.Lys": None, "Scout 1 Sup.stl": 75}}
    loose = {
        "A/Scout_1_complete (Repaired).STL": 30,
        "B/scout_1.lys": 10,
        "C/Scout 2 Complete.stl": 30,
        "C/Scout 1 Complete.lys": 30,
        "C/Scout 1.stl": 75,
        "C/Scout 1 Unsup.stl": 75,
        "C/._Scout 1 Sup.stl": 75,
    }
    archives = {"A/scout.zip": {r"sub\Scout_1_Sup.STL": 55, "__MACOSX/Scout 1.Lys": 10}}
    hits = compare_parts(listings, loose, archives)[1]
    assert len(hits) == 3
    assert {(h["part"], h["size"]) for h in hits} == {
        ("Scout 1 Complete.stl", "equal"),
        ("Scout 1.Lys", "unknown"),
        ("Scout 1 Sup.stl", "conflict"),
    }
    packed = next(h for h in hits if h["member"])
    assert packed["path"] == "A/scout.zip"
    assert packed["member"] == r"sub\Scout_1_Sup.STL"


def test_shared_base_and_repeated_manifest_preserve_all_sources() -> None:
    listings = {
        2: {"Scout 2.stl": 50, "Scout Army Base.stl": 40},
        3: {"Scout 3.stl": 55, "Scout Army Base.stl": 40},
        4: {"Scout_2.STL": 50, "scout_army_base.stl": None},
    }
    loose = {"a/Scout 2.stl": 50, "b/scout_2.stl": None, "Scout Army Base.stl": 40}
    hits = compare_parts(listings, loose, {})
    assert len(hits[2]) == 3
    assert all(h["repeated"] for h in hits[2])
    assert all(h["shared_with"] == [4] for h in hits[2] if not h["base"])
    assert len(hits[3]) == 1
    assert hits[3][0]["base"] and hits[3][0]["shared_with"] == [2, 4]
    assert not hits[3][0]["repeated"]


def test_container_size_cannot_substitute_for_member_size() -> None:
    result = compare_parts(
        {1: {"Gate.stl": 99}}, {"Gate.zip": 99}, {"Gate.zip": {"Gate.stl": None}}
    )
    assert [h["size"] for h in result[1]] == ["unknown"]


@pytest.mark.parametrize("bad", [True, -1, 10.5])
def test_only_exact_byte_counts(bad: object) -> None:
    with pytest.raises(ValueError):
        compare_parts({1: {"Gate.stl": 99}}, {"Gate.stl": bad}, {})  # ty: ignore[invalid-argument-type]


def test_display_is_only_rounded_container_evidence() -> None:
    from stl_curator.mmf_parts import display_consistent

    assert display_consistent(96 * 1024**2 + 1024, "96 MB")
    assert display_consistent(96 * 1024**2 - 1024, "96 MB")
    assert display_consistent(3 * 1024**3 // 2, "2 GB")
    assert display_consistent(96_000_000, "96 MB") is False
    assert display_consistent(96_000_000, "96.0 MB") is None
    assert compare_parts({1: {"Gate.zip": 1024}}, {"Bridge.zip": 1024}, {}) == {1: []}


def test_hyphenated_words_and_post_extension_repair_annotation() -> None:
    listings = {1: {"Guard 4.stl (Repaired)": 5, "Guard With Axe 35Mm.stl": None}}
    loose = {"Guard_4.stl": 6, "guard-with-axe-35mm.stl": None, "Guard -4.stl": None}
    hits = compare_parts(listings, loose, {})[1]
    assert {(h["path"], h["size"]) for h in hits} == {
        ("Guard_4.stl", "conflict"),
        ("guard-with-axe-35mm.stl", "unknown"),
    }
