import json
from pathlib import Path

import frontmatter
import pytest
from typer.testing import CliRunner

from stl_curator.cli import app


def _fixture(tmp_path: Path) -> tuple[Path, Path]:
    source = tmp_path / "store" / "Market Chair"
    source.mkdir(parents=True)
    (source / "Market Chair.stl").write_bytes(b"fixture: no mesh reader should open it")
    return source.parent, tmp_path / "preview"


def test_catalog_dry_run_keeps_store_and_output_untouched(tmp_path: Path) -> None:
    store, output = _fixture(tmp_path)
    result = CliRunner().invoke(
        app,
        [
            "catalog",
            "--store-root",
            str(store),
            "--source",
            "Market Chair",
            "--vault",
            str(output),
            "--dry-run",
        ],
    )
    assert result.exit_code == 0, result.output
    assert not output.exists()
    assert sorted(p.name for p in (store / "Market Chair").iterdir()) == ["Market Chair.stl"]


def test_catalog_refuses_output_inside_store(tmp_path: Path) -> None:
    store, _ = _fixture(tmp_path)
    output = store / "bad-output"
    result = CliRunner().invoke(
        app,
        [
            "catalog",
            "--store-root",
            str(store),
            "--source",
            "Market Chair",
            "--vault",
            str(output),
        ],
    )
    assert result.exit_code != 0
    assert "inside the source store" in result.output
    assert not output.exists()


def test_catalog_generates_separate_readable_note_and_manifest(tmp_path: Path) -> None:
    store, output = _fixture(tmp_path)
    args = [
        "catalog",
        "--store-root",
        str(store),
        "--source",
        "Market Chair",
        "--vault",
        str(output),
    ]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    assert (output / "Start Here.md").is_file()
    assert (output / "catalog" / "inventory.json").is_file()
    notes = list((output / "catalog" / "items").glob("*.md"))
    assert len(notes) == 1
    body = notes[0].read_text(encoding="utf-8")
    assert "Market Chair" in body
    assert "format/stl" in body
    assert "fixture: no mesh reader" not in body
    assert CliRunner().invoke(app, args).exit_code == 0
    assert list((output / "catalog" / "items").glob("*.md")) == notes


def test_catalog_reuses_edited_note_after_widening_and_remount(tmp_path: Path) -> None:
    import shutil

    store = tmp_path / "first" / "3D Printing"
    item = store / "Studio/Release/Scout"
    item.mkdir(parents=True)
    (item / "Scout.stl").write_bytes(b"model")
    output = tmp_path / "vault"

    def scan(root: Path, scope: str, logical_store: str, destination: Path) -> Path:
        result = CliRunner().invoke(
            app,
            [
                "catalog",
                "--store-root",
                str(root),
                "--source",
                scope,
                "--store-id",
                logical_store,
                "--vault",
                str(destination),
            ],
        )
        assert result.exit_code == 0, result.output
        catalog = destination / "catalog"
        inventory = json.loads((catalog / "inventory.json").read_bytes())
        assert inventory["store_id"] == logical_store
        assert len(inventory["items"]) == 1
        filename = "items/Scout.md"
        assert filename in (catalog / "Index.md").read_text(encoding="utf-8")
        return catalog / filename

    note = scan(store, "Studio/Release", "printing", output)
    with note.open("a", encoding="utf-8") as stream:
        stream.write("\nMy hand edit.\n")
    moved = tmp_path / "second" / "3D Printing"
    shutil.copytree(store, moved)
    assert scan(moved, "Studio", "printing", output) == note
    assert list(note.parent.glob("*.md")) == [note]
    assert "My hand edit." in note.read_text(encoding="utf-8")
    other = scan(moved, "Studio", "other-store", tmp_path / "other-vault")
    assert frontmatter.load(other)["id"] != frontmatter.load(note)["id"]
    captured = {p: p.read_bytes() for p in output.rglob("*") if p.is_file()}
    wrong_store = CliRunner().invoke(
        app,
        [
            "catalog",
            "--store-root",
            str(moved),
            "--source",
            "Studio",
            "--store-id",
            "accidental-typo",
            "--vault",
            str(output),
        ],
    )
    assert wrong_store.exit_code != 0
    assert captured == {p: p.read_bytes() for p in output.rglob("*") if p.is_file()}
    reused = CliRunner().invoke(
        app, ["catalog", "--store-root", str(moved), "--source", "Studio", "--vault", str(output)]
    )
    assert reused.exit_code == 0, reused.output
    assert captured == {p: p.read_bytes() for p in output.rglob("*") if p.is_file()}


