import hashlib
import json
from codecs import BOM_UTF8
from pathlib import Path

import frontmatter
import pytest

from stl_curator.catalog_notes import (
    CatalogBuild,
    CatalogFile,
    CatalogItem,
    CatalogPose,
    CatalogSet,
    write_catalog,
)


def test_interrupted_initial_pair_write_can_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stl_curator import catalog_notes

    atomic_write = catalog_notes._atomic_write
    writes = 0

    def interrupted_write(path: Path, data: bytes) -> None:
        nonlocal writes
        writes += 1
        if writes == 2:
            raise OSError("interrupted")
        atomic_write(path, data)

    item = CatalogItem("chair", "Chair", ())
    with monkeypatch.context() as patch:
        patch.setattr(catalog_notes, "_atomic_write", interrupted_write)
        with pytest.raises(OSError, match="interrupted"):
            write_catalog(tmp_path, items=[item])

    write_catalog(tmp_path, items=[item])
    assert "# Chair" in (tmp_path / "catalog/items/chair.md").read_text()
    assert (
        json.loads((tmp_path / "catalog/manifests/item-chair.json").read_bytes())["id"] == "chair"
    )
    assert write_catalog(tmp_path, items=[item]) == []


def test_interrupted_update_keeps_generated_fields_refreshable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from stl_curator import catalog_notes

    original = CatalogItem("chair", "Original", (), semantic_tags=("old",))
    updated = CatalogItem("chair", "Updated", (), semantic_tags=("updated",))
    write_catalog(tmp_path, items=[original])
    path = tmp_path / "catalog/items/chair.md"
    with path.open("a", encoding="utf-8") as stream:
        stream.write("\nHandwritten notes.\n")
    manifest = tmp_path / "catalog/manifests/item-chair.json"
    atomic_write = catalog_notes._atomic_write

    def interrupted_write(path: Path, data: bytes) -> None:
        if path == manifest and "# Updated" in (tmp_path / "catalog/items/chair.md").read_text():
            raise OSError("interrupted")
        atomic_write(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(catalog_notes, "_atomic_write", interrupted_write)
        with pytest.raises(OSError, match="interrupted"):
            write_catalog(tmp_path, items=[updated])
    write_catalog(tmp_path, items=[updated])
    final = CatalogItem("chair", "Final", (), semantic_tags=("final",))
    write_catalog(tmp_path, items=[final])
    note = frontmatter.load(path)
    assert "# Final" in note.content
    assert note["tags"] == ["final"]
    assert "Handwritten notes." in note.content
    assert write_catalog(tmp_path, items=[final]) == []


def test_standalone_prop_only_tags_structured_facts(tmp_path):
    item = CatalogItem(
        "chair",
        "Chair",
        (
            CatalogFile("kit/chair.stl", "stl"),
            CatalogFile("kit/supported.jpg", "jpg"),
            CatalogFile("kit/readme.txt", "txt"),
        ),
        semantic_tags=("prop", "chair"),
        description="A short-backed chair.",
        preview="previews/chair.png",
    )
    write_catalog(tmp_path, items=[item])
    path = tmp_path / "catalog/items/chair.md"
    note = frontmatter.load(path)
    assert set(note["tags"]) == {"format/stl", "prop", "chair"}
    assert note["id"] == "chair"
    assert note["kind"] == "item"
    assert "part_count" not in note
    assert "A short-backed chair." in note.content
    assert "![[previews/chair.png]]" in note.content
    assert "kit/chair.stl" not in note.content
    manifest = json.loads((path.parent / "../manifests/item-chair.json").read_bytes())
    assert manifest["files"][0]["relative_path"] == "kit/chair.stl"
    assert note["manifest"] == "[[catalog/manifests/item-chair.json]]"
    assert "[File manifest](../manifests/item-chair.json)" in note.content


def test_pose_previews_and_both_support_states_with_explicit_evidence(tmp_path):
    item = CatalogItem(
        "dragon",
        "Dragon",
        (
            CatalogFile("flight.stl", "stl", "unsupported"),
            CatalogFile("flight.lys", "lys", "supported"),
            CatalogFile("roost.ctb", "chitubox"),
        ),
        poses=(
            CatalogPose("Flying", "Wings outstretched.", "previews/flying.png"),
            CatalogPose("Roosting"),
        ),
        configurations=(CatalogBuild("Flying", 2), CatalogBuild("Roosting", 4)),
    )
    write_catalog(tmp_path, items=[item])
    note = frontmatter.load(tmp_path / "catalog/items/dragon.md")
    assert set(note["tags"]) == {
        "format/stl",
        "format/lys",
        "format/chitubox",
        "supported",
        "unsupported",
    }
    assert "part_count" not in note
    assert "Flying: Wings outstretched." in note.content
    assert "![[previews/flying.png]]" in note.content
    assert "Roosting" in note.content
    assert len(list((tmp_path / "catalog/items").glob("*.md"))) == 1
    manifest = json.loads((tmp_path / "catalog/manifests/item-dragon.json").read_bytes())
    assert manifest["configurations"] == [
        {"name": "Flying", "part_count": 2},
        {"name": "Roosting", "part_count": 4},
    ]


def test_multipart_count_is_per_build_not_file_count(tmp_path):
    item = CatalogItem(
        "golem",
        "Golem",
        tuple(CatalogFile(f"part-{n}.stl", "stl") for n in range(6)),
        configurations=(CatalogBuild("Assembly", 3),),
    )
    write_catalog(tmp_path, items=[item])
    note = frontmatter.load(tmp_path / "catalog/items/golem.md")
    assert note["part_count"] == 3
    assert "parts/3" in note["tags"]
    assert "parts/6" not in note["tags"]


def test_set_and_item_links_resolve_without_legacy_writes(tmp_path):
    legacy = tmp_path / "models"
    legacy.mkdir()
    (legacy / "old.md").write_text("legacy")
    item = CatalogItem("chair", "Chair", (), set_id="craft")
    write_catalog(tmp_path, items=[item], sets=[CatalogSet("craft", "Craft", "[[Makers/Smith]]")])
    item_path = tmp_path / "catalog/items/chair.md"
    set_path = tmp_path / "catalog/sets/craft.md"
    assert "[Craft](../sets/craft.md)" in item_path.read_text()
    assert "[[catalog/sets/craft]]" == frontmatter.load(item_path)["set"]
    assert "[Chair](../items/chair.md)" in set_path.read_text()
    assert "[[Makers/Smith]]" == frontmatter.load(set_path)["creator"]
    assert (legacy / "old.md").read_text() == "legacy"
    assert (tmp_path / "catalog/manifests/set-craft.json").is_file()


def test_rerun_preserves_manual_content_tags_links_and_stable_paths(tmp_path):
    old = CatalogItem(
        "chair", "Chair", (CatalogFile("chair.stl", "stl"),), semantic_tags=("prop", "chair")
    )
    write_catalog(tmp_path, items=[old])
    path = tmp_path / "catalog/items/chair.md"
    note = frontmatter.load(path)
    note["tags"].remove("chair")
    note["tags"].append("furniture")
    note["creator"] = "[[My attribution]]"
    note.content += "\n\nA note I wrote. [[Campaign ideas]]"
    path.write_text(frontmatter.dumps(note), encoding="utf-8")
    new = CatalogItem(
        "chair",
        "Tall Chair",
        (CatalogFile("chair.lys", "lys"),),
        semantic_tags=("prop", "chair"),
        creator_link="[[Auto creator]]",
    )
    write_catalog(tmp_path, items=[new])
    note = frontmatter.load(path)
    assert "# Tall Chair" in note.content
    assert "A note I wrote. [[Campaign ideas]]" in note.content
    assert note["creator"] == "[[My attribution]]"
    assert set(note["tags"]) == {"format/lys", "prop", "furniture"}
    assert len(list(path.parent.glob("*.md"))) == 1
    files = [p for p in (tmp_path / "catalog").rglob("*") if p.is_file()]
    snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}
    write_catalog(tmp_path, items=[new])
    assert snapshot == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in files}


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_bom_note_refreshes_generated_fields_and_preserves_bytes(
    tmp_path: Path, newline: str
) -> None:
    initial = CatalogItem("chair", "Chair", (CatalogFile("chair.stl", "stl"),))
    updated = CatalogItem("chair", "Tall Chair", (CatalogFile("chair.lys", "lys"),))
    write_catalog(tmp_path, items=[initial], named_items=True)
    path = tmp_path / "catalog/items/Chair.md"
    annotation = "My handwritten note. [[Workshop]]"
    original = path.read_text(encoding="utf-8") + "\n" + annotation + "\n"
    path.write_bytes(BOM_UTF8 + original.replace("\n", newline).encode("utf-8"))
    manifest = tmp_path / "catalog/manifests/item-chair.json"

    write_catalog(tmp_path, items=[updated], named_items=True)
    contents = path.read_bytes()
    assert contents.startswith(BOM_UTF8)
    assert contents.endswith((newline + annotation + newline).encode("utf-8"))
    assert contents.count(b"\n") == contents.count(newline.encode())
    note_text = contents.decode("utf-8-sig").replace("\r\n", "\n")
    note = frontmatter.loads(note_text)
    assert note["title"] == "Tall Chair"
    assert note["tags"] == ["format/lys"]
    assert "# Tall Chair" in note.content
    assert list(path.parent.glob("*.md")) == [path]
    detail = json.loads(manifest.read_bytes())
    block = note.content.split("<!-- catalog:generated -->", 1)[1].split(
        "<!-- /catalog:generated -->", 1
    )[0]
    block = "<!-- catalog:generated -->" + block + "<!-- /catalog:generated -->"
    assert detail["generated"]["metadata"] == note.metadata
    assert detail["generated"]["block_sha256"] == hashlib.sha256(block.encode()).hexdigest()
    assert detail["note_path"] == "catalog/items/Chair.md"
    snapshot = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in (path, manifest)}
    assert write_catalog(tmp_path, items=[updated], named_items=True) == []
    assert snapshot == {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in snapshot}


