"""Regression tests for reviewed local assignments."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from stl_curator.cli import app


def _pilot(tmp_path: Path) -> tuple[list[str], dict, Path]:
    store = tmp_path / "store"
    family = store / "Studio" / "Kit"
    family.mkdir(parents=True)

    def variant(name: str) -> dict:
        path = family / name
        path.write_bytes(b"fixture")
        return {
            "path": path.relative_to(store).as_posix(),
            "size": 7,
            "mtime_ns": path.stat().st_mtime_ns,
        }

    a = variant("Panel_Left.stl")
    b = variant("Panel_Left_supported.stl")
    c = variant("Panel_Right.stl")
    variant("Rail.stl")
    variant("Window.stl")
    item = {
        "key": "panels",
        "title": "Wall assembly",
        "path": "Studio/Kit",
        "reason": "Cut plan labels both sides",
        "builds": [
            {
                "name": "Two cuts",
                "parts": [
                    {"name": "Left", "files": [a, {**b, "support": "supported"}]},
                    {"name": "Right", "files": [c]},
                ],
            }
        ],
    }
    decisions = {"schema_version": 1, "store_id": "3d-printing", "items": [item]}
    args = [
        "catalog",
        "--store-root",
        str(store),
        "--source",
        "Studio",
        "--vault",
        str(tmp_path / "vault"),
        "--decisions",
        str(tmp_path / "private.json"),
    ]
    return args, decisions, tmp_path / "vault" / "catalog"


def _run(args: list[str], data: dict, success: bool = True) -> None:
    Path(args[-1]).write_text(json.dumps(data), encoding="utf-8")
    result = CliRunner().invoke(app, args)
    assert (result.exit_code == 0) == success, (result.output, result.exception)


def test_reviewed_variants_preserve_edits_and_group_unassigned_files(tmp_path: Path) -> None:
    args, data, output = _pilot(tmp_path)
    _run(args, data)
    (note,) = (output / "items").glob("*.md")
    body = note.read_text(encoding="utf-8")
    assert "parts/2" in body and "supported" in body and "Two cuts" in body
    note.write_text(body + "\nKeep this.\n", encoding="utf-8")
    _run(args, data)
    assert list((output / "items").glob("*.md")) == [note]
    assert "Keep this." in note.read_text(encoding="utf-8")
    report = (output / "Review.md").read_text(encoding="utf-8")
    assert report.count("Studio/Kit") == 1 and "Rail.stl" in report and "Window.stl" in report
    assert "Panel_Left" not in report
    assert "Review.md" in (output / "Index.md").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "failure", ["stale", "overlap", "missing", "omitted", "version", "store", "path"]
)
def test_unsafe_replay_preserves_last_publication(tmp_path: Path, failure: str) -> None:
    args, data, output = _pilot(tmp_path)
    _run(args, data)
    before = {p: p.read_bytes() for p in output.rglob("*") if p.is_file() and p.name != "Review.md"}
    item = data["items"][0]
    if failure == "stale":
        (tmp_path / "store/Studio/Kit/Panel_Left.stl").write_bytes(b"changed!")
    elif failure == "overlap":
        data["items"].append({**item, "key": "other"})
    elif failure == "missing":
        (tmp_path / "store/Studio/Kit/Panel_Left.stl").unlink()
    elif failure == "omitted":
        result = CliRunner().invoke(app, args[:-2])
        assert result.exit_code != 0
    elif failure == "version":
        data["schema_version"] = 9
    elif failure == "store":
        data["store_id"] = "elsewhere"
    else:
        item["path"] = "../escape"
    if failure != "omitted":
        _run(args, data, False)
    if failure in {"stale", "overlap", "missing"}:
        assert "Publication paused" in (output / "Review.md").read_text(encoding="utf-8")
    assert all(p.read_bytes() == content for p, content in before.items())


def test_first_conflict_does_not_link_to_unpublished_inventory(tmp_path: Path) -> None:
    args, data, output = _pilot(tmp_path)
    data["items"].append({**data["items"][0], "key": "other"})
    _run(args, data, False)
    assert "inventory.json" not in (output / "Review.md").read_text(encoding="utf-8")


def test_review_preserves_unmanaged_feedback_across_success_and_conflict(tmp_path: Path) -> None:
    args, data, output = _pilot(tmp_path)
    output.mkdir(parents=True)
    report = output / "Review.md"
    report.write_text("Personal notes\n", encoding="utf-8")
    _run(args, data)
    assert "Personal notes" in report.read_text(encoding="utf-8")
    report.write_text(
        report.read_text(encoding="utf-8") + "Additional feedback\n", encoding="utf-8"
    )
    data["items"].append({**data["items"][0], "key": "other"})
    _run(args, data, False)
    text = report.read_text(encoding="utf-8")
    assert (
        "Personal notes" in text and "Additional feedback" in text and "Publication paused" in text
    )


def test_partial_build_links_pieces_without_claiming_total(tmp_path: Path) -> None:
    args, data, output = _pilot(tmp_path)
    item = data["items"][0]
    item["builds"][0]["complete"] = False
    _run(args, data)
    (note,) = (output / "items").glob("*.md")
    text = note.read_text(encoding="utf8")
    assert "### Two cuts" in text and "Panel_Left_supported.stl" in text
    assert "parts unknown" not in text and "parts/2" not in text


def test_removed_frontmatter_tag_stays_out_of_visible_tags(tmp_path: Path) -> None:
    args, data, output = _pilot(tmp_path)
    data["items"][0]["tags"] = ["arch"]
    _run(args, data)
    (note,) = (output / "items").glob("*.md")
    text = note.read_text(encoding="utf8")
    assert "#arch" in text
    note.write_text(text.replace("- arch\n", ""), encoding="utf8")
    _run(args, data)
    _run(args, data)
    assert "#arch" not in note.read_text(encoding="utf8")


def test_manual_attribution_overrides_visible_creator_and_mmf(tmp_path: Path) -> None:
    args, data, output = _pilot(tmp_path)
    data["items"][0].update(
        creator="First Studio", mmf_url="https://www.myminifactory.com/object/one"
    )
    _run(args, data)
    (note,) = (output / "items").glob("*.md")
    text = note.read_text(encoding="utf8")
    note.write_text(
        text.replace("First Studio", "Correct Studio", 1).replace("/object/one", "/object/two", 1),
        encoding="utf8",
    )
    _run(args, data)
    _run(args, data)
    updated = note.read_text(encoding="utf8")
    assert updated.count("Correct Studio") == 2
    assert updated.count("/object/two") == 2
    assert "First Studio" not in updated and "/object/one" not in updated