def test_earlier_pilot_inventory_requires_explicit_migration(tmp_path: Path) -> None:
    store, output = _fixture(tmp_path)
    catalog = output / "catalog"
    catalog.mkdir(parents=True)
    old = b'{"schema_version":1,"sources":[],"items":[],"sets":[],"review":[]}'
    (catalog / "inventory.json").write_bytes(old)
    result = CliRunner().invoke(
        app,
        ["catalog", "--store-root", str(store), "--source", "Market Chair", "--vault", str(output)],
    )
    assert result.exit_code != 0
    assert "fresh vault" in result.output
    assert (catalog / "inventory.json").read_bytes() == old
    assert not (catalog / "items").exists()


def test_first_run_binds_store_before_new_notes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stl_curator import catalog_command

    store, output = _fixture(tmp_path)
    report = catalog_command._write_report

    def interrupted_report(path: Path, data: str, *, replace: bool) -> None:
        if path.name == "inventory.json":
            raise OSError("interrupted")
        report(path, data, replace=replace)

    with monkeypatch.context() as patch:
        patch.setattr(catalog_command, "_write_report", interrupted_report)
        with pytest.raises(OSError, match="interrupted"):
            catalog_command.run_catalog(
                store, [Path("Market Chair")], output, None, dry_run=False, store_id="custom"
            )
    catalog_command.run_catalog(store, [Path("Market Chair")], output, None, dry_run=False)
    assert len(list((output / "catalog/items").glob("*.md"))) == 1
    assert json.loads((output / "catalog/inventory.json").read_bytes())["store_id"] == "custom"


def test_catalog_tags_matching_ctb_slicer_files(tmp_path: Path) -> None:
    store, output = _fixture(tmp_path)
    (store / "Market Chair/Market Chair.ctb").write_bytes(b"synthetic")
    result = CliRunner().invoke(
        app,
        ["catalog", "--store-root", str(store), "--source", "Market Chair", "--vault", str(output)],
    )
    assert result.exit_code == 0, result.output
    (note,) = (output / "catalog/items").glob("*.md")
    assert "format/ctb" in note.read_text(encoding="utf-8")


def test_catalog_groups_poses_and_embeds_only_their_matched_preview(tmp_path: Path) -> None:
    from PIL import Image

    store = tmp_path / "store"
    for name in (
        "Release/Scout/Unsupported/Scout_pose_A.stl",
        "Release/Scout/Presupported/Scout_pose_A.stl",
        "Release/Scout/Presupported/Scout_pose_A.lys",
        "Release/Scout/Scout_pose_B.stl",
        "Release/Torchbearer/Torchbearer.stl",
    ):
        path = store / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    Image.new("RGB", (30, 20), "red").save(store / "Release/Scout/Scout_pose_B_preview.png")
    output = tmp_path / "preview"
    cache = tmp_path / "thumbs"
    result = CliRunner().invoke(
        app,
        [
            "catalog",
            "--store-root",
            str(store),
            "--source",
            "Release",
            "--vault",
            str(output),
            "--preview-cache",
            str(cache),
        ],
    )
    assert result.exit_code == 0, result.output
    notes = [p.read_text(encoding="utf-8") for p in (output / "catalog/items").glob("*.md")]
    assert len(notes) == 2
    scout = next(note for note in notes if "# Scout" in note)
    assert "format/lys" in scout and "unsupported" in scout and "parts/" not in scout
    assert "Pose a" in scout and "Pose b" in scout
    assert scout.count("![Preview]") == 1
    assert len(list(cache.rglob("*.webp"))) == 1
    assert len(list((output / "catalog/sets").glob("*.md"))) == 1