def test_edits_inside_summary_are_not_overwritten(tmp_path):
    write_catalog(tmp_path, items=[CatalogItem("chair", "Chair", ())])
    path = tmp_path / "catalog/items/chair.md"
    path.write_text(path.read_text().replace("# Chair", "# My chair [[Workshop]]"))
    write_catalog(tmp_path, items=[CatalogItem("chair", "Tall chair", ())])
    assert "# My chair [[Workshop]]" in path.read_text()
    assert "# Tall chair" not in path.read_text()


def test_dry_run_does_not_write_or_create_output(tmp_path):
    output = tmp_path / "never-created"
    changes = write_catalog(output, items=[CatalogItem("chair", "Chair", ())], dry_run=True)
    assert set(changes) == {
        output / "catalog/items/chair.md",
        output / "catalog/manifests/item-chair.json",
    }
    assert not output.exists()


@pytest.mark.parametrize("bad_id", ["../outside", "a/b", "CON"])
def test_rejects_unsafe_ids_before_writing(tmp_path, bad_id):
    with pytest.raises(ValueError):
        write_catalog(tmp_path, items=[CatalogItem(bad_id, "Chair", ())])
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("preview", ["../image.png", "C:/image.png", "p/image.png|x"])
def test_rejects_unsafe_preview_targets(tmp_path, preview):
    with pytest.raises(ValueError):
        write_catalog(tmp_path, items=[CatalogItem("chair", "Chair", (), preview=preview)])
    assert not list(tmp_path.iterdir())


