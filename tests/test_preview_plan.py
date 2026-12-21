"""Read-only model preview planning with synthetic paths."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from stl_curator.cli import app


def plan(root: Path, files: dict[str, tuple[str, int]], *, invalid: bool = False) -> dict:
    owners = root / "owners.json"
    inventory = root / "inventory.jsonl"
    owners.write_text(json.dumps({p: n for p, (n, _) in files.items()}))
    inventory.write_text(
        "\n".join(json.dumps({"path": p, "size": size}) for p, (_, size) in files.items())
    )
    result = CliRunner().invoke(
        app,
        [
            "preview-plan",
            "--vault",
            str(root),
            "--owners",
            str(owners),
            "--inventory",
            str(inventory),
        ],
    )
    if invalid:
        assert result.exit_code != 0 and "Invalid" in result.output
        return {}
    assert result.exit_code == 0, (result.output, result.exception)
    return json.loads(result.stdout)


def test_only_mapped_models_without_embeds_get_fallback(tmp_path: Path) -> None:
    (tmp_path / "Ignored.md").write_bytes(b"\xff")
    (tmp_path / "Set.md").write_text("---\nkind: set\n---\n")
    (tmp_path / "Drake.md").write_text(
        "![[Drake.png|400]]\n## Poses\n### Flying\n![x](fly.jpg)\n### Walking\n### Resting\n![[rest.jpg]]"
    )
    body = "# Knight\n## Pose 1\n[[reference]]\n## Pose and base pairing\n| Pose | Base |"
    (tmp_path / "Knight.md").write_text(body)
    before = (tmp_path / "Knight.md").read_bytes()
    report = plan(
        tmp_path,
        {
            "Drake.stl": ("Drake", 100),
            "Set.stl": ("Set", 100),
            "Knight.stl": ("Knight.md", 1100),
            r"Projects\Knight.lys": ("Knight", 50),
            "Knight Base.lys": ("Knight", 1200),
        },
    )
    assert report["suggestions"] == [
        {
            "note": "Knight",
            "source": "Projects/Knight.lys",
            "filename": "Knight.lys",
            "kind": "lychee",
        }
    ]
    assert report["missing_pose_previews"] == [
        {"note": "Drake", "heading": "Walking"},
        {"note": "Knight", "heading": "Pose 1"},
    ]
    assert (tmp_path / "Knight.md").read_bytes() == before


def test_full_mesh_beats_unrelated_project_and_parts(tmp_path: Path) -> None:
    (tmp_path / "Ogre.md").write_text("# Ogre")
    (tmp_path / "Ghost.md").write_text("![cover](seen.png)")
    (tmp_path / "Empty.md").write_text("# Empty")
    files = {
        p: ("Ogre", n)
        for p, n in {
            "Ogre Base.stl": 700,
            "Ogre_Connector.stl": 800,
            "Other.lys": 800,
            "Ogre.lys": 0,
            "__MACOSX/Ogre.lys": 300,
            "._Ogre.lys": 500,
            "Ogre complete supported.stl": 800,
            "Ogre assembled unsupported.stl": 100,
            "Ogre whole unsupported.stl": 200,
            "Ogre torso.stl": 900,
        }.items()
    }
    files.update({"Empty.stl": ("Empty", 0), "Ghost.stl": ("Ghost", 20)})
    report = plan(tmp_path, files)
    assert report["suggestions"] == [
        {
            "note": "Ogre",
            "source": "Ogre whole unsupported.stl",
            "filename": "Ogre whole unsupported.stl",
            "kind": "stl",
        }
    ]
    assert report["unresolved"] == ["Empty"]


@pytest.mark.parametrize("owner", ["../outside", r"C:\models\Other", r"..\other", "note:stream"])
def test_reject_unsafe_owner(tmp_path: Path, owner: str) -> None:
    plan(tmp_path, {"Knight.stl": (owner, 10)}, invalid=True)


@pytest.mark.parametrize(
    "name",
    [
        "Knight_with_base.lys",
        "Knight_with_base_complete.stl",
        "KnightWithoutBase.lys",
        "Knight-no-base.stl",
    ],
)
def test_included_or_excluded_base_is_a_model_variant(tmp_path: Path, name: str) -> None:
    (tmp_path / "Knight.md").write_text("# Knight")
    report = plan(
        tmp_path,
        {
            name: ("Knight", 500),
            "Knight Base.lys": ("Knight", 900),
            "Knight_torso.stl": ("Knight", 100),
        },
    )
    assert report["suggestions"][0]["filename"] == name


def test_chitubox_projects_require_a_relevant_name(tmp_path: Path) -> None:
    (tmp_path / "Captain.md").write_text("# Captain")
    (tmp_path / "Fox.md").write_text("# Fox")
    report = plan(
        tmp_path,
        {
            "Captain.CHITUBOX": ("Captain", 40000),
            "Captain base.chitubox": ("Captain", 90000),
            "other.chitubox": ("Fox", 90000),
        },
    )
    assert report["suggestions"][0]["kind"] == "chitubox"
    assert report["suggestions"][0]["source"] == "Captain.CHITUBOX"
    assert report["unresolved"] == ["Fox"]


@pytest.mark.parametrize("project", ["Knight_Rider.lys", "Knight_Rider.chitubox"])
def test_named_assembly_beats_rider_and_riderless_variants(tmp_path: Path, project: str) -> None:
    (tmp_path / "Knight.md").write_text("# Knight")
    report = plan(
        tmp_path,
        {
            p: ("Knight", size)
            for p, size in {
                project: 8000,
                "Knight_Complete_Armor.stl": 5000,
                "Knight_Complete_Mount.stl": 6000,
                "Knight_Full.stl": 7000,
                "Knight_Complete.stl": 3000,
            }.items()
        },
    )
    assert report["suggestions"][0]["source"] == "Knight_Complete.stl"


@pytest.mark.parametrize(
    ("primary", "secondary"),
    [
        ("Demon_Body.lys", "Demon_HeadLeft.lys"),
        ("Demon_Torso.stl", "Demon_ArmLeft_A.lys"),
        ("Demon_HeadRight.chitubox", "Demon_Tail_B.lys"),
        ("Demon_HeadLeft.stl", "Demon_Base.lys"),
        ("Demon_Complete.stl", "Demon_Body.lys"),
        ("Demon.lys", "Demon_Body.lys"),
    ],
)
def test_multipart_preview_prefers_identifying_features(
    tmp_path: Path, primary: str, secondary: str
) -> None:
    (tmp_path / "Demon.md").write_text("# Demon")
    report = plan(
        tmp_path,
        {
            primary: ("Demon", 100),
            secondary: ("Demon", 5000),
            "Demon_Base_Beefed.stl": ("Demon", 9000),
        },
    )
    assert report["suggestions"][0]["source"] == primary


@pytest.mark.parametrize(
    ("title", "assembly", "other"),
    [
        ("Wyvern model", "Wyvern_whole_without_supports.stl", "Wyvern_whole_supported.stl"),
        ("Wyvern model", "Wyvern_whole_no_supports.stl", "Wyvern_whole_supported.stl"),
        ("Orc", "Orc01_Unsplited_Full.stl", "Orc_Split_Armless.lys"),
        ("Lord of the Print Wyvern", "Wyvern_whole.stl", "Wyvern_whole_prusa_support.stl"),
    ],
)
def test_unsplit_files_and_unobstructed_assemblies(
    tmp_path: Path, title: str, assembly: str, other: str
) -> None:
    (tmp_path / f"{title}.md").write_text(f"# {title}")
    report = plan(tmp_path, {assembly: (title, 10), other: (title, 5000)})
    assert report["suggestions"][0]["source"] == assembly


@pytest.mark.parametrize(
    ("title", "primary", "misleading"),
    [
        ("Ice Tyrant", "whole.stl", "Ice Tyrant Antlers.chitubox"),
        ("Lava Dragon", "body.stl", "wing-open-full.stl"),
        ("Blue Dragon", "Blue Dragon.stl", "Blue Dragon print plate.lys"),
        ("Dragon", "Dragon whole with wings.stl", "Dragon torso.stl"),
        ("Dragon", "Dragon complete without tail.stl", "Dragon head.stl"),
        ("Wing", "Wing.stl", "body.stl"),
    ],
)
def test_subject_beats_parts_and_print_layouts(
    tmp_path: Path, title: str, primary: str, misleading: str
) -> None:
    (tmp_path / f"{title}.md").write_text(f"# {title}")
    result = plan(tmp_path, {primary: (title, 50), misleading: (title, 500)})
    assert result["suggestions"][0]["source"] == primary


def test_print_plate_alone_does_not_supply_a_portrait(tmp_path: Path) -> None:
    (tmp_path / "Druid.md").write_text("# Druid")
    result = plan(tmp_path, {"Druid print plate.lys": ("Druid", 432)})
    assert result["unresolved"] == ["Druid"]
