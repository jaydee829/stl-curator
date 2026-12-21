"""Regression cases for read-only content discovery."""

import hashlib
import zipfile
from pathlib import Path

import pytest

from stl_curator.duplicate_scan import index_records, scan


def test_zip_loose_and_changed_files(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    cache = tmp_path / "state.jsonl"
    (root / "a.lys").write_bytes(b"first")
    (root / "b.lys").write_bytes(b"first")
    (root / "empty.lys").touch()
    with zipfile.ZipFile(root / "box.zip", "w") as z:
        z.writestr("part.lys", b"first")
        z.writestr("../escape.lys", b"other")
    records = scan(root, cache)
    hashes, _, errors = index_records(records)
    assert hashes["a.lys"] == hashes["b.lys"] == hashes["box.zip!part.lys"]
    assert hashes["a.lys"] == hashlib.sha256(b"first").hexdigest()
    assert "empty.lys" in errors and "empty.lys" not in hashes
    assert not (tmp_path / "escape.lys").exists()
    assert any("escape" in k for k in errors)
    (root / "a.lys").write_bytes(b"another")
    (root / "b.lys").unlink()
    hashes, _, _ = index_records(scan(root, cache))
    assert "b.lys" not in hashes and hashes["a.lys"] != hashes["box.zip!part.lys"]


def test_keep_outputs_out_of_source(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        scan(tmp_path, tmp_path / "bad.jsonl")
    assert not list(tmp_path.iterdir())


def test_damaged_mesh_still_has_hash(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    (root / "bad.stl").write_bytes(b"bad")
    hashes, _, errors = index_records(scan(root, tmp_path / "state.jsonl"))
    assert "bad.stl" in errors and "bad.stl" in hashes


def test_resuming_interrupted_cache(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    (root / "one.lys").write_bytes(b"hello")
    cache = tmp_path / "scan.jsonl"
    first = scan(root, cache)
    with cache.open("ab") as f:
        f.write(b'{"path":"incomp')
    (root / "second.lys").write_bytes(b"two")
    assert len(scan(root, cache)) == 2
    assert scan(root, cache)[0] == first[0]


def test_resume_when_first_file_was_interrupted(tmp_path: Path) -> None:
    root = tmp_path / "store"
    root.mkdir()
    (root / "one.lys").write_bytes(b"hello")
    cache = tmp_path / "scan.jsonl"
    first = scan(root, cache)
    raw = cache.read_bytes()
    cache.write_bytes(raw[: raw.index(b'"path"') + 6])
    assert scan(root, cache) == first
    assert scan(root, cache, refresh=True) == first
    unrelated = tmp_path / "other.jsonl"
    unrelated.write_bytes(b'{"path":')
    with pytest.raises(ValueError):
        scan(root, unrelated)
    assert unrelated.read_bytes() == b'{"path":'