def test_local_cached_preview_has_clickable_fallback(tmp_path):
    preview = "file:///C:/STL%20Cache/chair.webp"
    write_catalog(tmp_path, items=[CatalogItem("chair", "Chair", (), preview=preview)])
    note = frontmatter.load(tmp_path / "catalog/items/chair.md")
    assert "![Preview](<file:///C:/STL%20Cache/chair.webp>)" in note.content
    assert "[Open preview](<file:///C:/STL%20Cache/chair.webp>)" in note.content


def test_unmanaged_note_collision_is_not_overwritten(tmp_path):
    destination = tmp_path / "catalog/items/chair.md"
    destination.parent.mkdir(parents=True)
    destination.write_text("My entirely separate note")
    with pytest.raises(ValueError, match="unmanaged"):
        write_catalog(tmp_path, items=[CatalogItem("chair", "Chair", ())])
    assert destination.read_text() == "My entirely separate note"
    assert not (tmp_path / "catalog/manifests").exists()


def test_manual_link_and_summary_stay_owned_even_if_future_source_matches(tmp_path):
    item = CatalogItem("chair", "Chair", (), creator_link="[[Auto]]")
    write_catalog(tmp_path, items=[item])
    path = tmp_path / "catalog/items/chair.md"
    path.write_text(
        path.read_text().replace("[[Auto]]", "[[Human]]").replace("# Chair", "# Tall Chair"),
        encoding="utf-8",
    )
    write_catalog(
        tmp_path, items=[CatalogItem("chair", "Tall Chair", (), creator_link="[[Human]]")]
    )
    write_catalog(tmp_path, items=[CatalogItem("chair", "Throne", (), creator_link="[[Later]]")])
    note = frontmatter.load(path)
    assert note["creator"] == "[[Human]]"
    assert "# Tall Chair" in note.content


