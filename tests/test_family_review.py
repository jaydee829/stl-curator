"""Keep variants searchable while separating family review from creator research."""

import json
from pathlib import Path

from typer.testing import CliRunner

from stl_curator.cli import app
from stl_curator.creators import creator_signals, version_credits
from stl_curator.review_followup import creator_proposals
from stl_curator.source_recovery import recover


def test_exempt_creator_search_preserves_nonminiature_family(tmp_path: Path) -> None:
    owners = {
        "Non-miniatures/Inspiration STL 40mm.stl": "Flat",
        "Non-miniatures/_Inspiration_STL_40mm45d.stl": "Sloped",
    }
    path = tmp_path / "owners.json"
    path.write_text(json.dumps(owners))
    result = CliRunner().invoke(app, ["family-review", str(path)])
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["exempt"] == ["Flat", "Sloped"]
    (group,) = report["families"]
    assert group["review_only"] and group["files"] == owners
    assert json.loads(path.read_text()) == owners


def test_exempt_nonminiatures_across_creator_workflows() -> None:
    name = "Elven Archer.stl"
    p = "non_MINIATURES/AG/" + name
    normal = "Elves/" + name
    leads = recover(
        {"Other": {p: 12}, "Mixed": {p: 12, normal: 12}},
        [{"name": name, "creator": "AG", "bytes": 12}],
    )
    assert set(leads) == {"Mixed"}
    assert leads["Mixed"]["credits"] == {"Artisan Guild": [normal]}
    assert not creator_signals([p])
    assert not version_credits(
        {"Non-miniatures/Token v1.stl": "A", "Non-miniatures/Token v2.stl": "B"}, {"A": "AG"}
    )
    notes = {
        "A": {"files": [p]},
        "B": {"source_folders": ["Non-miniatures/Counters"]},
        "C": {"category": "Non-miniatures"},
        "D": {"files": [normal]},
    }
    assert set(
        creator_proposals(
            {k: dict(v, mmf_id=7) for k, v in notes.items()}, {}, {"7": {"creator": "AG"}}
        )
    ) == {"D"}


def test_families_preserve_scale_part_and_configuration_evidence() -> None:
    from stl_curator.family_review import family_report

    pairs = [
        ("Hob_Caster_65percent.chitubox", "Hob_Caster_FINAL.stl"),
        ("Elf_simple_base.stl", "Elf_no_base.stl"),
        ("Rocket_with_thicker_base.STL", "Rocket_no_base.chitubox"),
        ("Frost Demon.stl", "Frost_demon_no_base.stl"),
        ("Serpent_head.stl", "Serpent_base.stl"),
        ("FDM Portal STL.stl", "Resin Portal STL.stl"),
        ("tree1top.stl", "tree1bottom.stl"),
        ("treebottom5x2.stl", "treetop5x2-70-scale.stl"),
        ("treebottom6x2.stl", "treetop6x2.stl"),
    ]
    owners = {"Kit/" + n: n for pair in pairs for n in pair}
    owners.update(
        {
            "Elsewhere/Frost Demon.stl": "Different",
            "Kit/head.stl": "Head",
            "Kit/base.stl": "Base",
            "Kit/Elf pose 2.stl": "Pose",
        }
    )
    report = family_report(owners)
    assert {tuple(sorted(g["files"].values())) for g in report["families"]} == {
        tuple(sorted(p)) for p in pairs
    }
    assert report == family_report(dict(reversed(owners.items())))


def test_single_note_mixed_kits_and_same_stem_exports_are_not_merge_candidates() -> None:
    from stl_curator.family_review import family_report

    owners = {
        "Guard.stl": "A",
        "Guard_no_base.stl": "A",
        "Knight.stl": "B",
        "Knight.lys": "C",
        "Kit/Horse.stl": "D",
        "Kit/Horse_no_base.stl": "E",
        "Kit/Wagon.stl": "E",
    }
    assert not family_report(owners)["families"]
