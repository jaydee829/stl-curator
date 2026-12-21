"""Regression cases for capturing and replaying reviewed catalogs."""

import json
import shutil
from pathlib import Path

import pytest

from stl_curator.curation import changes, record, replay


def fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "first mount"
    vault = tmp_path / "reviewed"
    bundle = tmp_path / "bundle"
    for folder in ["Models", "Sets", "Records", "Images"]:
        (vault / folder).mkdir(parents=True)
    model = root / "Kits/A & B.stl"
    model.parent.mkdir(parents=True)
    model.write_bytes(b"fake")
    evidence = {
        "path": "Kits/A & B.stl",
        "size": 4,
        "mtime_ns": model.stat().st_mtime_ns,
        "kind": "mesh",
    }
    (vault / "Images/pose.jpg").write_bytes(b"art")
    (vault / "Models/Scout.md").write_bytes(
        (
            "---\r\ntitle: Scout\r\nkind: item\r\nset: '[[Forest]]'\r\ntags: [custom]\r\n---\r\n"
            "## Ready\r\n![[pose.jpg]]\r\n[Piece](<" + model.as_uri() + ">)\r\nUser text.\r\n"
        ).encode()
    )
    (vault / "Sets/Forest.md").write_text("---\nkind: set\n---\n[[Scout]]")
    (vault / "Start Here.md").write_text("[[Forest]]")
    (vault / "Records/Curated membership.json").write_text(
        json.dumps(
            {
                "version": 2,
                "store_id": "test",
                "items": [{"note": "Scout.md", "set": "Forest", "files": [evidence["path"]]}],
                "unassigned": [],
            }
        )
    )
    (vault / "Records/Machine inventory.json").write_text(
        json.dumps(
            {
                "schema_version": 2,
                "store_id": "test",
                "sources": [{"scan_folders": ["Kits"]}],
                "review": [{"files": [evidence]}],
            }
        )
    )
    return root, vault, bundle


