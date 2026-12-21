"""Regression cases for applying MMF release evidence to a private vault."""

import json
from pathlib import Path

import frontmatter
import pytest
from typer.testing import CliRunner

from stl_curator.cli import app

URL = "https://www.myminifactory.com/object/3d-print-starlight-42"
ROW = {
    "url": URL,
    "creator": "Test Studio",
    "title": "Starlight Set",
    "owned": True,
    "entries": ["101 - Pilot (Medium)", "102 - Scout (Large)"],
}
BODY = b"\xef\xbb\xbf---\r\ncreator: Test Studio\r\nsource_folders: ['Ships/101 - Pilot (Medium)']\r\nset: '[[Patrol]]' # reviewed\r\nmmf_id: 91\r\n---\r\n\r\n# My notes  \r\n"


def prepare(root: Path, extra: bytes = b"") -> Path:
    p = root / "Models" / "Pilot.md"
    p.parent.mkdir()
    p.write_bytes(BODY.replace(b"creator:", extra + b"creator:"))
    (root / "rows.json").write_text(json.dumps([ROW]))
    return p


def run(root: Path, *options: str, ok: bool = True) -> str:
    result = CliRunner().invoke(
        app, ["mmf-enrich", "--vault", str(root), "--releases", str(root / "rows.json"), *options]
    )
    assert (result.exit_code == 0) == ok, (result.exception, result.output)
    return result.output


def test_default_preview_then_repeat_keeps_manual_edits(tmp_path: Path) -> None:
    p = prepare(tmp_path)
    art = tmp_path / "covers.json"
    art.write_text(json.dumps({"42": "Cover.png"}))
    (tmp_path / "Cover.png").touch()
    args = ("--artwork", str(art))
    assert "Models/Pilot.md" in run(tmp_path, *args)
    assert not (tmp_path / "MMF").exists() and p.read_bytes() == BODY
    run(tmp_path, *args, "--apply")
    page = tmp_path / "MMF/Releases/Starlight.md"
    rendered = page.read_text(encoding="utf8")
    assert "![[Cover.png" in rendered and "[[Models/Pilot" in rendered
    assert "102 - Scout" in rendered and URL in rendered
    assert p.read_bytes().endswith(BODY.split(b"---\r\n", 1)[1])
    post = frontmatter.loads(p.read_bytes().decode("utf-8-sig"))
    assert post["mmf_id"] == 91 and post["set"] == "[[Patrol]]"
    assert post["release"] == "[[MMF/Releases/Starlight]]" and post["mmf_release_id"] == 42
    assert post["ownership"] == "owned" and post["ownership_source"] == "release"
    page.write_bytes(page.read_bytes() + b"My additions")
    before = (p.read_bytes(), page.read_bytes())
    run(tmp_path, *args, "--apply")
    assert (p.read_bytes(), page.read_bytes()) == before


@pytest.mark.parametrize(
    "extra", [b"release: '[[Manual]]'\r\n", b"ownership: disputed\r\n", b"mmf_release_id: 41\r\n"]
)
def test_conflicting_metadata_is_review_only(tmp_path: Path, extra: bytes) -> None:
    p = prepare(tmp_path, extra)
    old = p.read_bytes()
    assert "Review" in run(tmp_path, "--apply")
    assert p.read_bytes() == old


def test_unverified_or_competing_membership_never_assigns(tmp_path: Path) -> None:
    p = prepare(tmp_path)
    rows = tmp_path / "rows.json"
    rows.write_text(json.dumps([dict(ROW, owned=False)]))
    preview = run(tmp_path)
    assert (
        "Review Models/Pilot.md · release membership matched but ownership is unverified" in preview
    )
    assert "0 releases · 0 updates" in preview and "Link " not in preview
    assert "ownership is unverified" in run(tmp_path, "--apply")
    assert not (tmp_path / "MMF").exists() and p.read_bytes() == BODY
    rows.write_text(json.dumps([ROW, dict(ROW, url=URL + "1")]))
    assert "Multiple possible entries" in run(tmp_path, "--apply")
    assert p.read_bytes() == BODY


def test_unsafe_art_aborts_before_write(tmp_path: Path) -> None:
    p = prepare(tmp_path)
    art = tmp_path / "covers.json"
    art.write_text(json.dumps({"42": "../outside.png"}))
    run(tmp_path, "--artwork", str(art), "--apply", ok=False)
    assert p.read_bytes() == BODY and not (tmp_path / "MMF").exists()


def test_existing_nonrelease_id_blocks_assignment(tmp_path: Path) -> None:
    p = prepare(tmp_path)
    (tmp_path / "Models/Scout.md").write_text("---\nmmf_id: 42\nkind: item\n---\n")
    assert "Review Models/Pilot.md · release 42 · existing identity conflict" in run(
        tmp_path, "--apply"
    )
    assert not (tmp_path / "MMF").exists() and p.read_bytes() == BODY


