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
