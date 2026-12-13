from pathlib import Path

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
