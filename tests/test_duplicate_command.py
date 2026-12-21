"""Verify audit integration without modifying the source or vault."""

import json
from pathlib import Path

from typer.testing import CliRunner

from stl_curator.cli import app


def test_duplicate_report_keeps_release_and_pose_ids_distinct(tmp_path: Path) -> None:
    store = tmp_path / "store"
    vault = tmp_path / "vault"
    store.mkdir()
    for name in ["left", "right"]:
        (store / (name + ".lys")).write_bytes(b"example")
    models = vault / "Models"
    models.mkdir(parents=True)
    mapping = tmp_path / "owners.json"
    mapping.write_text(json.dumps({"left.lys": "Models/A", "right.lys": "Models/B"}))
    (models / "A.md").write_text("---\nmmf_pose_ids: [8,9]\nmmf_release_id: 50\n---\nMy edits")
    (models / "B.md").write_text("---\nmmf_pose_ids: {Pose: 12}\nmmf_release_id: 50\n---\n")
    out = tmp_path / "result"
    args = [
        "duplicates",
        "--support-aware",
        "--store-root",
        str(store),
        "--vault",
        str(vault),
        "--owners",
        str(mapping),
        "--output",
        str(out),
        "--cache",
        str(tmp_path / "audit.jsonl"),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    report = json.loads((out / "duplicates.json").read_text())
    assert report["support_geometry"] == []
    assert len(report["exact"]) == 1
    (group,) = report["catalog"]
    assert group["type"] == "identical_files"
    assert group["sources"]["Models/A"]["mmf_ids"] == [8, 9]
    assert group["sources"]["Models/B"]["release_ids"] == [50]
    assert (models / "A.md").read_text().endswith("My edits")
    assert CliRunner().invoke(app, args).exit_code != 0
    assert (
        CliRunner()
        .invoke(
            app,
            [*args[:-4], "--output", str(vault / "out"), "--cache", str(tmp_path / "cache.jsonl")],
        )
        .exit_code
        != 0
    )
    assert not (vault / "out").exists()


def test_main_url_with_pose_ids(tmp_path: Path) -> None:
    from stl_curator.duplicate_command import read_notes

    folder = tmp_path / "Models"
    folder.mkdir()
    (folder / "Hero.md").write_text(
        "---\nmmf: https://www.myminifactory.com/object/3d-print-hero-11\nmmf_pose_ids: [12]\n---\n"
    )
    assert read_notes(tmp_path, {}, [])["Models/Hero"]["mmf_ids"] == [11, 12]


def test_preserve_non_stl_manifest_files(tmp_path: Path) -> None:
    from stl_curator.duplicate_command import read_notes

    folder = tmp_path / "catalog" / "items"
    folder.mkdir(parents=True)
    (folder / "Hero.md").write_text("# Hero")
    manifests = folder.parent / "manifests"
    manifests.mkdir()
    files = ["hero.stl", "hero.ply", "base.custom"]
    (manifests / "hero.json").write_text(
        json.dumps(
            {"note_path": "catalog/items/Hero.md", "files": [{"relative_path": p} for p in files]}
        )
    )
    assert read_notes(tmp_path, {}, [])["catalog/items/Hero"]["files"] == sorted(files)


def test_ingest_model_frontmatter_without_owners(tmp_path: Path) -> None:
    from stl_curator.duplicate_command import read_notes

    folder = tmp_path / "models"
    folder.mkdir()
    (folder / "fox.md").write_text(
        "---\nmmf_id: 120\nfiles:\n- path: Fox/fox.stl\n  hash: ignored\n---\n"
    )
    note = read_notes(tmp_path, {}, [])["models/fox"]
    assert note["files"] == ["Fox/fox.stl"]
    assert note["mmf_ids"] == [120]
