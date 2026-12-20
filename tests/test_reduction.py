"""Conservative automation of repeated export layouts."""

from pathlib import Path

import pytest

from stl_curator.catalog_inventory import build_catalog_inventory


@pytest.mark.parametrize("label", ["Lyche", "Lychee", "Lychee File"])
def test_lychee_folder_requires_exact_sibling_export(tmp_path: Path, label: str) -> None:
    folder = tmp_path / "034 - Weaver"
    projects = folder / label
    projects.mkdir(parents=True)
    (folder / "Weaver_supported.stl").touch()
    (projects / "Weaver_supported.lys").touch()
    (projects / "Weaver.lys").touch()
    (projects / "Other_supported.lys").touch()
    result = build_catalog_inventory(tmp_path, [folder])
    (item,) = result["items"]
    part = item["choices"][0]["parts"][0]
    assert {f["format"] for f in part["files"]} == {"lys", "stl"}
    assert {Path(row["path"]).name for row in result["review"]} == {
        "Weaver.lys",
        "Other_supported.lys",
    }


@pytest.mark.parametrize("suffix", ["{n}_base", "Base_{n}"])
def test_matching_numbered_series_form_one_item(tmp_path: Path, suffix: str) -> None:
    folder = tmp_path / "Forest Guards"
    folder.mkdir()
    for n in ("01", "02"):
        for ident in (n, suffix.format(n=n)):
            stem = "ForestGuard_" + ident
            for filename in (
                f"{stem}.stl",
                f"STL_{stem}_supported.stl",
                f"LYS_{stem}_supported.lys",
            ):
                (folder / filename).touch()
    (folder / "running.jpg").touch()
    result = build_catalog_inventory(tmp_path, [folder])
    (item,) = result["items"]
    assert item["title"] == "Forest Guards"
    assert [choice["pose"] for choice in item["choices"]] == ["01", "02"]
    for choice in item["choices"]:
        assert choice["part_count"] == 2
        assert [p["title"] for p in choice["parts"]] == ["base", "body"]
        assert all(len(p["files"]) == 3 for p in choice["parts"])
    assert [r["path"] for r in result["review"]] == ["Forest Guards/running.jpg"]


@pytest.mark.parametrize(
    "extra", ["Mage_03.stl", "Mage_01_staff.stl", "Mage_Base_01.stl", "Mage_02_body.stl"]
)
def test_incomplete_or_mixed_layout_stays_for_review(tmp_path: Path, extra: str) -> None:
    folder = tmp_path / "Mages"
    folder.mkdir()
    for filename in ("Mage_01.stl", "Mage_02.stl", "Mage_01_base.stl", "Mage_02_base.stl", extra):
        (folder / filename).touch()
    result = build_catalog_inventory(tmp_path, [folder])
    assert not result["items"]
    assert len(result["review"]) == 5


def test_same_named_local_mesh_takes_priority_over_parent(tmp_path: Path) -> None:
    folder = tmp_path / "Studio" / "Painter"
    local = folder / "Lychee"
    local.mkdir(parents=True)
    (local / "Painter.stl").touch()
    (folder / "Painter.stl").touch()
    (local / "Painter.lys").touch()
    result = build_catalog_inventory(tmp_path, [folder])
    (owner,) = [
        i
        for i in result["items"]
        if any(f["format"] == "lys" for c in i["choices"] for p in c["parts"] for f in p["files"])
    ]
    assert owner["path"] == "Studio/Painter/Lychee"


def test_conflicting_number_spelling_does_not_establish_series(tmp_path: Path) -> None:
    folder = tmp_path / "Knights"
    folder.mkdir()
    for n in ("1", "01"):
        (folder / f"Knight_{n}.stl").touch()
        (folder / f"Knight_{n}_base.stl").touch()
    assert not build_catalog_inventory(tmp_path, [folder])["items"]
