"""Regression cases for repeated paired components and release-prefixed art."""

from pathlib import Path

import pytest

from stl_curator.catalog_inventory import build_catalog_inventory


def test_numbered_pairs_keep_exports_and_unmapped_art_separate(tmp_path: Path) -> None:
    folder = tmp_path / "Studio" / "Forest Scouts"
    folder.mkdir(parents=True)
    for number in ("01", "02"):
        for part in ("Body", "base"):
            stem = f"ForestScout_{number}_{part}"
            for name in (f"{stem}.stl", f"STL_{stem}_supported.stl", f"LYS_{stem}_Supported.lys"):
                (folder / name).touch()
    (folder / "ForestScout_03_body.stl").touch()
    (folder / "Scout.Running.jpg").touch()
    result = build_catalog_inventory(tmp_path, [folder])
    assert [i["title"] for i in result["items"]] == ["ForestScout 01", "ForestScout 02"]
    assert result["sets"][0]["item_ids"] == [i["id"] for i in result["items"]]
    for item in result["items"]:
        assert not item["sidecars"]
        (choice,) = item["choices"]
        assert choice["part_count"] == 2
        assert [p["title"] for p in choice["parts"]] == ["base", "body"]
        for part in choice["parts"]:
            assert [(f["format"], f["support"]) for f in part["files"]] == [
                ("stl", "unknown"),
                ("lys", "supported"),
                ("stl", "supported"),
            ]
    assert {Path(row["path"]).name for row in result["review"]} == {
        "Scout.Running.jpg",
        "ForestScout_03_body.stl",
    }


def test_one_numbered_pair_does_not_establish_series(tmp_path: Path) -> None:
    folder = tmp_path / "Studio" / "Parts"
    folder.mkdir(parents=True)
    for name in ("Guardian_01_base.stl", "Guardian_01_body.stl", "Guardian_02_body.lys"):
        (folder / name).touch()
    assert not build_catalog_inventory(tmp_path, [folder])["items"]


def test_release_number_requires_folder_and_item_agreement(tmp_path: Path) -> None:
    folder = tmp_path / "812 - Moon Priest (Large)"
    folder.mkdir()
    for name in (
        "Moon Priest (Large).stl",
        "812 - Moon Priest (Large).png",
        "813 - Moon Priest (Large).png",
        "812 - Moon Priest.png",
    ):
        (folder / name).touch()
    result = build_catalog_inventory(tmp_path, [folder])
    (image,) = result["items"][0]["sidecars"]
    assert image["preview_role"] == "item"
    assert Path(image["path"]).stem == folder.name
    assert len(result["review"]) == 2


@pytest.mark.parametrize(
    "extra",
    [
        "Scout_01_head.stl",
        "supported_Scout_01_head.stl",
        "Scout_01_head_supported.stl",
        "STL_supported_Scout_01_head.stl",
    ],
)
def test_unresolved_extra_component_suppresses_only_its_numbered_count(
    tmp_path: Path, extra: str
) -> None:
    folder = tmp_path / "Vendor" / "Release"
    folder.mkdir(parents=True)
    for number in ("01", "02"):
        for part in ("body", "base"):
            (folder / f"Scout_{number}_{part}.stl").touch()
    (folder / extra).touch()
    result = build_catalog_inventory(tmp_path, [folder])
    assert [item["choices"][0]["part_count"] for item in result["items"]] == [None, 2]
    assert [row["path"] for row in result["review"]] == [f"Vendor/Release/{extra}"]
