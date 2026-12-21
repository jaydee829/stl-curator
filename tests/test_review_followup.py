"""Review decisions survive reordering but never hide changed evidence."""

import pytest

from stl_curator.review_followup import creator_proposals, review_queue


def test_replay_uses_pair_and_evidence_not_position_or_art_similarity() -> None:
    pair = {"notes": ["a", "b"], "images": ["x", "y"], "status": "same_pixels"}
    decision = {
        "notes": ["b", "a"],
        "images": ["y", "x"],
        "decision": "distinct",
        "reason": "Different packs",
    }
    other = dict(pair, notes=["c", "b"])
    assert review_queue([other, pair], [decision]) == [other]
    changed = dict(pair, images=["y", "x"])
    assert review_queue([changed], [decision]) == [changed]
    assert review_queue([pair], [dict(decision, decision="pending")]) == [pair]
    with pytest.raises(ValueError):
        review_queue([pair], [decision, dict(decision, decision="matched")])


def test_credits_follow_only_explicit_memberships_and_respect_conflicts() -> None:
    notes = {
        "owl": {"set": "[[Sets/Birds]]"},
        "hawk": {"mmf_release_ids": [7]},
        "owl copy": {"title": "owl"},
        "other": {"set": "[[Sets/Birds]]", "mmf_id": 8},
        "joint": {"mmf_release_ids": [7, 9]},
        "credited": {"mmf_id": 7, "creator": "Artist"},
        "unverified": {"mmf_id": 7, "local_status": "local unverified"},
        "collab": {"mmf_id": 7, "creator_candidate": "Someone else"},
    }
    sets = {"Sets/Birds": {"creator": "Lord of the Print"}}
    listings = {"7": {"creator": "Rescale Miniatures"}, "8": {"creator": "AG"}}
    proposals = creator_proposals(notes, sets, listings)
    assert set(proposals) == {"owl", "hawk"}
    assert proposals["owl"] == {"creator": "Rescale Miniatures", "sources": ["Sets/Birds"]}
    assert proposals["hawk"]["sources"] == ["MMF 7"]


def test_verified_set_release_and_member_agree_across_aliases() -> None:
    notes = {"model": {"set": "[[Sets/Kit]]", "mmf_id": 5}}
    sets = {"Sets/Kit": {"mmf_release_ids": [6]}}
    listings = {"5": {"creator": "Epic-Miniatures"}, "6": {"creator": "Epic Miniatures"}}
    assert creator_proposals(notes, sets, listings)["model"]["creator"] == "Epic Miniatures"
    sets["Sets/Kit"]["mmf_release_ids"] = [8]
    assert not creator_proposals(notes, sets, listings)


def test_unverified_parent_and_conflicting_prior_never_silently_win() -> None:
    notes = {"local": {"set": "Kit", "mmf_id": 4}}
    listings = {"4": {"creator": "Sordane Publishing"}}
    for parent in [{"local_status": "partial"}, {"creator": "AG"}, {"mmf_release_ids": "4"}]:
        assert not creator_proposals(notes, {"Kit": parent}, listings)
    assert (
        creator_proposals(notes, {"Kit": {"creator": "Arcane Minis"}}, listings)["local"]["creator"]
        == "Sordane Publishing"
    )


def test_parent_candidate_can_block_but_never_supply_a_credit() -> None:
    notes = {"local": {"set": "Kit", "mmf_id": 4}, "other": {"set": "Kit"}}
    listings = {"4": {"creator": "Sordane Publishing"}}
    parent = {"creator_candidate": "Artisan Guild"}
    assert not creator_proposals(notes, {"Kit": parent}, listings)
    parent["creator_candidate"] = "Arcane Minis"
    assert creator_proposals(notes, {"Kit": parent}, listings) == {
        "local": {"creator": "Sordane Publishing", "sources": ["MMF 4"]}
    }
