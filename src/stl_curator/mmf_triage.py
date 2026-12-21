"""Group offline MMF candidates for review while keeping ownership separate."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath

from stl_curator.creators import canonical_creator

_SUPPORT = re.compile(
    r"[\s|/(–—-]+(?:professionally\s+)?(?:pre[\s-]*)?supported[!.)\s]*$", re.IGNORECASE
)


def _key(label: str) -> str:
    label = _SUPPORT.sub("", label.replace("_", " ").strip())
    return " ".join(re.findall(r"[^\W_]+", label.casefold()))


def _collision_key(label: str) -> str:
    # Series names and pack sizes can conceal a title conflict. Keep them for exact evidence.
    parts = label.split("|")
    if (
        len(parts) > 2
        and _SUPPORT.fullmatch("|" + parts[1])
        and not re.search(r"\b(?:pose|variant|version)s?\b", _key(" ".join(parts[2:])))
    ):
        label = parts[0]
    title = _key(label)
    return re.sub(r" set of \d+$", "", title)


def _metadata(path: PurePosixPath) -> bool:
    return any(part.casefold() == "__macosx" or part.startswith("._") for part in path.parts)


def _paths(values: Iterable[str]) -> set[str]:
    if isinstance(values, str):
        raise TypeError("Expected a collection of paths.")
    result = set(values)
    for path in result:
        if "\\" in path or ":" in path or any(p in {"", ".", ".."} for p in path.split("/")):
            raise ValueError(f"Expected a store-relative path: {path!r}")
    return {p for p in result if not _metadata(PurePosixPath(p))}


def _members(paths: Iterable[str], title: str) -> list[str]:
    hits = []
    for path in paths:
        # Archive names are opaque metadata. Never resolve or extract them.
        name = PurePosixPath(path.replace("\\", "/"))
        if _metadata(name):
            continue
        if title and any(_key(p) == title for p in (*name.parts[:-1], name.stem)):
            hits.append(path)
    return sorted(set(hits))


def triage_candidates(
    library: Mapping[int, Mapping[str, object]],
    candidates: Mapping[int, Iterable[str]],
    loose_files: Iterable[str],
    archives: Mapping[str, Iterable[str]],
) -> dict[int, dict]:
    """Classify offline evidence for review without assigning ownership.

    Args:
        library: Full ID to title and creator metadata mapping.
        candidates: Listing IDs to candidate store-relative paths.
        loose_files: Store-relative mesh and slicer file paths.
        archives: Store-relative archive paths mapped to member names.

    Returns:
        Review queues, title conflicts and archive evidence keyed by listing ID.
    """
    titles: dict[int, str] = {}
    creators: dict[int, str] = {}
    collision_keys: dict[int, str] = {}
    same_title: dict[str, set[int]] = defaultdict(set)
    for i, row in library.items():
        title, creator = row["title"], row["creator"]
        if not isinstance(title, str) or not isinstance(creator, str):
            raise TypeError("Expected a title and creator string.")
        titles[i] = _key(title)
        creators[i] = canonical_creator(creator).strip().casefold()
        if not titles[i] or not creators[i]:
            raise ValueError("Missing title or creator.")
        collision_keys[i] = _collision_key(title)
        same_title[titles[i]].add(i)
        same_title[collision_keys[i]].add(i)

    loose = _paths(loose_files)
    parents = {str(d) for p in loose for d in PurePosixPath(p).parents}
    loose.update(parents)
    packed = {}
    for p in _paths(archives):
        members = archives[p]
        if isinstance(members, str):
            raise TypeError("Expected an iterable of archive members.")
        packed[p] = tuple(members)
    result = {}
    for i, paths in candidates.items():
        title = titles[i]
        paths_set = _paths(paths)
        found = sorted(paths_set & loose)
        queue = (
            "loose" if found else "archive" if paths_set and paths_set <= packed.keys() else "other"
        )
        conflicts = sorted((same_title[title] | same_title[collision_keys[i]]) - {i})
        outer = []
        inner = {}
        for path in sorted(paths_set.intersection(packed)):
            if _key(PurePosixPath(path).stem) == title:
                outer.append(path)
            if matches := _members(packed[path], title):
                inner[path] = matches
        result[i] = {
            "queue": queue,
            "loose": found,
            "collisions": conflicts,
            "cross_creator": any(creators[j] != creators[i] for j in conflicts),
            "archive_titles": outer,
            "archive_members": inner,
        }
    return result


def _company(name: str) -> str:
    return re.sub(r"\bcompany$", "co", " ".join(re.findall(r"[^\W_]+", name.casefold())))


def legal_credit(text: str, creators: Iterable[str]) -> str | None:
    """Identify one explicit creator credit in caller-supplied LEGAL.txt text.

    Pass the complete notice and all creator names. Oversized or conflicting
    notices yield no credit. The result identifies no listing or item.
    """
    if len(text) > 65536 or isinstance(creators, str):
        return None
    marker = " models & encounters are copyrighted works"
    notice = "\n".join(" ".join(line.casefold().split()) for line in text.splitlines())
    if notice.count(marker) != 1:
        return None
    start, _, end = notice.partition(marker)
    if end and end[0].isalnum():
        return None
    company = _company(start.split("\n")[-1])
    matches = {c for c in creators if company and _company(c) == company}
    return next(iter(matches)) if len(matches) == 1 else None
