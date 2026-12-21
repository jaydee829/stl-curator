"""Keep creator inferences scoped to reviewed sources and complete file evidence."""

from stl_curator.review_followup import creator_proposals, subset_sources


def test_subset_needs_one_complete_source_and_identifying_mesh() -> None:
    files = {
        "master": ["base.stl", "figure.stl", "helm.stl"],
        "copy": ["a/base.stl", "a/figure.stl"],
        "base": ["a/base.stl"],
        "mixed": ["a/figure.stl", "a/other.stl"],
        "other": ["other.stl"],
        "missing": ["a/figure.stl", "unknown.stl"],
    }
    hashes = {p: p.split("/")[-1] for paths in files.values() for p in paths if p != "unknown.stl"}
    assert subset_sources(files, hashes, {"master", "other"}) == {"copy": ["master"]}


def test_collaboration_blocks_single_creator_inference() -> None:
    notes = {
        "guest": {"mmf_id": 5, "creators": ["AG", "AvG"]},
        "member": {"set": "mixed", "mmf_id": 5},
        "package": {"mmf_id": 6},
    }
    sets = {"mixed": {"creator": "AG", "collaborators": ["AvG"]}}
    listings = {"5": {"creator": "AG"}, "6": {"creator": "AG", "creators": ["AG", "AvG"]}}
    assert creator_proposals(notes, sets, listings) == {}


def test_reciprocal_bits_need_agreement_from_every_model() -> None:
    notes = {
        "hands": {"tags": ["bits"], "related_models": ["[[A]]", "[[B]]"]},
        "A": {"bits": ["[[hands]]"], "creator": "AG"},
        "B": {"bits": ["[[hands]]"], "creator": "Artisan Guild"},
    }
    assert creator_proposals(notes, {}, {})["hands"] == {
        "creator": "Artisan Guild",
        "sources": ["A", "B"],
    }
    for bad in [
        {"creator": "AvG", "bits": ["[[hands]]"]},
        {"creator": "AG"},
        {"bits": ["[[hands]]"]},
        {"creator": "AG", "bits": ["[[hands]]"], "creators": ["AG", "AvG"]},
    ]:
        assert creator_proposals({**notes, "B": bad}, {}, {}) == {}


def test_copies_cannot_override_credits_or_competing_sources() -> None:
    notes = {"a": {"creator": "AG"}, "b": {"creator": "AvG"}, "c": {}}
    assert creator_proposals(notes, {}, {}, subsets={"c": ["a"]})["c"]["creator"] == "Artisan Guild"
    assert not creator_proposals(notes, {}, {}, subsets={"c": ["a", "b"]})
    assert not creator_proposals(notes, {}, {}, subsets={"c": ["a", "missing"]})


def test_joint_parent_blocks_transfer_from_a_credited_model() -> None:
    notes = {"figure": {"creator": "AG", "set": "Kit"}, "copy": {}}
    sets = {"Kit": {"creators": ["AG", "AvG"]}}
    assert not creator_proposals(notes, sets, {}, subsets={"copy": ["figure"]})


def test_whole_model_base_qualifiers_count_but_bases_do_not() -> None:
    for stem in [
        "Elf_no_base",
        "Elf_with_base",
        "Elf without base",
        "Elf_nobase",
        "ElfWithoutBase",
    ]:
        paths = {"A": [stem + ".stl"], "B": ["Copy/" + stem + ".stl"]}
        assert subset_sources(
            paths, {p: "same" for group in paths.values() for p in group}, {"A"}
        ) == {"B": ["A"]}
    for stem in [
        "Base",
        "Elf_Base",
        "Bases/Elf",
        "ElfBase",
        "Elf_Base_with_rock",
        "Elf_Base_no_base",
    ]:
        paths = {"A": [stem + ".stl"], "B": ["Copy/" + stem + ".stl"]}
        assert not subset_sources(
            paths, {p: "same" for group in paths.values() for p in group}, {"A"}
        )
