"""Read-only duplicate inventory with resumable, store-relative evidence."""

import hashlib
import json
import os
import stat
import zipfile
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath
from typing import BinaryIO, cast

from .duplicate_geometry import fingerprint, fingerprint_stl_stream
from .scan import hash_file

MESH = {".stl", ".obj", ".3mf"}
PRINTABLE = MESH | {".lys", ".chitubox", ".ctb", ".ply"}
_VERSION = 1
_HEADER = {"stl_curator_duplicate_cache": _VERSION}
_MAX_MEMBER = 4 * 1024**3


def outside(root: Path, path: Path) -> Path:
    """Reject source destinations, including links back to the store."""
    resolved = path.resolve()
    if resolved.is_relative_to(root.resolve()) or (
        resolved.exists() and resolved.stat().st_nlink > 1
    ):
        raise ValueError("Use an independent destination outside the store")
    return resolved


def _walk(root: Path) -> Iterator[tuple[str, Path]]:
    with os.scandir(root) as entries:
        for e in sorted(entries, key=lambda e: e.name):
            if (
                e.is_symlink()
                or getattr(e.stat(follow_symlinks=False), "st_file_attributes", 0)
                & stat.FILE_ATTRIBUTE_REPARSE_POINT
            ):
                continue
            path = Path(e.path)
            if e.is_dir(follow_symlinks=False):
                for name, p in _walk(path):
                    yield e.name + "/" + name, p
            elif e.is_file(follow_symlinks=False):
                yield e.name, path


def _zip_records(path: Path, key: str) -> Iterator[dict]:
    seen = set()
    total = 0
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            name = info.filename.replace("\\", "/")
            member = PurePosixPath(name)
            ext = member.suffix.lower()
            if (
                info.is_dir()
                or ext not in PRINTABLE
                or member.name.startswith("._")
                or "__MACOSX" in member.parts
            ):
                continue
            entry = key + "!" + name
            row = {"path": entry, "size": info.file_size}
            total += info.file_size
            if name in seen or member.is_absolute() or ".." in member.parts or ":" in name:
                yield dict(row, error="ambiguous or unsafe member name")
                continue
            seen.add(name)
            if (
                not info.file_size
                or info.file_size > _MAX_MEMBER
                or total > 8 * _MAX_MEMBER
                or info.flag_bits & 1
            ):
                yield dict(row, error="empty, encrypted or oversized archive member")
                continue
            if ext == ".stl":
                try:
                    with archive.open(info) as stream:
                        result = fingerprint_stl_stream(cast(BinaryIO, stream), info.file_size)
                    row.update(sha256=result.pop("sha256"), geometry=result)
                except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures by file
                    row["error"] = f"geometry: {type(exc).__name__}: {exc}"
            elif ext in MESH:
                row["error"] = "geometry unavailable for this archive format"
            if "sha256" not in row:
                try:
                    with archive.open(info) as stream:
                        digest = hashlib.sha256()
                        while block := stream.read(1024 * 1024):
                            digest.update(block)
                        row["sha256"] = digest.hexdigest()
                except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures by file
                    row["error"] = f"member: {type(exc).__name__}"
            yield row


def _one(item: tuple[str, Path, os.stat_result]) -> dict:
    key, path, st = item
    row = {"path": key, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "version": _VERSION}
    ext = path.suffix.lower()
    if not st.st_size:
        return dict(row, error="zero bytes")
    if ext in MESH and not path.name.startswith("._") and "__MACOSX" not in key.split("/"):
        try:
            result = fingerprint(path)
            if "sha256" in result:
                row["sha256"] = result.pop("sha256")
            row["geometry"] = result
        except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures by file
            row["error"] = f"geometry: {type(exc).__name__}: {exc}"
    try:
        if "sha256" not in row:
            row["sha256"] = hash_file(path)
        if ext == ".zip":
            row["members"] = list(_zip_records(path, key))
        elif ext in (".rar", ".7z"):
            row["error"] = "container hashed only; external member inspection required"
        final = path.stat()
        if (st.st_size, st.st_mtime_ns) != (final.st_size, final.st_mtime_ns):
            return {"path": key, "error": "changed during scan"}
    except Exception as exc:  # noqa: BLE001 - isolate third-party parser failures by file
        return {"path": key, "error": f"read: {type(exc).__name__}"}
    return row


def _cached(path: Path) -> dict[str, dict]:
    records = {}
    if path.exists() and path.stat().st_size:
        with path.open(encoding="utf8") as f:
            if json.loads(f.readline()) != _HEADER:
                raise ValueError("Not a duplicate scan cache")
            for line in f:
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    if not line.endswith("\n"):
                        # Discard only the interrupted tail of a recognized cache.
                        with path.open("r+b") as writer:
                            writer.truncate(path.stat().st_size - len(line.encode("utf8")))
                        break
                    raise
                if (
                    not isinstance(r, dict)
                    or not isinstance(r.get("path"), str)
                    or "version" not in r
                ):
                    raise ValueError("Not a duplicate scan cache")
                records[r["path"]] = r
    return records


def scan(
    root: Path,
    cache: Path,
    workers: int = 1,
    *,
    only: set[str] | None = None,
    refresh: bool = False,
) -> list[dict]:
    """Scan regular files under one store and return only current records.

    Keep a dedicated JSONL cache per logical store. Size and nanosecond mtime
    are cache hints. Use refresh if timestamps could have been preserved.
    The optional suffix set partitions large scans for independent workers.
    """
    root = root.resolve(strict=True)
    cache = outside(root, cache)
    if cache.suffix != ".jsonl" or not 1 <= workers <= 8:
        raise ValueError("Expected a dedicated .jsonl cache and 1-8 workers")
    cached = _cached(cache)
    records = []
    pending = []
    for key, path in _walk(root):
        if only is not None and path.suffix.lower() not in only:
            continue
        st = path.stat()
        old = cached.get(key, {})
        if (
            not refresh
            and old.get("version") == _VERSION
            and old.get("size") == st.st_size
            and old.get("mtime_ns") == st.st_mtime_ns
            and old.get("sha256")
            and "error" not in old
        ):
            records.append(old)
        else:
            pending.append((key, path, st))
    cache.parent.mkdir(exist_ok=True, parents=True)
    if pending:
        with cache.open("a", encoding="utf8") as f, ThreadPoolExecutor(max_workers=workers) as pool:
            if f.tell() == 0:
                f.write(json.dumps(_HEADER))
            f.write("\n")
            for r in pool.map(_one, pending):
                records.append(r)
                if "version" in r:
                    f.write(json.dumps(r, allow_nan=False) + "\n")
                f.flush()
    return sorted(records, key=lambda r: r["path"])


def index_records(
    records: Iterable[dict],
) -> tuple[dict[str, str], dict[str, dict], dict[str, str]]:
    """Separate exact, geometric and diagnostic evidence, including ZIP members."""
    hashes = {}
    signatures = {}
    errors = {}
    seen = set()
    for record in records:
        for row in (record, *record.get("members", ())):
            key = row["path"]
            if key in seen:
                errors[key] = "ambiguous duplicate path"
                hashes.pop(key, None)
                signatures.pop(key, None)
                continue
            seen.add(key)
            if "error" in row:
                errors[key] = row["error"]
            if "sha256" in row:
                hashes[key] = row["sha256"]
            if "geometry" in row:
                signatures[key] = row["geometry"]
    return hashes, signatures, errors