def test_files_cannot_route_through_symlinked_output_directory(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    catalog = tmp_path / "catalog"
    catalog.mkdir()
    try:
        (catalog / "items").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("creating symlinks is not permitted on this machine")
    with pytest.raises(ValueError, match="aliased"):
        write_catalog(tmp_path, items=[CatalogItem("chair", "Chair", ())])
    assert not list(outside.iterdir())


def test_set_browsing_orders_titles_before_opaque_ids(tmp_path: Path) -> None:
    write_catalog(
        tmp_path,
        items=[
            CatalogItem("z", "Scout 01", (), set_id="kit"),
            CatalogItem("a", "Scout 02", (), set_id="kit"),
        ],
        sets=[CatalogSet("kit", "Scouts")],
    )
    note = (tmp_path / "catalog/sets/kit.md").read_text(encoding="utf-8")
    assert note.index("Scout 01") < note.index("Scout 02")


def test_renamed_member_updates_set_link(tmp_path: Path) -> None:
    item = CatalogItem("figure", "Figure", (), set_id="troop")
    group = CatalogSet("troop", "Troop")
    write_catalog(tmp_path, items=[item], sets=[group])
    folder = tmp_path / "catalog/items"
    (folder / "figure.md").rename(folder / "Troop member.md")
    write_catalog(tmp_path, items=[item], sets=[group])
    assert "../items/Troop%20member.md" in (tmp_path / "catalog/sets/troop.md").read_text(
        encoding="utf8"
    )
    assert not (folder / "figure.md").exists()


def test_readable_names_are_safe_and_do_not_take_over_other_notes(tmp_path: Path) -> None:
    folder = tmp_path / "catalog/items"
    folder.mkdir(parents=True)
    private = folder / "My Model.md"
    private.write_text("Personal")
    items = [
        CatalogItem("first", "My Model", ()),
        CatalogItem("second", "my: Model?", ()),
        CatalogItem("third", "CON", ()),
    ]
    write_catalog(tmp_path, items=items, named_items=True)
    assert private.read_text() == "Personal"
    names = [p.name.casefold() for p in folder.iterdir()]
    assert len(set(names)) == 4 and "con.md" not in names
    assert all(":" not in n and "?" not in n for n in names)
    assert write_catalog(tmp_path, items=reversed(items), named_items=True) == []


@pytest.mark.parametrize(
    "damaged",
    [
        b"Personal edit without frontmatter",
        BOM_UTF8 + b"Personal edit without frontmatter",
        BOM_UTF8 + b"---\nid: chair\nkind: item\nUnclosed frontmatter",
    ],
)
def test_damaged_identity_keeps_edited_file_in_place(tmp_path: Path, damaged: bytes) -> None:
    item = CatalogItem("chair", "Chair", ())
    write_catalog(tmp_path, items=[item], named_items=True)
    note = tmp_path / "catalog/items/Chair.md"
    note.write_bytes(damaged)
    with pytest.raises(ValueError, match="identity"):
        write_catalog(tmp_path, items=[item], named_items=True)
    assert list(note.parent.glob("*.md")) == [note]
    assert note.read_bytes() == damaged
