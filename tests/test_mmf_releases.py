"""Release-level identities must never stand in for individual purchases."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from stl_curator.cli import app
from stl_curator.mmf_releases import match_releases

ONE = "007 - Sea Witch (Large)"
TWO = "008 - Sea Witch Casting (Large)"
ROW = {
    "title": "Sea",
    "creator": "Test-Studio",
    "url": "https://www.myminifactory.com/object/3d-print-sea-100",
    "owned": True,
    "entries": f"{ONE}\n{TWO}",
}
OTHER = dict(ROW, title="Reprint", url="https://www.myminifactory.com/object/3d-print-reprint-101")


def model(vault: Path, folders: list[str], extra: str = "") -> Path:
    p = vault / "Models" / "Witch.md"
    p.parent.mkdir(exist_ok=True)
    p.write_text(
        f'---\ncreator: Test Studio\nsource_folders: {json.dumps(folders)}\nmmf_id: 77\nset: "[[Witches]]"\n{extra}---\nMy edits'
    )
    return p


def decision(vault: Path, *rows: dict) -> dict:
    return match_releases(vault, list(rows))["decisions"][0]


def test_release_requires_complete_folder_coverage(tmp_path: Path) -> None:
    p = model(tmp_path, ["Ocean/" + ONE, "Ocean/" + TWO])
    original = p.read_bytes()
    d = decision(tmp_path, ROW)
    assert d["mmf_release_id"] == 100 and d["ownership"] == "owned"
    assert d["evidence"] == [ONE, TWO] and d["rule_version"] == 1
    assert decision(tmp_path, dict(ROW, owned=False))["ownership"] == "unverified"
    for row in (
        dict(ROW, creator="Different"),
        dict(ROW, entries=[ONE]),
        dict(ROW, entries=[ONE, "008 - Queen"]),
        dict(ROW, entries=[ONE, TWO, "7 - Wizard"]),
        dict(ROW, entries=[ONE, TWO, ONE]),
    ):
        d = decision(tmp_path, row)
        assert d["status"] == "review" and d["ownership"] == "unverified"
    assert p.read_bytes() == original


def test_reprints_and_prior_decisions(tmp_path: Path) -> None:
    model(tmp_path, [ONE])
    assert decision(tmp_path, ROW, dict(OTHER, owned=False))["status"] == "review"
    model(tmp_path, [ONE], "mmf_release_id: 101\n")
    assert decision(tmp_path, ROW)["status"] == "review"
    assert decision(tmp_path, OTHER)["status"] == "matched"


def test_legacy_requires_size_and_unique_label(tmp_path: Path) -> None:
    model(tmp_path, [ONE])
    old = dict(ROW, profile="legacy", entries=["Sea Witch (Large)"])
    assert decision(tmp_path, old)["status"] == "matched"
    for entries in (["Sea Witch"], ["Sea Witch (Small)"], old["entries"] * 2):
        assert decision(tmp_path, dict(old, entries=entries))["status"] == "review"
    assert decision(tmp_path, old, OTHER)["status"] == "review"
    model(tmp_path, ["007 - Sea Witch"])
    assert decision(tmp_path, dict(old, entries=["Sea Witch"]))["status"] == "review"


def test_curated_membership_and_cli(tmp_path: Path) -> None:
    model(tmp_path, [])
    root = tmp_path / "Records"
    root.mkdir()
    (root / "Source folders.json").write_text(json.dumps([ONE, TWO]))
    record = root / "Curated membership.json"
    record.write_text(json.dumps({"items": [{"note": "Witch.md", "files": [ONE + "/part.stl"]}]}))
    src = tmp_path / "releases.json"
    src.write_text(json.dumps([ROW]))
    result = CliRunner().invoke(
        app, ["mmf-releases", "--vault", str(tmp_path), "--releases", str(src)]
    )
    assert result.exit_code == 0
    assert json.loads(result.output)["decisions"][0]["status"] == "matched"
    model(tmp_path, [TWO])
    assert decision(tmp_path, ROW)["status"] == "review"


@pytest.mark.parametrize(
    "bad",
    [
        dict(ROW, owned="true"),
        dict(ROW, entries=[]),
        dict(ROW, entries=["unstructured"]),
        dict(ROW, url="https://example.org"),
        dict(ROW, profile="other"),
    ],
)
def test_invalid_release(tmp_path: Path, bad: dict) -> None:
    with pytest.raises(ValueError):
        match_releases(tmp_path, [bad])


def test_multiple_distinct_local_folders_are_ambiguous(tmp_path: Path) -> None:
    p = model(tmp_path, ["sea/" + ONE])
    q = p.with_name("Other.md")
    q.write_text(p.read_text().replace("sea/", "swamp/"))
    assert all(d["status"] == "review" for d in match_releases(tmp_path, [ROW])["decisions"])
    q.write_text(p.read_text())
    assert all(d["status"] == "matched" for d in match_releases(tmp_path, [ROW])["decisions"])


def test_bad_partial_folder_metadata(tmp_path: Path) -> None:
    model(tmp_path, [ONE], "source_folder: 12\n")
    assert decision(tmp_path, ROW)["status"] == "review"


def test_pose_profile_requires_existing_set_and_exact_count(tmp_path: Path) -> None:
    model(tmp_path, ["Army/Guard"], "pose_count: 2\n")
    row: dict = dict(ROW, profile="poses", entries=["-Guard - 2 poses - 50mm base", "-King - bust"])
    assert decision(tmp_path, row)["status"] == "review"
    folder = tmp_path / "Sets"
    folder.mkdir()
    p = folder / "Witches.md"
    p.write_text("---\nkind: set\ncreator: Test Studio\nmmf_id: 100\n---\n")
    d = decision(tmp_path, row)
    assert d["status"] == "matched" and d["evidence"] == [row["entries"][0]]
    assert (
        decision(tmp_path, dict(row, entries=["Guard - 1 pose - 50mm base"]))["status"] == "review"
    )
    assert decision(tmp_path, dict(row, entries=["Guard - bust"]))["status"] == "review"
    assert decision(tmp_path, dict(row, entries=row["entries"] * 2))["status"] == "review"
    model(tmp_path, ["Army/Guard"], "pose_count: true\n")
    assert (
        decision(tmp_path, dict(row, entries=["Guard - 1 pose - 25mm base"]))["status"] == "review"
    )
    model(tmp_path, ["Army/Guard"], "pose_count: 2\n")
    (tmp_path / "Models" / p.name).write_text("Ambiguous link")
    assert decision(tmp_path, row)["status"] == "review"
