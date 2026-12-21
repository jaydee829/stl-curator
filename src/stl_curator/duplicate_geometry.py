"""Translation, scale and rotation invariant surface descriptors for human review."""

import hashlib
import io
import math
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import BinaryIO

import numpy as np
import trimesh

_STL = np.dtype([("normal", "<3f4"), ("xyz", "<f4", (3, 3)), ("attr", "<u2")])
_CHUNK = 8192


def fingerprint_stl_stream(stream: BinaryIO, size: int) -> dict:
    """Fingerprint and hash one binary STL from a non-seekable stream."""
    header = stream.read(84)
    count = int.from_bytes(header[80:84], "little")
    if len(header) != 84 or size != 84 + count * 50:
        raise ValueError("invalid binary STL length")
    result: dict = {}
    result.update(fingerprint_chunks(_binary_chunks(stream, header, count, result)))
    return result


def _binary_chunks(
    stream: BinaryIO, header: bytes, count: int, result: dict
) -> Iterator[np.ndarray]:
    digest = hashlib.sha256(header)
    while count:
        n = min(count, _CHUNK)
        block = stream.read(n * 50)
        if len(block) != n * 50:
            raise ValueError("truncated STL")
        digest.update(block)
        yield np.frombuffer(block, dtype=_STL)["xyz"]
        count -= n
    if stream.read(1):
        raise ValueError("STL changed during scan")
    result["sha256"] = digest.hexdigest()


def _chunks(path: Path, result: dict) -> Iterator[np.ndarray]:
    ext = path.suffix.lower()
    with path.open("rb") as stream:
        size = path.stat().st_size
        if ext == ".stl":
            header = stream.read(84)
            count = int.from_bytes(header[80:84], "little")
            if size == 84 + count * 50:
                yield from _binary_chunks(stream, header, count, result)
                return
            if not header.lstrip().lower().startswith(b"solid"):
                raise ValueError("invalid STL header or length")
            stream.seek(0)
        if ext not in (".stl", ".obj") or size > 224 * 1024**2:
            raise ValueError("unsupported mesh or oversized text mesh")
        mesh = trimesh.load(
            io.BytesIO(stream.read()),
            file_type=ext[1:],
            process=False,
            force="mesh",
            skip_materials=True,
        )
        if not isinstance(mesh, trimesh.Trimesh):
            raise ValueError("no triangle mesh")  # noqa: TRY004 - malformed input file
        for start in range(0, len(mesh.faces), _CHUNK):
            yield mesh.vertices[mesh.faces[start : start + _CHUNK]]


def fingerprint(path: Path) -> dict:
    """Integrate second moments over a mesh, ignoring zero-area faces.

    The spectrum of the normal tensor captures surface orientation distribution.
    Position covariance divided by area retains aspect ratios without encoding
    units. Both integrals are unchanged by subdividing a flat triangle.

    Raises:
        ValueError: If the surface is invalid or the format unsupported.
    """
    result: dict = {}
    result.update(fingerprint_chunks(_chunks(path, result)))
    return result


def fingerprint_chunks(chunks: Iterable[np.ndarray]) -> dict:
    """Integrate an iterable of triangle arrays shaped (N, 3, 3)."""
    total = 0.0
    first = np.zeros(3)
    second = np.zeros((3, 3))
    normal = np.zeros((3, 3))
    origin = None
    faces = 0
    for block in chunks:
        if block.ndim != 3 or block.shape[1:] != (3, 3):
            raise ValueError("expected triangle array")
        if not len(block):
            continue
        if not np.isfinite(block).all():
            raise ValueError("nonfinite mesh")
        if origin is None:
            origin = block[0, 0].astype(float)
        tri = block.astype(float)
        tri -= origin
        a, b, c = tri.transpose(1, 0, 2)
        cross = np.cross(b - a, c - a)
        twice = np.sqrt(np.einsum("ij,ij->i", cross, cross))
        w = twice * 0.5
        total += float(w.sum())
        faces += int(np.count_nonzero(w))
        v = a + b + c
        first += np.einsum("i,ij->j", w, v) / 3
        # Integrals of barycentric coordinate products average 1/6 on the
        # diagonal, 1/12 elsewhere. This includes within-face variance.
        second += v.T @ (v * w[:, None])
        second += tri.reshape(-1, 3).T @ (tri * w[:, None, None]).reshape(-1, 3)
        inv = np.divide(0.5, twice, out=np.zeros_like(w), where=twice > 0)
        normal += cross.T @ (cross * inv[:, None])
    if total <= 0 or not math.isfinite(total):
        raise ValueError("no valid surface area")
    centroid = first / total
    covariance = (second / (12 * total) - np.outer(centroid, centroid)) / total
    descriptor = np.concatenate(
        (np.linalg.eigvalsh(covariance), np.linalg.eigvalsh(normal / total))
    )
    if not np.isfinite(descriptor).all():
        raise ValueError("invalid surface moments")
    return {"area": total, "faces": faces, "descriptor": descriptor.tolist()}


def geometry_groups(signatures: dict[str, dict]) -> list[dict]:
    """Cluster candidates against a fixed representative to avoid chaining.

    Similar spectra can represent different geometry, including mirror images.
    These groups never authorize consolidation.
    """
    paths = sorted(signatures)
    if not paths:
        return []
    descriptors = np.array([signatures[p]["descriptor"] for p in paths])
    used = np.zeros(len(paths), dtype=bool)
    groups = []
    order = np.argsort(descriptors[:, 2])
    axis = descriptors[order, 2]
    for n, i in enumerate(order):
        if used[i]:
            continue
        stop = np.searchsorted(axis, axis[n] * 1.002 + 1e-5, side="right")
        near = order[n:stop]
        if len(near) < 2:
            continue
        matches = near[
            (~used[near])
            & np.isclose(descriptors[near], descriptors[i], rtol=0.002, atol=1e-5).all(axis=1)
        ]
        if len(matches) < 2:
            continue
        used[matches] = True
        names = sorted(paths[j] for j in matches)
        areas = [signatures[p]["area"] for p in names]
        groups.append(
            {
                "paths": names,
                "min_faces": min(signatures[p]["faces"] for p in names),
                "review_only": True,
                "scale_ratio": math.sqrt(max(areas) / min(areas)),
                "evidence": "Similar normalized surface covariance and normal spectra",
                "representative": paths[i],
            }
        )
    return groups
