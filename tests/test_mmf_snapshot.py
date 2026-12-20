"""Exercise partial and repeated MMF captures without network access."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from stl_curator.cli import app
from stl_curator.mmf_snapshot import snapshot

ROW: dict = {
    "title": " Boat ",
    "creator": "Studio",
    "owned": True,
    "url": "https://www.myminifactory.com/object/3d-print-boat-42?tracking=secret",
    "mmf_downloaded": False,
}
OTHER = dict(ROW, title="Barge", url="https://myminifactory.com/object/99")


def run(root: Path, rows: list, *args: str, error: bool = False) -> dict:
    path = root / "input.json"
    path.write_text(json.dumps(rows))
    result = CliRunner().invoke(app, ["mmf-snapshot", "--capture", str(path), *args])
    if error:
        assert result.exit_code == 2, result.output
        return {}
    assert result.exit_code == 0, (result.output, result.exception)
    return json.loads(result.stdout) if result.stdout else {}


def test_scope_count_and_private_metadata(tmp_path: Path) -> None:
    result = run(
        tmp_path, [ROW, dict(ROW, extra="secret")], "--creator", "Studio", "--expected", "2"
    )
    assert not result["complete"] and result["added"] == [42]
    assert "secret" not in json.dumps(result)
    assert result["listings"] == [dict(ROW, title="Boat", url=ROW["url"].split("?")[0])]
    assert not run(tmp_path, [ROW])["complete"]
    assert run(tmp_path, [ROW], "--expected", "1")["complete"]


def test_partial_then_complete_preserves_history_and_tracks_changes(tmp_path: Path) -> None:
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    run(tmp_path, [OTHER, ROW], "--expected", "2", "--output", str(first))
    original = first.read_bytes()
    run(
        tmp_path,
        [dict(OTHER, mmf_downloaded=True)],
        "--previous",
        str(first),
        "--output",
        str(second),
    )
    partial = json.loads(second.read_bytes())
    assert partial["not_seen"] == [42] and partial["changed"] == [99]
    assert len(partial["history"]) == 1 and len(partial["listings"]) == 1
    latest = run(
        tmp_path,
        [dict(OTHER, mmf_downloaded=True), dict(ROW, title="Sloop")],
        "--previous",
        str(second),
        "--expected",
        "2",
    )
    assert latest["added"] == latest["not_seen"] == latest["history"] == []
    assert latest["changed"] == [42] and latest["complete"]
    run(tmp_path, [ROW], "--output", str(first), error=True)
    run(tmp_path, [ROW], "--previous", str(first), "--creator", "Studio", error=True)
    assert first.read_bytes() == original


@pytest.mark.parametrize(
    "change",
    [
        {"owned": False},
        {"owned": "true"},
        {"mmf_downloaded": 0},
        {"creator": " "},
        {"url": "https://example.org/42"},
        {"title": None},
    ],
)
def test_reject_unverified_or_invalid_rows(tmp_path: Path, change: dict) -> None:
    data = tmp_path / "capture.json"
    data.write_text(json.dumps([dict(ROW, **change)]))
    with pytest.raises(ValueError):
        snapshot(data)


def test_reject_mixed_or_conflicting_captures(tmp_path: Path) -> None:
    run(tmp_path, [ROW, dict(ROW, title="Ship")], error=True)
    run(tmp_path, [ROW], "--creator", "Elsewhere", error=True)
    run(tmp_path, [ROW, OTHER], "--expected", "1", error=True)
    run(tmp_path, [], error=True)
