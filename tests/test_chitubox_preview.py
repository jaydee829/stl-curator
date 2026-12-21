"""Test embedded project previews without accessing model payloads."""

import struct
from io import BytesIO

import pytest

from stl_curator.chitubox_preview import read_preview


def _project(data: bytes) -> BytesIO:
    head = bytearray(444)
    struct.pack_into("<4I", head, 0, 0xAB231243, 1, 444 + len(data), 412)
    struct.pack_into("<4I", head, 412, 400, 300, 444, len(data))
    return BytesIO(head + data + b"model payload")


def test_run_length_and_literal_pixels() -> None:
    data = (
        struct.pack("<HHH", 0, 0xFFFF, 0x3000 + 4093) + struct.pack("<HH", 0x20, 0x3000 + 4093) * 28
    )
    remaining = 120000 - 1 - 4094 * 29
    data += struct.pack("<HH", 0xFFFF, 0x3000 + remaining - 1)
    stream = _project(data)
    im = read_preview(stream)
    assert stream.tell() == 444 + len(data)
    assert im.size == (400, 300)
    assert im.getpixel((0, 0)) == (0, 0, 0)
    assert im.getpixel((1, 0)) == (255, 255, 255)
    assert im.getpixel((399, 299)) == (255, 255, 255)


@pytest.mark.parametrize(
    "data", [b"x", b"\x00\x00", b"\x20\x00", b"\x20\x00\xff\xff", b"\x20\x00\xff\x3f" * 30]
)
def test_corrupt_runs_never_read_model(data: bytes) -> None:
    with pytest.raises(ValueError):
        read_preview(_project(data))


def test_single_mesh_requires_complete_finite_triangles() -> None:
    import numpy as np

    from stl_curator.chitubox_preview import ordered_match, read_model

    rng = np.random.default_rng(27)
    tris = rng.normal(size=(100, 3, 3)).astype("<f4")
    head = bytearray(726)
    struct.pack_into("<4I", head, 0, 0xAB231243, 1, 446, 412)
    struct.pack_into("<4I", head, 412, 400, 300, 444, 2)
    struct.pack_into("<2I", head, 446 + 272, len(head), tris.nbytes)
    payload = head + tris.tobytes()
    model = read_model(BytesIO(payload))
    rotated = tris @ np.array([[0, 1, 0], [-1, 0, 0], [0, 0, 1]]) + 5
    assert ordered_match(model, rotated)
    assert not ordered_match(model, rotated * 2)
    assert not ordered_match(model, rotated * [-1, 1, 1])
    rotated[-1, 1, 2] += 0.1
    assert not ordered_match(model, rotated)
    for malformed in [payload[:-1], payload + b"more", head + np.full_like(tris, np.nan).tobytes()]:
        with pytest.raises(ValueError):
            read_model(BytesIO(malformed))
