"""Read-only duplicate evidence across catalog notes and acquisition sources."""

import re
from collections import defaultdict
from itertools import combinations
from pathlib import PurePosixPath

from stl_curator.creators import canonical_creator

from .mmf_triage import _key

_BASE = re.compile(r"\b(?:coin)?bases?\d*\b")
_MESH = {".stl", ".obj", ".3mf"}


def _base(path: str) -> bool:
    name = PurePosixPath(path.rsplit("!", 1)[-1])
    stem = _key(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name.stem))
    # Whole sculpt variants often end in "with base" or "no base".
    stem = re.sub(r"\b(?:no|without|with|plus|and) base\b", "", stem)
    return bool(_BASE.search(stem)) or any(part.casefold() == "bases" for part in name.parts[:-1])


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
        geometry: Candidate groups with paths and optional min_faces for renamed meshes.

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
    geometry_sets = defaultdict(list)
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
        signature = _shape_key(files, shapes, digests)
        if signature:
            geometry_sets[signature].append(key)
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
            left, right = sources[a], sources[b]
            if bool(left["files"]) == bool(right["files"]):
                continue
            if left["mmf_ids"] and right["mmf_ids"]:
                continue
            creator = _key(canonical_creator(left["creator"] or ""))
            if (
                creator
                and creator != "unknown"
                and creator == _key(canonical_creator(right["creator"] or ""))
            ):
                emit([a, b], "title_creator", "Matching normalized title and creator.")

    for signature, keys in geometry_sets.items():
        # Frequent shared components and simple primitives swamp pairwise suggestions.
        if len(keys) > 8:
            continue
        for a, b in combinations(keys, 2):
            if a in content and content[a] == content.get(b):
                continue
            left, right = sources[a], sources[b]
            creators = [_key(canonical_creator(n["creator"] or "")) for n in (left, right)]
            if all(creators) and creators[0] != creators[1]:
                continue
            names = [_key(n["title"] or "") for n in (left, right)]
            if names[0] and names[0] == names[1]:
                reason = "Matching titles and non-base mesh signatures."
            else:
                if any(
                    re.search(r"\b(?:pose|variant|version)\s*[a-z0-9]+\b", name) for name in names
                ):
                    continue
                if len(signature) == 1:
                    _, indices = next(iter(signature))
                    if not any(geometry[i].get("min_faces", 0) >= 10000 for i in indices):
                        continue
                    reason = "Different titles with one high-detail matching mesh signature."
                else:
                    reason = (
                        f"Different titles with {len(signature)} matching non-base mesh signatures."
                    )
            emit([a, b], "geometry", reason)
    return results