def test_remount_and_preserve_newer_edits(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    record(root, vault, bundle)
    assert root.as_uri() not in (bundle / "decisions.json").read_text()
    original = (vault / "Models/Scout.md").read_bytes()
    shutil.rmtree(vault)
    other = root.rename(tmp_path / "other")
    out = tmp_path / "result"
    replay(other, bundle, out)
    note = out / "Models/Scout.md"
    assert note.read_bytes() == original.replace(root.as_uri().encode(), other.as_uri().encode())
    changed = note.read_bytes().replace(b"tags: [custom]", b"tags: []\r\nrating: 5") + b"My edit"
    note.write_bytes(changed)
    assert replay(other, bundle, out)["preserved"] == 1
    assert note.read_bytes() == changed
    second = tmp_path / "second"
    record(other, out, second)
    replay(other, second, tmp_path / "again")
    assert (tmp_path / "again/Models/Scout.md").read_bytes() == changed


def test_drift_and_additions(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    record(root, vault, bundle)
    (root / "Kits/New.stl").touch()
    assert changes(root, bundle)["added"] == ["Kits/New.stl"]
    (root / "Kits/A & B.stl").write_text("changed")
    assert changes(root, bundle)["changed"] == ["Kits/A & B.stl"]
    with pytest.raises(ValueError, match="changed"):
        replay(root, bundle, tmp_path / "new")
    assert not (tmp_path / "new").exists()


def test_double_claim_and_unrelated_vault(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    record(root, vault, bundle)
    with pytest.raises(ValueError):
        replay(root, bundle, vault)
    path = vault / "Records/Curated membership.json"
    data = json.loads(path.read_bytes())
    data["items"] *= 2
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        record(root, vault, tmp_path / "invalid")


def test_tampered_media_or_paths_never_publish(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    record(root, vault, bundle)
    asset = next((bundle / "assets").iterdir())
    asset.write_bytes(b"other")
    with pytest.raises(ValueError):
        replay(root, bundle, tmp_path / "output")
    assert not (tmp_path / "output").exists()


def test_reconcile_ignores_scanner_regrouping_and_reports_new_evidence(tmp_path: Path) -> None:
    from stl_curator.curation import reconcile

    root, vault, bundle = fixture(tmp_path)
    record(root, vault, bundle)
    path = vault / "Records/Machine inventory.json"
    current = json.loads(path.read_bytes())
    current["review"].append(
        {"files": [{"kind": "mesh", "path": "Kits/New.stl", "size": 1, "mtime_ns": 2}]}
    )
    result = reconcile(bundle, current)
    assert result["items"][0]["sections"][0]["heading"] == "Ready"
    assert result["items"][0]["set_id"] == result["sets"][0]["id"]
    assert result["new"] == ["Kits/New.stl"]
    assert result["items"][0]["state"] == "confirmed"
    current["sources"] = [{"scan_folders": ["Other"]}]
    current["review"] = []
    assert reconcile(bundle, current)["items"][0]["state"] == "out_of_scope"
    current["sources"] = [{"scan_folders": ["Kits"]}]
    assert reconcile(bundle, current)["items"][0]["state"] == "review"
    current["store_id"] = "other"
    with pytest.raises(ValueError):
        reconcile(bundle, current)


def test_missing_art_stops_capture(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    (vault / "Images/pose.jpg").unlink()
    with pytest.raises(ValueError, match="image"):
        record(root, vault, bundle)


def test_preserve_remote_only_metadata_in_the_same_bundle(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from stl_curator.cli import app

    root, vault, bundle = fixture(tmp_path)
    library = tmp_path / "owned.csv"
    library.write_text(
        "title,mmf,owned\nScout,https://www.myminifactory.com/object/3d-print-scout-42,true\n"
    )
    result = CliRunner().invoke(
        app, ["mmf-import", "--library", str(library), "--vault", str(vault)]
    )
    assert result.exit_code == 0, result.output
    (remote,) = list((vault / "MMF").glob("*.md"))
    assert remote.name != "Scout.md"
    assert "local-unverified" in remote.read_text(encoding="utf8")
    record(root, vault, bundle)
    dest = tmp_path / "new"
    replay(root, bundle, dest)
    assert (dest / "MMF" / remote.name).read_bytes() == remote.read_bytes()


def test_monitor_reports_removal_and_honors_old_receipt(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    record(root, vault, bundle)
    out = tmp_path / "result"
    replay(root, bundle, out)
    note = out / "Models/Scout.md"
    original = note.read_bytes()
    (root / "Kits/A & B.stl").unlink()
    assert changes(root, bundle)["missing"] == ["Kits/A & B.stl"]
    with pytest.raises(ValueError, match="missing"):
        replay(root, bundle, out)
    assert note.read_bytes() == original


def test_monitor_only_explicit_root_artwork(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    photo = root / "Patrol.jpg"
    photo.write_bytes(b"original")
    path = vault / "Records/Machine inventory.json"
    scan = json.loads(path.read_bytes())
    scan["sets"] = [
        {
            "sidecars": [
                {
                    "path": photo.name,
                    "kind": "image",
                    "preview_role": "set",
                    "size": photo.stat().st_size,
                    "mtime_ns": photo.stat().st_mtime_ns,
                }
            ]
        }
    ]
    path.write_text(json.dumps(scan))
    record(root, vault, bundle)
    (root / "Other.jpg").touch()
    assert not any(changes(root, bundle).values())
    replay(root, bundle, tmp_path / "new")
    photo.write_bytes(b"replacement")
    assert changes(root, bundle)["changed"] == [photo.name]
    photo.unlink()
    assert changes(root, bundle)["missing"] == [photo.name]


def test_note_embeds_and_nested_media(tmp_path: Path) -> None:
    root, vault, bundle = fixture(tmp_path)
    (vault / "Images/poses").mkdir()
    (vault / "Images/poses/b.jpg").touch()
    page = vault / "Start Here.md"
    page.write_text("![[Forest#Details]] ![[Images/poses/b.jpg]]")
    record(root, vault, bundle)
    page.write_text("![[Images/missing/pose.jpg]]")
    with pytest.raises(ValueError, match="image"):
        record(root, vault, tmp_path / "invalid")


def test_mmf_nested_id_and_reserved_set_title(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from stl_curator.cli import app

    _, vault, _ = fixture(tmp_path)
    folder = vault / "MMF/Creator"
    folder.mkdir(parents=True)
    (folder / "Saved.md").write_text("---\nmmf_id: 42\n---\n")
    library = tmp_path / "owned.csv"
    library.write_text(
        "title,mmf,owned\nSaved,https://www.myminifactory.com/object/42,true\nForest,https://www.myminifactory.com/object/43,true\n"
    )
    result = CliRunner().invoke(
        app, ["mmf-import", "--library", str(library), "--vault", str(vault)]
    )
    assert result.exit_code == 0, result.output
    (added,) = list((vault / "MMF").glob("*.md"))
    assert added.name != "Forest.md"


def test_nested_sets_with_shared_basename_keep_distinct_members(tmp_path: Path) -> None:
    from stl_curator.curation import reconcile

    root, vault, bundle = fixture(tmp_path)
    folder = vault / "Sets/Parent"
    folder.mkdir()
    (folder / "Forest.md").write_text("[[Scout]]")
    model = vault / "Models/Scout.md"
    model.write_bytes(model.read_bytes().replace(b"[[Forest]]", b"[[Parent/Forest]]"))
    path = vault / "Records/Curated membership.json"
    data = json.loads(path.read_bytes())
    data["items"][0]["set"] = "Parent/Forest"
    path.write_text(json.dumps(data))
    record(root, vault, bundle)
    result = reconcile(bundle, json.loads((vault / "Records/Machine inventory.json").read_bytes()))
    sets = {row["note"]: row for row in result["sets"]}
    assert len(sets) == 2
    assert sets["Sets/Forest.md"]["members"] == []
    assert sets["Sets/Parent/Forest.md"]["members"] == [result["items"][0]["id"]]
    assert result["items"][0]["set_id"] == sets["Sets/Parent/Forest.md"]["id"]


def full_fixture(tmp_path: Path) -> tuple[Path, Path, Path]:
    root, vault, bundle = fixture(tmp_path)
    folder = vault / "Records/Full store"
    folder.mkdir()
    model = root / "Kits/A & B.stl"
    (folder / "inventory.jsonl").write_text(
        json.dumps({"path": "Kits/A & B.stl", "size": 4, "mtime_ns": model.stat().st_mtime_ns})
        + "\n"
    )
    (folder / "file-notes.json").write_text(json.dumps({"Kits/A & B.stl": "Models/Scout"}))
    (folder / "exceptions.json").write_text("[]")
    for name in ("Review", "Browse"):
        (vault / name).mkdir()
        (vault / name / "Index.md").write_text("[[Models/Scout]]")
    return root, vault, bundle


def test_full_replay_and_monitor(tmp_path: Path) -> None:
    root, vault, bundle = full_fixture(tmp_path)
    record(root, vault, bundle, full=True)
    new = tmp_path / "fresh"
    replay(root, bundle, new)
    assert (new / "Browse/Index.md").read_bytes() == (vault / "Browse/Index.md").read_bytes()
    (new / "Review/Index.md").write_text("Keep me")
    (root / "New").mkdir()
    (root / "New/export.stl").write_bytes(b"other")
    (root / "root.zip").write_bytes(b"archive")
    assert changes(root, bundle)["added"] == ["New/export.stl", "root.zip"]
    assert replay(root, bundle, new)["preserved"] == 1
    assert (new / "Review/Index.md").read_text() == "Keep me"
    (root / "Kits/A & B.stl").unlink()
    assert changes(root, bundle)["missing"] == ["Kits/A & B.stl"]
    with pytest.raises(ValueError, match="missing"):
        replay(root, bundle, tmp_path / "bad")


@pytest.mark.parametrize(
    "owner", [{}, {"Kits/A & B.stl": "Review/Index"}, {"Kits/A & B.stl": "Models/Gone"}]
)
def test_full_coverage(tmp_path: Path, owner: dict) -> None:
    root, vault, bundle = full_fixture(tmp_path)
    (vault / "Records/Full store/file-notes.json").write_text(json.dumps(owner))
    with pytest.raises(ValueError, match="assignment"):
        record(root, vault, bundle, full=True)
    assert not bundle.exists()


def test_full_workshop_and_sets(tmp_path: Path) -> None:
    from stl_curator.curation import reconcile

    root, vault, bundle = full_fixture(tmp_path)
    (vault / "Workshop").mkdir()
    (vault / "Workshop/Plate.md").write_text("Plate")
    result = record(root, vault, bundle, full=True)
    assert result["folders"] == 1
    assert "Workshop/Plate.md" in json.loads((bundle / "decisions.json").read_text())["notes"]
    scan = json.loads((vault / "Records/Machine inventory.json").read_bytes())
    data = reconcile(bundle, scan)
    assert data["items"][0]["set_id"] == data["sets"][0]["id"]


def test_full_duplicate_assignments(tmp_path: Path) -> None:
    root, vault, bundle = full_fixture(tmp_path)
    (vault / "Records/Full store/file-notes.json").write_text(
        '{"Kits/A & B.stl":"Models/Lost","Kits/A & B.stl":"Models/Scout"}'
    )
    with pytest.raises(ValueError, match="Duplicate"):
        record(root, vault, bundle, full=True)


def test_full_requires_explicit_archive_coverage(tmp_path: Path) -> None:
    root, vault, bundle = full_fixture(tmp_path)
    archive = root / "release.zip"
    archive.write_bytes(b"zip")
    folder = vault / "Records/Full store"
    with (folder / "inventory.jsonl").open("a") as stream:
        stream.write(
            json.dumps({"path": "release.zip", "size": 3, "mtime_ns": archive.stat().st_mtime_ns})
        )
    with pytest.raises(ValueError, match="release.zip"):
        record(root, vault, bundle, full=True)
    (folder / "exceptions.json").write_text('["release.zip"]')
    record(root, vault, bundle, full=True)


def test_full_cannot_capture_uninventoried_archive(tmp_path: Path) -> None:
    root, vault, bundle = full_fixture(tmp_path)
    (root / "new.zip").write_bytes(b"zip")
    with pytest.raises(ValueError, match="new.zip"):
        record(root, vault, bundle, full=True)
    assert not bundle.exists()


def test_monitor_reports_only_fresh_duplicate_groups(tmp_path: Path) -> None:
    from stl_curator.monitor import monitor_store

    root, vault, bundle = full_fixture(tmp_path)
    record(root, vault, bundle, full=True)
    (vault / "Models/Scout.md").write_text("User edit")
    moved = tmp_path / "new mount"
    root.rename(moved)
    assert not monitor_store(moved, bundle)["duplicates"]
    (moved / "renamed.obj").write_bytes(b"fake")
    (moved / "different.stl").write_bytes(b"test")
    (moved / "empty.stl").touch()
    (moved / "empty2.stl").touch()
    report = monitor_store(moved, bundle)
    assert report["duplicates"] == [
        {"paths": ["Kits/A & B.stl", "renamed.obj"], "existing_notes": ["Models/Scout.md"]}
    ]
    assert report["local"]["added"] == ["different.stl", "empty.stl", "empty2.stl", "renamed.obj"]
    assert str(moved) not in json.dumps(report)
    (moved / "Kits/A & B.stl").write_bytes(b"longer")
    (moved / "changed-copy.stl").write_bytes(b"longer")
    report = monitor_store(moved, bundle)
    assert report["local"]["changed"] == ["Kits/A & B.stl"]
    assert report["duplicates"][0]["paths"] == ["Kits/A & B.stl", "changed-copy.stl"]
    (moved / "Kits/A & B.stl").unlink()
    report = monitor_store(moved, bundle)
    assert report["local"]["missing"] == ["Kits/A & B.stl"]
    assert report["affected_notes"] == ["Models/Scout.md"]
    assert (vault / "Models/Scout.md").read_text() == "User edit"


def test_monitor_partial_library_does_not_reopen_unchanged_listings(tmp_path: Path) -> None:
    from typer.testing import CliRunner

    from stl_curator.cli import app
    from stl_curator.mmf_snapshot import snapshot

    root, _, bundle = full_fixture(tmp_path)
    record(root, tmp_path / "reviewed", bundle, full=True)
    old = tmp_path / "previous.json"
    capture = tmp_path / "library.json"
    rows = [
        {
            "url": f"https://myminifactory.com/object/{i}",
            "title": "Scout",
            "owned": True,
            "creator": "Studio",
            "mmf_downloaded": False,
        }
        for i in range(10, 14)
    ]
    capture.write_text(json.dumps(rows[:3]))
    old.write_text(json.dumps(snapshot(capture)))
    rows[1]["creator"] = "New Studio"
    capture.write_text(json.dumps([rows[0], rows[1], rows[3]]))
    args = [
        "monitor",
        "--store-root",
        str(root),
        "--bundle",
        str(bundle),
        "--capture",
        str(capture),
    ]
    assert CliRunner().invoke(app, args).exit_code == 2
    result = CliRunner().invoke(app, args + ["--previous", str(old), "--expected", "4"])
    assert result.exit_code == 0, result.output
    mmf = json.loads(result.stdout)["mmf"]
    assert not mmf["complete"]
    assert mmf["not_seen"] == [12]
    assert mmf["added"] == [13] and mmf["changed"] == [11]
    assert [row["url"] for row in mmf["review"]] == [rows[1]["url"], rows[3]["url"]]
