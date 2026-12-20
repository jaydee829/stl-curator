"""Check review-only geometry matching against independent mesh exports."""

import json
from pathlib import Path

import numpy as np
import pytest
import trimesh

from stl_curator.duplicate_geometry import fingerprint, geometry_groups


def test_rotated_rescaled_subdivided_export(tmp_path: Path) -> None:
    mesh = trimesh.creation.box([1, 2, 3])
    mesh.export(tmp_path / "original.stl")
    other = mesh.subdivide()
    other.apply_transform(trimesh.transformations.rotation_matrix(0.72, [0.2, 0.3, 1.0]))
    other.apply_scale(25.4)
    other.apply_translation([90, 61, -40])
    other.faces = other.faces[::-1, ::-1]
    other.export(tmp_path / "changed.stl")
    trimesh.creation.box([1, 2, 4]).export(tmp_path / "different.stl")
    data = {p.name: fingerprint(p) for p in tmp_path.glob("*.stl")}
    groups = geometry_groups(json.loads(json.dumps(data, allow_nan=False)))
    assert [r["paths"] for r in groups] == [["changed.stl", "original.stl"]]
    assert groups[0]["scale_ratio"] == pytest.approx(25.4)
    assert groups[0]["review_only"]
    assert groups[0]["min_faces"] == 12


@pytest.mark.parametrize("value", [np.nan, 0.0])
def test_invalid_surface(tmp_path: Path, value: float) -> None:
    path = tmp_path / "bad.stl"
    path.write_bytes(
        bytes(80) + b"\x01\x00\x00\x00" + np.full(12, value, "<f4").tobytes() + bytes(2)
    )
    with pytest.raises(ValueError):
        fingerprint(path)


def test_matching_mesh_across_formats(tmp_path: Path) -> None:
    import hashlib

    mesh = trimesh.creation.box(extents=[2, 1, 4])
    path = tmp_path / "binary.stl"
    path.write_bytes(mesh.export(file_type="stl"))
    binary = fingerprint(path)
    assert binary["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
    for kind in ("obj", "stl_ascii"):
        target = tmp_path / ("ascii.stl" if kind == "stl_ascii" else "box.obj")
        target.write_text(mesh.export(file_type=kind), encoding="ascii")
        assert fingerprint(target)["descriptor"] == pytest.approx(binary["descriptor"])
    from stl_curator.duplicate_geometry import fingerprint_chunks

    assert fingerprint_chunks([mesh.triangles[:3], mesh.triangles[3:]])[
        "descriptor"
    ] == pytest.approx(binary["descriptor"])


def test_repaired_candidate(tmp_path: Path) -> None:
    mesh = trimesh.creation.box([3, 4, 5])
    mesh.export(tmp_path / "before.stl")
    mesh.vertices[0, 0] += 0.0001
    mesh.export(tmp_path / "after.stl")
    groups = geometry_groups({p.name: fingerprint(p) for p in tmp_path.glob("*.stl")})
    assert groups[0]["paths"] == ["after.stl", "before.stl"]


def test_pipe_stl(tmp_path: Path) -> None:
    import io

    from stl_curator.duplicate_geometry import fingerprint_stl_stream

    class Pipe(io.BytesIO):
        def seek(self, offset: int, whence: int = 0) -> int:
            raise AssertionError("stream does not seek")

    path = tmp_path / "mesh.stl"
    trimesh.creation.box([3, 4, 5]).export(path)
    data = path.read_bytes()
    assert fingerprint_stl_stream(Pipe(data), len(data)) == fingerprint(path)
    with pytest.raises(ValueError):
        fingerprint_stl_stream(Pipe(data[:-2]), len(data))
