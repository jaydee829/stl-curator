"""Exercise rigid containment independently of whole-mesh similarity."""

from pathlib import Path

import numpy as np
import trimesh

from stl_curator.support_geometry import compare_surfaces, support_reviews


def _example() -> tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(21)
    original = rng.normal(size=(400, 3, 3)) * 12
    moved = original @ np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]]) + [10, 20, 30]
    supported = np.concatenate([moved[::-1, ::-1], rng.normal(size=(80, 3, 3))])
    return original, supported


def test_support_subset_in_either_order() -> None:
    original, supported = _example()
    r = compare_surfaces(supported.astype("f"), original.astype("f"))
    assert r["status"] == "contained" and r["matched"] == 400 and r["reference"] == 1
    supported[0] = supported[1]
    r = compare_surfaces(original, supported)
    assert r["status"] == "partial" and r["matched"] == 399


def test_distinct_target_faces_and_rigid_only() -> None:
    original, supported = _example()
    for other in [
        supported * 2,
        supported * [-1, 1, 1],
        supported + np.random.default_rng(42).normal(size=supported.shape),
    ]:
        assert compare_surfaces(original, other)["status"] == "inconclusive"
    original[0] = original[1]
    assert compare_surfaces(original, supported)["matched"] < 400


def test_report_repeated_titles_keeps_sources(tmp_path: Path) -> None:
    notes = {}
    for i, (name, tri) in enumerate(
        zip(["One/Spider.stl", "Two/Spider_Sup.stl"], _example(), strict=True)
    ):
        p = tmp_path / name
        p.parent.mkdir()
        trimesh.Trimesh(
            tri.reshape(-1, 3), np.arange(tri.size // 3).reshape(-1, 3), process=False
        ).export(p)
        notes[str(i)] = {"title": "Spider", "files": [name, "../Spider.stl", "foo.zip!Spider.stl"]}
    (row,) = support_reviews(tmp_path, notes)
    assert row["status"] == "contained"
    assert row["paths"] == ["One/Spider.stl", "Two/Spider_Sup.stl"]
    assert row["notes"] == ["0", "1"]


def test_compare_based_and_baseless_versions_only_in_same_folder(tmp_path: Path) -> None:

    names = [
        "Elf.stl",
        "Elf_no_base.stl",
        "Elf nobase.stl",
        "Elf_base.stl",
        "Other/Elf_no_base.stl",
    ]
    (tmp_path / "Other").mkdir()
    for name in names:
        (tmp_path / name).write_bytes(b"invalid")
    rows = support_reviews(
        tmp_path, {name: {"title": Path(name).stem, "files": [name]} for name in names}
    )
    assert any(set(row["paths"]) == {"Elf.stl", "Elf_no_base.stl"} for row in rows)
    assert any(set(row["paths"]) == {"Elf.stl", "Elf nobase.stl"} for row in rows)
    assert all("Elf_base.stl" not in row["paths"] for row in rows)
    assert all(
        not ("Elf.stl" in row["paths"] and "Other/Elf_no_base.stl" in row["paths"]) for row in rows
    )


def test_same_note_only_adds_actual_base_variants(tmp_path: Path) -> None:
    names = ["Elf.stl", "Elf_supported.stl", "Elf_no_base.stl", "Other/Elf_no_base.stl"]
    (tmp_path / "Other").mkdir()
    for name in names:
        (tmp_path / name).write_bytes(b"invalid")
    reviews = support_reviews(tmp_path, {"owner": {"title": "Elf", "files": names}})
    assert {tuple(sorted(r["paths"])) for r in reviews} == {
        ("Elf.stl", "Elf_no_base.stl"),
        ("Elf_no_base.stl", "Elf_supported.stl"),
    }


def test_explicit_based_variants_are_models_even_across_titles(tmp_path: Path) -> None:
    names = [
        "Elf_with_base.stl",
        "Elf based.stl",
        "Elf_no_base.stl",
        "ElfBase.stl",
        "ElfWithoutBase.stl",
    ]
    for name in names:
        (tmp_path / name).write_bytes(b"invalid")
    rows = support_reviews(tmp_path, {n: {"title": Path(n).stem, "files": [n]} for n in names})
    assert {frozenset(r["paths"]) for r in rows} == {
        frozenset([a, b]) for a in names[:2] for b in (names[2], names[4])
    }
