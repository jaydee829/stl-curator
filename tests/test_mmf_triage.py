"""Evidence must preserve ambiguous identities and distinguish packed from loose assets."""

import pytest

from stl_curator.mmf_triage import triage_candidates


def test_title_collisions_cover_full_library_without_dropping_pose() -> None:
    library = {
        1: {"title": "Stone_Ogre | PRESUPPORTED", "creator": "A"},
        2: {"title": "Stone Ogre - Professionally pre-supported!", "creator": "B"},
        3: {"title": "Stone Ogre | Pose 2", "creator": "A"},
        4: {"title": "Stone Ogre", "creator": "A"},
        5: {"title": "Stone Ogre | Pose 2 (Supported)", "creator": "A"},
    }
    result = triage_candidates(library, {1: [], 3: []}, [], {})
    assert result[1]["collisions"] == [2, 4]
    assert result[1]["cross_creator"]
    assert result[3]["collisions"] == [5]
    assert not result[3]["cross_creator"]
    assert result[3]["queue"] == "other"


def test_loose_files_take_priority_and_archive_provenance_is_independent() -> None:
    library = {i: {"title": "Sea Knight", "creator": "A"} for i in range(1, 4)}
    archives = {
        "Sea_Knight.zip": ["base.stl"],
        "bundle.7z": ["Sea Knight/hand.stl", "Sea Knight Pose 1.stl", "sea_knight.STL"],
    }
    paths = {1: ["Sea", *archives], 2: list(archives), 3: ["Se", "cover.png", "lost.zip"]}
    result = triage_candidates(library, paths, ["Sea/Knights/helmet.stl"], archives)
    assert result[1]["queue"] == "loose"
    assert result[1]["loose"] == ["Sea"]
    assert result[2]["queue"] == "archive"
    assert result[2]["archive_titles"] == ["Sea_Knight.zip"]
    assert result[2]["archive_members"] == {"bundle.7z": ["Sea Knight/hand.stl", "sea_knight.STL"]}
    assert result[3]["queue"] == "other"
    assert "ownership" not in result[2]


@pytest.mark.parametrize("path", ["../x", "a//b", "/etc", "E:/data", r"foo\bar"])
def test_store_relative_paths_only(path: str) -> None:
    with pytest.raises(ValueError):
        triage_candidates({1: {"title": "Guard", "creator": "A"}}, {1: [path]}, [], {})


def test_secondary_collision_does_not_create_archive_matches() -> None:
    library = {
        1: {"title": "Watch Dogs", "creator": "A"},
        2: {"title": "Watch Dogs (Set of 3)", "creator": "B"},
        3: {"title": "Watch Dogs | PRESUPPORTED | Tower Classics", "creator": "C"},
        4: {"title": "Watch Dogs | PRESUPPORTED | Pose 4", "creator": "D"},
    }
    archives = {"watch_dogs.zip": ["watch dogs.stl"]}
    results = triage_candidates(library, {2: list(archives), 3: list(archives)}, [], archives)
    assert results[2]["collisions"] == [1, 3]
    assert results[3]["collisions"] == [1, 2]
    for row in results.values():
        assert row["cross_creator"]
        assert not row["archive_titles"]
        assert not row["archive_members"]


def test_legal_credit_only_for_unique_explicit_attribution() -> None:
    from stl_curator.mmf_triage import legal_credit

    creators = ["Summer Co.", "Winter Studio"]
    credit = "Summer Company models & encounters are copyrighted works"
    assert legal_credit(credit, creators) == "Summer Co."
    assert legal_credit(credit, ["Winter Studio"]) is None
    assert legal_credit(credit, [*creators, "Summer Company"]) is None
    assert legal_credit("Resold by Summer Co.", creators) is None
    assert (
        legal_credit("Other Summer Company models & encounters are copyrighted works", creators)
        is None
    )
    assert (
        legal_credit(credit + "\nWinter Studio models & encounters are copyrighted works", creators)
        is None
    )


def test_ignore_resource_forks_and_metadata_directories() -> None:
    archives = {"Pack.zip": ["__MACOSX/Raven/model.stl", "Raven/._model.stl", "._Raven.stl"]}
    loose = ["tmp/._Raven.stl", "tmp/__MACOSX/Raven/model.stl"]
    result = triage_candidates(
        {1: {"title": "Raven", "creator": "A"}}, {1: ["tmp", *loose, *archives]}, loose, archives
    )
    assert not result[1]["loose"]
    assert not result[1]["archive_members"]


def test_broader_collision_key_cannot_hide_exact_match() -> None:
    library = {
        1: {"title": "Gate | Presupported | Towers", "creator": "A"},
        2: {"title": "Gate - Presupported - Towers", "creator": "B"},
        3: {"title": "Gate", "creator": "A"},
    }
    result = triage_candidates(library, {1: [], 2: []}, [], {})
    assert result[1]["collisions"] == [2, 3]
    assert result[1]["cross_creator"]
    assert 1 in result[2]["collisions"]
