import json
import os
from pathlib import Path

import pytest

from stl_curator.catalog_inventory import build_catalog_inventory


def fixture(store, paths):
    for rel in paths:
        path = store / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic non-mesh data")


def test_release_items_are_not_kit_parts(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Goblin Archer/Goblin Archer.stl",
            "Release/Goblin Captain/Goblin Captain.stl",
            "Release/Goblin Captain/preview.png",
            "Release/cover.jpg",
            "Release/package.zip",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    assert len(result["sets"]) == 1
    release = result["sets"][0]
    assert release["item_ids"] == [item["id"] for item in result["items"]]
    assert [item["title"] for item in result["items"]] == ["Goblin Archer", "Goblin Captain"]
    assert result["review"] == []
    assert release["sidecars"][0]["path"] == "Release/cover.jpg"
    assert release["sidecars"][1]["opened"] is False
    assert result["items"][1]["sidecars"][0]["path"] == "Release/Goblin Captain/preview.png"


def test_poses_and_formats_are_not_parts(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Dirk/Unsupported/Dirk_pose_A.stl",
            "Release/Dirk/Presupported/Dirk_pose_A.stl",
            "Release/Dirk/Presupported/Dirk_pose_A.lys",
            "Release/Dirk/Dirk_pose_B.stl",
            "Release/Dirk/Dirk_pose_B_preview.png",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    item = result["items"][0]
    assert len(result["items"]) == 1
    assert result["sets"] == []
    assert [choice["kind"] for choice in item["choices"]] == ["pose", "pose"]
    assert [choice["part_count"] for choice in item["choices"]] == [1, 1]
    files = item["choices"][0]["parts"][0]["files"]
    assert {(f["format"], f["support"]) for f in files} == {
        ("stl", "unsupported"),
        ("stl", "supported"),
        ("lys", "supported"),
    }
    assert item["choices"][1]["sidecars"][0]["kind"] == "image"
    assert result["review"] == []


def test_alternate_multipart_hull_and_guide(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Skiff/Skiff_build_solid_hull.stl",
            "Release/Skiff/Skiff_build_split_hull_part_1.stl",
            "Release/Skiff/Skiff_build_split_hull_part_2.stl",
            "Release/Skiff/assembly.pdf",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    assert len(result["items"]) == 1
    (item,) = result["items"]
    assert item["title"] == "Skiff"
    assert [c["kind"] for c in item["choices"]] == ["build", "build"]
    assert [c["part_count"] for c in item["choices"]] == [1, 2]
    assert item["sidecars"][0]["kind"] == "guide"
    assert result["review"] == []


def test_ambiguous_names_and_archive_only_source_stay_visible(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Model_001.stl",
            "Release/Model_002.stl",
            "Release/Red Archer leftish.stl",
            "Release/Red Archer rightish.stl",
            "Release/reference.pdf",
            "Archive/only.7z",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release", "Archive"])
    assert result["items"] == []
    assert result["sets"] == []
    review_files = [f for entry in result["review"] for f in entry["files"]]
    assert len(review_files) == 6
    archive = next(f for f in review_files if f["kind"] == "archive")
    assert archive == {
        "path": "Archive/only.7z",
        "kind": "archive",
        "format": "7z",
        "size": 23,
        "mtime_ns": (tmp_path / "Archive/only.7z").stat().st_mtime_ns,
        "opened": False,
    }


def test_scoped_ids_rerun_invariant_and_no_content_reads(tmp_path, monkeypatch):
    paths = ["One/Imp/Imp.stl", "Two/Imp/Imp.stl", "Outside/Other.stl"]
    fixture(tmp_path, paths)
    before = [(p, (tmp_path / p).stat().st_mtime_ns) for p in paths]

    def no_open(*args, **kwargs):
        raise AssertionError("inventory opened source content")

    monkeypatch.setattr("builtins.open", no_open)
    monkeypatch.setattr(Path, "open", no_open)
    monkeypatch.setattr(os, "open", no_open)
    first = build_catalog_inventory(tmp_path, ["One", tmp_path / "Two"])
    second = build_catalog_inventory(tmp_path, ["Two", "One"])
    assert json.dumps(first) == json.dumps(second)
    assert len({item["id"] for item in first["items"]}) == 2
    assert [(p, (tmp_path / p).stat().st_mtime_ns) for p in paths] == before
    assert not list(tmp_path.glob("**/*.md"))


def test_store_relative_ids_survive_remount_and_narrower_selections(tmp_path: Path) -> None:
    first = tmp_path / "disk-a" / "3D Printing"
    second = tmp_path / "disk-b" / "3D Printing"
    files = [
        "Studio/Release/Imp/Supported/Imp_pose_A_part_1.stl",
        "Studio/Release/Scout/Scout.stl",
        "Other/Release/Imp/Supported/Imp_pose_A_part_1.stl",
    ]
    for store in (first, second):
        fixture(store, files)
    broad = build_catalog_inventory(first, ["Studio", "Other"])
    moved = build_catalog_inventory(second, ["Studio", "Other"])
    release = build_catalog_inventory(second, ["Studio/Release"])
    narrow = build_catalog_inventory(second, ["Studio/Release/Imp/Supported"])

    def item_ids(inventory: dict, path: str) -> tuple[str, str, str]:
        item = next(row for row in inventory["items"] if row["path"] == path)
        (choice,) = item["choices"]
        (part,) = choice["parts"]
        return item["id"], choice["id"], part["id"]

    assert moved["sources"] == broad["sources"]
    assert broad["sets"][0]["id"] == moved["sets"][0]["id"] == release["sets"][0]["id"]
    item_path = "Studio/Release/Imp"
    expected = item_ids(broad, item_path)
    for inventory in (moved, release, narrow):
        assert item_ids(inventory, item_path) == expected
    assert set(expected).isdisjoint(item_ids(broad, "Other/Release/Imp"))
    assert len(narrow["items"]) == 1


def test_links_are_skipped_and_linked_source_roots_rejected(tmp_path):
    fixture(tmp_path, ["Source/Imp/Imp.stl", "Hidden/Troll/Troll.stl"])
    try:
        (tmp_path / "Source/jump").symlink_to(tmp_path / "Hidden", target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    result = build_catalog_inventory(tmp_path, ["Source"])
    assert [i["title"] for i in result["items"]] == ["Imp"]
    assert any(r["reason"] == "linked_path" for r in result["review"])
    with pytest.raises(ValueError, match="link"):
        build_catalog_inventory(tmp_path, ["Source/jump/Troll"])


def test_sibling_variant_scopes_make_one_item_without_scanning_other_siblings(
    tmp_path: Path,
) -> None:
    fixture(
        tmp_path,
        [
            "Studio/Scout/Supported/Scout.stl",
            "Studio/Scout/Unsupported/Scout.stl",
            "Studio/Scout/Unselected/Trap.stl",
        ],
    )
    selection = ["Studio/Scout/Supported", "Studio/Scout/Unsupported"]
    result = build_catalog_inventory(tmp_path, selection)
    (item,) = result["items"]
    (choice,) = item["choices"]
    (part,) = choice["parts"]
    assert {f["support"] for f in part["files"]} == {"supported", "unsupported"}
    assert result["sources"][0]["scan_folders"] == selection
    assert choice["part_count"] == 1
    assert result["review"] == []


@pytest.mark.skipif(os.name != "nt", reason="Windows resolves selectors case-insensitively")
def test_selector_casing_keeps_stored_path_and_identity(tmp_path: Path) -> None:
    fixture(tmp_path, ["Studio/Scout/Scout.stl"])
    assert build_catalog_inventory(tmp_path, ["studio/scout"]) == build_catalog_inventory(
        tmp_path, ["Studio/Scout"]
    )


@pytest.mark.parametrize("roots", [[], ["."], ["../source"], ["One", "One/Sub"]])
def test_rejects_unbounded_outside_or_overlapping_inputs(tmp_path, roots):
    fixture(tmp_path, ["One/Sub/file.stl"])
    with pytest.raises(ValueError):
        build_catalog_inventory(tmp_path, roots)


def test_flat_release_requires_exact_variant_evidence_not_common_prefix(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Goblin Archer.stl",
            "Release/Goblin Archer_presupported.stl",
            "Release/Goblin Captain.stl",
            "Release/Goblin Captain.obj",
            "Release/Goblin Captain_preview.jpg",
            "Release/Goblin Misc.stl",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    assert [item["title"] for item in result["items"]] == ["Goblin Archer", "Goblin Captain"]
    assert [i["choices"][0]["part_count"] for i in result["items"]] == [1, 1]
    assert result["items"][1]["sidecars"][0]["path"] == "Release/Goblin Captain_preview.jpg"
    assert [r["path"] for r in result["review"]] == ["Release/Goblin Misc.stl"]


@pytest.mark.parametrize(
    ("folder", "names", "titles"),
    [
        (
            "Release",
            ["Crow.stl", "Crow_supported.stl", "Eagle.stl", "Eagle_supported.stl"],
            ["Crow", "Eagle"],
        ),
        ("Skiff", ["part_1.stl", "part_2.stl"], ["Skiff"]),
        (
            "Section",
            [
                "Hull Front.stl",
                "Hull Front_supported.stl",
                "Hull Rear.stl",
                "Hull Rear_supported.stl",
            ],
            [],
        ),
    ],
)
def test_same_evidence_groups_identically_at_wider_scope(
    tmp_path: Path, folder: str, names: list[str], titles: list[str]
) -> None:
    directory = f"Studio/{folder}"
    fixture(tmp_path, [f"{directory}/{name}" for name in names])
    narrow = build_catalog_inventory(tmp_path, [directory])
    wide = build_catalog_inventory(tmp_path, ["Studio"])
    for inventory in (narrow, wide):
        assert [row["title"] for row in inventory["items"]] == titles
    for key in ("sets", "items", "review"):
        assert [
            {k: v for k, v in row.items() if k not in {"source_id", "source_ids"}}
            for row in narrow[key]
        ] == [
            {k: v for k, v in row.items() if k not in {"source_id", "source_ids"}}
            for row in wide[key]
        ]


def test_unmarked_files_mixed_with_alternates_do_not_inflate_parts(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Skiff/Skiff_hull.stl",
            "Release/Skiff/Skiff_build_split_part_1.stl",
            "Release/Skiff/Skiff_build_split_part_2.stl",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    (item,) = result["items"]
    (choice,) = item["choices"]
    assert choice["kind"] == "build"
    assert choice["part_count"] is None
    (entry,) = result["review"]
    assert entry["reason"] == "unassigned_choice_files"
    assert [file["path"] for file in entry["files"]] == ["Release/Skiff/Skiff_hull.stl"]


def test_linked_files_do_not_enter_inventory(tmp_path):
    fixture(tmp_path, ["Source/Imp/Imp.stl", "Hidden/private.txt"])
    try:
        (tmp_path / "Source/Imp/guide.txt").symlink_to(tmp_path / "Hidden/private.txt")
    except OSError:
        pytest.skip("file symlinks unavailable")
    result = build_catalog_inventory(tmp_path, ["Source"])
    assert result["items"][0]["sidecars"] == []
    (entry,) = result["review"]
    assert entry["reason"] == "linked_path"
    assert entry["path"] == "Source/Imp/guide.txt"


def test_generic_parts_in_unidentified_release_stay_in_review(tmp_path):
    fixture(tmp_path, ["Release/Body.stl", "Release/Head.stl"])
    result = build_catalog_inventory(tmp_path, ["Release"])
    assert result["items"] == []
    assert len(result["review"]) == 2


def test_supported_export_prefix_needs_exact_item_folder_anchor(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Keeper/Keeper_base.stl",
            "Release/Keeper/STL_Keeper_Base_Supported.stl",
            "Release/Keeper/STL_Keeper_Base_Supported.lys",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    (item,) = result["items"]
    (choice,) = item["choices"]
    (part,) = choice["parts"]
    assert choice["part_count"] == 1
    assert len(part["files"]) == 3
    assert result["review"] == []


def test_unrecognized_siblings_within_item_folder_make_count_uncertain(tmp_path):
    fixture(tmp_path, ["Release/Keeper/Keeper_base.stl", "Release/Keeper/Keeper_leftish.stl"])
    result = build_catalog_inventory(tmp_path, ["Release"])
    (item,) = result["items"]
    (choice,) = item["choices"]
    assert choice["part_count"] is None
    assert "unresolved_meshes_in_item_folder" in choice["evidence"]
    assert [r["path"] for r in result["review"]] == ["Release/Keeper/Keeper_leftish.stl"]


def test_unclassified_suffix_under_anchored_item_is_not_a_new_item(tmp_path):
    fixture(
        tmp_path,
        [
            "Release/Ape/Ape_Base.stl",
            "Release/Ape/Ape_Body.stl",
            "Release/Ape/Ape_Sword.stl",
            "Release/Ape/STL_Ape_Sword_Supported.stl",
        ],
    )
    result = build_catalog_inventory(tmp_path, ["Release"])
    assert [item["title"] for item in result["items"]] == ["Ape"]
    assert any("Sword" in f["path"] for entry in result["review"] for f in entry["files"])
    assert result["items"][0]["choices"][0]["part_count"] is None


def test_nested_support_pair_is_not_item_among_unresolved_sections(tmp_path):
    section = "Release/Longship/Starboard"
    paths = [
        f"{section}/Hull Front Right.stl",
        f"{section}/Hull Front Right supported.stl",
        f"{section}/Hull Front Right supported.lys",
        f"{section}/Deck Upper Right.stl",
        f"{section}/Figurehead Lock.stl",
    ]
    fixture(tmp_path, paths)
    result = build_catalog_inventory(tmp_path, ["Release"])
    assert result["items"] == []
    assert result["sets"] == []
    assert sorted(f["path"] for r in result["review"] for f in r["files"]) == sorted(paths)


def test_set_membership_uses_item_locations_across_scope_boundaries(tmp_path: Path) -> None:
    fixture(
        tmp_path,
        [
            "Studio/Skiff/Skiff.stl",
            "Studio/Skiff/Scout/Scout.stl",
            "Studio/Release/Crow/Crow.stl",
            "Studio/Release/Imp/Imp.stl",
        ],
    )
    wide = build_catalog_inventory(tmp_path, ["Studio"])
    expected = {row["path"]: row["id"] for row in wide["sets"]}
    assert set(expected) == {"Studio/Skiff", "Studio/Release"}
    for scopes, name in [
        (["Studio/Skiff"], "Studio/Skiff"),
        (["Studio/Release/Crow", "Studio/Release/Imp"], "Studio/Release"),
    ]:
        narrow = build_catalog_inventory(tmp_path, scopes)
        (group,) = narrow["sets"]
        assert group["id"] == expected[name]
        assert {row["set_id"] for row in narrow["items"]} == {group["id"]}
