"""Bounded reader for Chitubox project thumbnails in the 400 by 300 layout."""

import struct
from typing import BinaryIO

import numpy as np
from PIL import Image


def read_preview(stream: BinaryIO) -> Image.Image:
    """Read an embedded RGB preview from the start of a project.

    Args:
        stream: Binary project stream positioned at byte zero.

    Raises:
        ValueError: If the preview is absent, malformed or uses another layout.
    """
    header = stream.read(444)
    if len(header) != 444:
        raise ValueError("Incomplete project header")
    magic, _, end, start = struct.unpack_from("<4I", header)
    width, height, offset, size = struct.unpack_from("<4I", header, 412)
    if (magic, start, width, height, offset) != (0xAB231243, 412, 400, 300, 444):
        raise ValueError("Unsupported or missing Chitubox preview")
    count = width * height
    if end != offset + size or not 0 < size <= 4 * count or size % 2:
        raise ValueError("Invalid preview size")
    data = stream.read(size)
    if len(data) != size:
        raise ValueError("Truncated preview")
    words = iter(struct.iter_unpack("<H", data))
    pixels = bytearray()
    for (color,) in words:
        length = 1
        if color & 32:
            (run,) = next(words, (0,))
            if run >> 12 != 3:
                raise ValueError("Invalid run marker")
            length += run & 4095
        if len(pixels) + 3 * length > 3 * count:
            raise ValueError("Preview exceeds frame")
        rgb = bytes(((color >> shift) & 31) * 255 // 31 for shift in (11, 6, 0))
        pixels.extend(rgb * length)
    if len(pixels) != 3 * count:
        raise ValueError("Incomplete frame")
    return Image.frombytes("RGB", (width, height), bytes(pixels))


def read_project(stream: BinaryIO) -> tuple[str, np.ndarray]:
    """Read source triangles from a single-model Chitubox project for preview.

    Requires a seekable binary stream at byte zero. Returns the embedded label and millimetre triangles
    in source coordinates without plate transforms or generated supports.
    Raises ValueError for unsupported layouts. Never follows embedded filenames.
    """
    header = stream.read(444)
    if len(header) != 444:
        raise ValueError("Incomplete project header")
    magic, models, end, offset = struct.unpack_from("<4I", header)
    width, height, start, size = struct.unpack_from("<4I", header, 412)
    if (
        (magic, models, offset, width, height, start) != (0xAB231243, 1, 412, 400, 300, 444)
        or end != 444 + size
        or size % 2
        or not 0 < size <= 480000
    ):
        raise ValueError("Unsupported single-model layout")
    stream.seek(end)
    record = stream.read(280)
    if len(record) != 280:
        raise ValueError("Missing model record")
    pos, length = struct.unpack_from("<II", record, 272)
    stream.seek(0, 2)
    if (
        pos < end + 280
        or not 0 < length <= 36 * 2_000_000
        or length % 36
        or pos + length != stream.tell()
    ):
        raise ValueError("Invalid model extent")
    stream.seek(pos)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError("Truncated triangle data")
    triangles = np.frombuffer(data, dtype="<f4").reshape(-1, 3, 3)
    if not np.isfinite(triangles).all():
        raise ValueError("Nonfinite triangle coordinates")
    try:
        name = record[:256].split(b"\0", 1)[0].decode("utf-8")
    except UnicodeDecodeError:
        name = ""
    return name, triangles


def read_model(stream: BinaryIO) -> np.ndarray:
    """Return the stored model, ignoring the embedded filename."""
    return read_project(stream)[1]


def ordered_scale(first: np.ndarray, second: np.ndarray) -> float | None:
    """Return second-to-first uniform scale, or None for inconclusive evidence.

    Test rigid alignment first. For a scale variant, require the same residual
    tolerance in both coordinate systems to reject nearly collapsed meshes.
    """
    if first.shape != second.shape or first.shape[1:] != (3, 3) or len(first) < 100:
        return None
    if not np.isfinite(first).all() or not np.isfinite(second).all():
        return None
    x, y = (mesh.reshape(-1, 3).astype(float) for mesh in (first, second))
    x -= x.mean(0)
    y -= y.mean(0)
    u, s, v = np.linalg.svd(x.T @ y)
    rotation = u @ v
    if s[-1] <= 1e-10 or np.linalg.det(rotation) < 0:
        return None
    aligned = x @ rotation
    if np.max(np.abs(aligned - y)) <= 0.0001:
        return 1.0
    scale = float(np.linalg.norm(y) / np.linalg.norm(x))
    if (
        np.isfinite(scale)
        and scale > 0
        and np.max(np.abs(aligned * scale - y)) <= 0.0001 * min(1, scale)
    ):
        return scale
    return None


def ordered_match(first: np.ndarray, second: np.ndarray) -> bool:
    """Check same-scale geometry, retaining scaled variants for separate review."""
    return ordered_scale(first, second) == 1.0
