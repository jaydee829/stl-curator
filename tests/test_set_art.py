"""Set artwork selection in the catalog."""

import json
from pathlib import Path

import pytest
from PIL import Image

from stl_curator.catalog_command import run_catalog
from stl_curator.catalog_notes import CatalogItem, CatalogPose, CatalogSet, write_catalog


def test_fallback_one_per_member(tmp_path: Path) -> None:
    poses = (CatalogPose("a"), CatalogPose("b", preview="b.jpg"), CatalogPose("c", preview="c.jpg"))
    items = [
        CatalogItem("archer", "Archer", (), "army", poses=poses, preview="cover.jpg"),
        CatalogItem("sword", "Sword", (), "army", poses=poses),
        CatalogItem("axe", "Axe", (), "army"),
    ]
    write_catalog(tmp_path, items=items, sets=[CatalogSet("army", "Army")])
    note = (tmp_path / "catalog/sets/army.md").read_text(encoding="utf8")
    assert note.count("![[") == 2
    assert "cover.jpg" in note and "b.jpg" in note and "c.jpg" not in note
    assert "[Axe]" in note


def test_release_sheet_or_member_gallery(tmp_path: Path) -> None:
    root = tmp_path / "store"
    release = root / "Release"
    for name in ["Goblin Archer", "Goblin Captain"]:
        folder = release / name
        folder.mkdir(parents=True)
        (folder / f"{name}.stl").touch()
        Image.new("RGB", (10, 10), "red").save(folder / "preview.png")
    vault = tmp_path / "vault"

    def generate(expected: int) -> None:
        result = run_catalog(root, [release], vault, tmp_path / "cache", dry_run=False)
        note = next((vault / "catalog/sets").glob("*.md")).read_text(encoding="utf8")
        assert note.count("![Preview]") == expected
        assert result["image_embeds"] == 2 + expected
        assert "[Goblin Archer]" in note

    Image.new("RGB", (20, 20)).save(release / "manual.png")
    generate(2)
    Image.new("RGB", (20, 20)).save(release / "ABC.GroupPresNaming.WEBReady.jpg")
    generate(1)
    Image.new("RGB", (20, 20)).save(release / "DEF.GroupPresentation.png")
    generate(2)


def test_reviewed_root_art_is_explicit_and_replayable(tmp_path: Path) -> None:
    root = tmp_path / "store"
    folder = root / "Scouts"
    folder.mkdir(parents=True)
    for number in ("01", "02"):
        for part in ("body", "base"):
            (folder / f"Scout_{number}_{part}.stl").touch()
    vault = tmp_path / "vault"
    decisions = tmp_path / "review.json"
    art = root / "Studio - ABC.GroupPresNaming.jpg"
    Image.new("RGB", (200, 100)).save(art)

    def run(path: Path | None = None) -> dict:
        return run_catalog(root, [folder], vault, tmp_path / "cache", dry_run=False, decisions=path)

    run()
    original = json.loads((vault / "catalog/inventory.json").read_bytes())
    items = [
        {
            "key": row["id"],
            "title": row["title"],
            "path": "Scouts",
            "reason": "Verified",
            "replace_items": [row["id"]],
            "builds": [
                {
                    "name": "Standard",
                    "parts": [
                        {"name": p["title"], "files": p["files"]}
                        for p in row["choices"][0]["parts"]
                    ],
                }
            ],
        }
        for row in original["items"]
    ]
    assert len(items) == 2
    preview = {"path": art.name, "size": art.stat().st_size, "mtime_ns": art.stat().st_mtime_ns}
    group = {
        "key": "patrol",
        "title": "Patrol",
        "members": [i["key"] for i in items],
        "preview": preview,
    }
    data = {"schema_version": 1, "store_id": "3d-printing", "items": items, "sets": [group]}
    decisions.write_text(json.dumps(data))
    assert run(decisions)["sets"] == 1
    note = next(p for p in (vault / "catalog/sets").glob("reviewed-set-*.md"))
    body = note.read_text(encoding="utf8")
    assert body.count("![Preview]") == 1 and art.as_uri() in body
    note.write_text(body + "\nPersonal edit", encoding="utf8")
    run(decisions)
    assert "Personal edit" in note.read_text(encoding="utf8")
    for bad in [
        [],
        [dict(group, members=["unknown"])],
        [dict(group, preview=dict(preview, path="../escape.jpg"))],
        [dict(group, preview=dict(preview, size=0))],
    ]:
        decisions.write_text(json.dumps(dict(data, sets=bad)))
        with pytest.raises(ValueError):
            run(decisions)
    assert "Personal edit" in note.read_text(encoding="utf8")


def test_discovery_only_lists_root_sheets(tmp_path: Path) -> None:
    from stl_curator.catalog_art import root_candidates

    (tmp_path / "nested").mkdir()
    for name in (
        "nested/X.GroupPres.jpg",
        "A.IndPres.jpg",
        "B.GroupPres.Guide.png",
        "C.GroupPres.jpg",
        "X.GroupPresentationNames.png",
        "Y.GroupPresentationVerticalWEBReady.jpg",
    ):
        (tmp_path / name).touch()
    assert [i["path"] for i in root_candidates(tmp_path)] == [
        "C.GroupPres.jpg",
        "X.GroupPresentationNames.png",
        "Y.GroupPresentationVerticalWEBReady.jpg",
    ]