def test_reuse_owned_release_and_respect_manual_removal(tmp_path: Path) -> None:
    p = prepare(tmp_path)
    page = tmp_path / "MMF/Reviewed.md"
    page.parent.mkdir()
    original = (
        b"---\ncreator: Test Studio\nkind: release\nmmf_id: 42\nowned: true\n---\nHandcrafted\n"
    )
    page.write_bytes(original)
    run(tmp_path, "--apply")
    assert b"[[MMF/Reviewed]]" in p.read_bytes() and page.read_bytes() == original
    assert list(page.parent.rglob("*.md")) == [page]
    edited = p.read_bytes().replace(b"ownership_source: release\r\n", b"")
    assert edited != p.read_bytes()
    p.write_bytes(edited)
    assert "Review Models/Pilot.md" in run(tmp_path, "--apply")
    assert p.read_bytes() == edited


def test_changed_after_matching_aborts_before_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stl_curator import mmf_enrich

    p = prepare(tmp_path)
    original = mmf_enrich.match_releases

    def concurrent(vault: Path, rows: list[dict]) -> dict:
        report = original(vault, rows)
        p.write_bytes(BODY + b"Manual change")
        return report

    monkeypatch.setattr(mmf_enrich, "match_releases", concurrent)
    run(tmp_path, "--apply", ok=False)
    assert p.read_bytes() == BODY + b"Manual change"
    assert not (tmp_path / "MMF").exists()


def pose_release(
    root: Path, folder: str = "Sets", link: str = "Patrol", metadata: str = ""
) -> tuple[Path, Path]:
    p = prepare(root)
    p.write_text(
        f"---\ncreator: Test Studio\nsource_folders: ['Army/Guard']\npose_count: 2\nset: '[[{link}]]'\n---\n# Guard\n",
        encoding="utf8",
    )
    page = root / folder / "Patrol.md"
    page.parent.mkdir(parents=True, exist_ok=True)
    page.write_text(
        f"---\nkind: set\ncreator: Test Studio\nmmf_id: 42\n{metadata}---\n# Handcrafted\n",
        encoding="utf8",
    )
    row = dict(
        ROW,
        title="Patrol",
        profile="poses",
        entries=["-Guard - 2 poses - 50mm base", "-Wizard - 1 pose - 25mm base", "-Wizard - bust"],
    )
    (root / "rows.json").write_text(json.dumps([row]))
    return p, page


@pytest.mark.parametrize(
    ("folder", "link", "metadata"),
    [
        ("Sets", "Patrol", ""),
        ("Sets", "Sets/Patrol", "owned: true\n"),
        ("catalog/sets", "catalog/sets/Patrol", ""),
    ],
)
def test_pose_release_reuses_existing_set(
    tmp_path: Path, folder: str, link: str, metadata: str
) -> None:
    model, page = pose_release(tmp_path, folder, link, metadata)
    old = page.read_bytes()
    assert "Review" not in run(tmp_path, "--apply")
    post = frontmatter.load(model)
    assert post["release"] == f"[[{folder}/Patrol]]" and post["set"] == f"[[{link}]]"
    assert post["mmf_release_id"] == 42 and post["ownership"] == "owned"
    assert "0 updates" in run(tmp_path, "--apply")
    assert not (tmp_path / "MMF").exists() and page.read_bytes() == old


@pytest.mark.parametrize(("link", "metadata"), [("Unrelated", ""), ("Patrol", "owned: false\n")])
def test_pose_release_rejects_conflicting_set(tmp_path: Path, link: str, metadata: str) -> None:
    model, page = pose_release(tmp_path, link=link, metadata=metadata)
    old = model.read_bytes(), page.read_bytes()
    assert "Review" in run(tmp_path, "--apply")
    assert (model.read_bytes(), page.read_bytes()) == old and not (tmp_path / "MMF").exists()


def test_numbered_profile_does_not_reuse_set(tmp_path: Path) -> None:
    model, page = pose_release(tmp_path)
    model.write_bytes(BODY)
    (tmp_path / "rows.json").write_text(json.dumps([ROW]))
    old = page.read_bytes()
    assert "Review" in run(tmp_path, "--apply")
    assert model.read_bytes() == BODY and page.read_bytes() == old


def test_missing_or_ambiguous_pose_set_never_creates_a_duplicate(tmp_path: Path) -> None:
    model, page = pose_release(tmp_path)
    old = model.read_bytes()
    page.rename(tmp_path / "Patrol.md")
    assert "Review" in run(tmp_path, "--apply")
    assert not (tmp_path / "MMF").exists() and model.read_bytes() == old
    page.write_bytes((tmp_path / "Patrol.md").read_bytes())
    assert "Review" in run(tmp_path, "--apply")
    assert not (tmp_path / "MMF").exists() and model.read_bytes() == old
