"""Read-only duplicate evidence across catalog notes and acquisition sources."""

import re
from collections import defaultdict
from itertools import combinations
from pathlib import PurePosixPath

from .mmf_triage import _key

_BASE = re.compile(r"\b(?:coin)?bases?\d*\b")
_MESH = {".stl", ".obj", ".3mf"}


def _base(path: str) -> bool:
    name = PurePosixPath(path.rsplit("!", 1)[-1])
    return bool(_BASE.search(_key(name.stem))) or any(
        part.casefold() == "bases" for part in name.parts[:-1]
    )


def _source(note: dict) -> dict:
    return {
        "title": note.get("title"),
        "creator": note.get("creator"),
        "files": sorted(set(note.get("files") or [])),
        "mmf_ids": sorted(set(note.get("mmf_ids") or [])),
        "release_ids": sorted(set(note.get("release_ids") or [])),
    }


def _shape_key(
    files: list[str], matches: dict[str, set[int]], digests: dict[str, str]
) -> frozenset | None:
    shapes = set()
    for path in files:
        if PurePosixPath(path).suffix.casefold() not in _MESH or _base(path):
            continue
        if path in matches:
            shapes.add(("group", frozenset(matches[path])))
        elif digests.get(path):
            shapes.add(("digest", digests[path]))
        else:
            return None
    return frozenset(shapes) if any(kind == "group" for kind, _ in shapes) else None


def catalog_groups(
    notes: dict[str, dict], digests: dict[str, str], geometry: list[dict]
) -> list[dict]:
    """Find review candidates without collapsing notes or inheriting ownership.

    Args:
        notes: Note keys mapped to title, creator, kind, files, standalone mmf_ids
            and release_ids. Include files even when hashing failed.
        digests: Positive-size model path to full content hash. Archive members
            must have their own opaque keys and hashes, separate from containers.
        geometry: Candidate groups with a paths list using those same keys.

    Returns:
        Evidence groups ordered by priority. Multiple sources retain separate
        file lists and attribution. Matching title and creator alone is a lead
        only across a file-backed note and a metadata-only note.
    """
    shapes: dict[str, set[int]] = defaultdict(set)
    for index, group in enumerate(geometry):
        for path in group["paths"]:
            shapes[path].add(index)
    exact = defaultdict(list)
    content = {}
    listings = defaultdict(list)
    titles = defaultdict(list)
    sources = {}
    for key, note in sorted(notes.items()):
        if note.get("kind") in {"release", "set", "bundle"}:
            continue
        src = sources[key] = _source(note)
        files = src["files"]
        if files and all(_base(path) for path in files):
            continue
        if files and all(digests.get(path) for path in files):
            content[key] = frozenset(digests[path] for path in files)
            exact[content[key]].append(key)
        # Only equal standalone ID sets identify the same listing scope.
        if src["mmf_ids"]:
            listings[tuple(src["mmf_ids"])].append(key)
        title = _key(src["title"] or "")
        if title:
            titles[title].append(key)

    results = []
    seen = set()

    def emit(keys: list[str], kind: str, reason: str) -> None:
        if len(keys) < 2 or tuple(keys) in seen:
            return
        seen.add(tuple(keys))
        results.append(
            {
                "notes": keys,
                "type": kind,
                "evidence": [reason],
                "review_only": True,
                "sources": {k: sources[k] for k in keys},
            }
        )

    for hashes, keys in exact.items():
        emit(keys, "identical_files", f"Same complete set of {len(hashes)} distinct file hashes.")
    for ids, keys in listings.items():
        emit(keys, "listing", f"Same standalone listing IDs {list(ids)}.")
    for keys in titles.values():
        for a, b in combinations(keys, 2):
            if a in content and content[a] == content.get(b):
                continue
            left, right = sources[a], sources[b]
            creators = [_key(n["creator"] or "") for n in (left, right)]
            if all(creators) and creators[0] != creators[1]:
                continue
            if left["mmf_ids"] and right["mmf_ids"]:
                continue
            first, second = left["files"], right["files"]
            if first and second:
                signature = _shape_key(first, shapes, digests)
                if signature and signature == _shape_key(second, shapes, digests):
                    emit([a, b], "geometry", "Matching titles and non-base mesh signatures.")
            elif (first or second) and all(creators) and creators[0] != "unknown":
                emit([a, b], "title_creator", "Matching normalized title and creator.")
    return results