def test_guide_and_unrelated_images_are_not_item_previews(tmp_path: Path) -> None:
    import json

    from PIL import Image

    store = tmp_path / "store"
    item = store / "Release" / "Troll"
    item.mkdir(parents=True)
    (item / "Troll.stl").write_bytes(b"fixture")
    for name in ("assembly-guide.png", "Random Art.png"):
        Image.new("RGB", (10, 10)).save(item / name)
    vault = tmp_path / "local"
    result = CliRunner().invoke(
        app,
        [
            "catalog",
            "--store-root",
            str(store),
            "--source",
            "Release",
            "--vault",
            str(vault),
            "--preview-cache",
            str(tmp_path / "thumbs"),
        ],
    )
    assert result.exit_code == 0, result.output
    note = next((vault / "catalog/items").glob("*.md")).read_text(encoding="utf-8")
    assert "![Preview]" not in note
    record = json.loads((vault / "catalog/inventory.json").read_text(encoding="utf-8"))["items"][0]
    roles = {Path(f["path"]).name: f["preview_role"] for f in record["sidecars"]}
    assert roles == {"assembly-guide.png": "guide", "Random Art.png": "unknown"}


def test_catalog_emits_only_explicit_canonical_size_tags(tmp_path: Path) -> None:
    from stl_curator.catalog_command import _size_tags

    for size in ("tiny", "small", "medium", "large", "huge", "gigantic"):
        assert _size_tags(f"Model ({size.upper()})") == (f"size/{size}",)
    assert _size_tags("Large gate") == ()
    assert _size_tags("Model (Gargantuan)") == ()
    assert _size_tags("Model (small cut)") == ()
    assert _size_tags("Model (Small) (Large)") == ()

    store = tmp_path / "store"
    source = store / "Ape (Huge)"
    source.mkdir(parents=True)
    (source / "Ape (Huge).stl").write_bytes(b"fixture")
    output = tmp_path / "preview"
    args = ["catalog", "--store-root", str(store), "--source", source.name, "--vault", str(output)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    note = next((output / "catalog/items").glob("*.md"))
    text = note.read_text(encoding="utf-8")
    assert "size/huge" in text
    note.write_text(text.replace("size/huge", "size/large"), encoding="utf-8")
    assert CliRunner().invoke(app, args).exit_code == 0
    assert "size/large" in note.read_text(encoding="utf-8")
    assert "size/huge" not in note.read_text(encoding="utf-8")


def test_renamed_item_keeps_edits_and_navigation(tmp_path: Path) -> None:
    store, output = _fixture(tmp_path)
    args = [
        "catalog",
        "--store-root",
        str(store),
        "--source",
        "Market Chair",
        "--vault",
        str(output),
    ]
    runner = CliRunner()
    assert runner.invoke(app, args).exit_code == 0
    catalog = output / "catalog"
    (old,) = (catalog / "items").glob("*.md")
    assert old.name == "Market Chair.md"
    renamed = old.rename(old.with_name("Chair #1 (oak).md"))
    renamed.write_text(renamed.read_text(encoding="utf8") + "\nUser annotation.\n", encoding="utf8")
    for _ in range(2):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
        assert not old.exists()
        assert "items/Chair%20%231%20%28oak%29.md" in (catalog / "Index.md").read_text(
            encoding="utf8"
        )
        text = renamed.read_text(encoding="utf8")
        assert "User annotation." in text and "title: Market Chair" in text
        manifest = json.loads(next((catalog / "manifests").glob("item-*.json")).read_bytes())
        assert manifest["note_path"] == "catalog/items/Chair #1 (oak).md"
    old.write_bytes(renamed.read_bytes())
    result = runner.invoke(app, args)
    assert result.exit_code != 0 and "Duplicate" in result.output
    assert old.read_bytes() == renamed.read_bytes()
