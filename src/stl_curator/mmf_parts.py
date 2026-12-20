"""Compare MMF Object Parts to loose and packed filenames without inferring ownership."""

import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from pathlib import PurePosixPath

from stl_curator.mmf_triage import _metadata, _paths

_Sizes = Mapping[str, int | None]
_Key = tuple[str, str]


def _part(name: str, size: int | None) -> _Key | None:
    if size is not None and (type(size) is not int or size < 0):
        raise ValueError("Supply a nonnegative integer byte count or None.")
    name = re.sub(r"[\s_]+\(repaired\)$", "", name, flags=re.IGNORECASE)
    path = PurePosixPath(name.replace("\\", "/"))
    if _metadata(path) or not path.suffix or name.endswith(("/", "\\")):
        return None
    stem = re.sub(r"[\s_]+", " ", path.stem.casefold()).strip()
    stem = re.sub(r"(?<=[^\W_])-(?=[^\W_])", " ", stem)
    stem = stem.removesuffix(" (repaired)").rstrip()
    return (stem, path.suffix.casefold()) if stem else None


def _size(expected: int | None, actual: int | None) -> str:
    if expected is None or actual is None:
        return "unknown"
    return "equal" if expected == actual else "conflict"


def compare_parts(
    listings: Mapping[int, _Sizes],
    loose: _Sizes,
    archives: Mapping[str, _Sizes],
) -> dict[int, list[dict]]:
    """Report normalized part-name hits and competing evidence across the supplied batch.

    Args:
        listings: Listing IDs mapped to published filenames and exact bytes or None.
        loose: Store-relative loose files mapped to exact bytes or None.
        archives: Store-relative archives mapped to member names and uncompressed
            bytes or None. Member names are opaque and never extracted.

    Returns:
        All hits per ID, including shared names, base labels, repeated normalized
        filename manifests and size agreement. An unmatched ID has an empty list.
    """
    sources: dict[_Key, list[tuple[str, str | None, int | None]]] = defaultdict(list)
    for path in sorted(_paths(loose).difference(archives)):
        if key := _part(path, loose[path]):
            sources[key].append((path, None, loose[path]))
    for archive in sorted(_paths(archives)):
        for member, size in sorted(archives[archive].items()):
            if key := _part(member, size):
                sources[key].append((archive, member, size))

    shared: dict[_Key, set[int]] = defaultdict(set)
    names: dict[int, dict[str, _Key]] = {}
    signatures = {}
    for listing, parts in listings.items():
        names[listing] = {}
        for part, size in sorted(parts.items()):
            if key := _part(part, size):
                names[listing][part] = key
                shared[key].add(listing)
        signatures[listing] = tuple(sorted(names[listing].values()))

    counts = Counter(signatures.values())
    result: dict[int, list[dict]] = {}
    for listing, mapping in names.items():
        result[listing] = [
            {
                "part": part,
                "path": path,
                "member": member,
                "shared_with": sorted(shared[key] - {listing}),
                "base": bool(re.search(r"\bbases?\d*\b", key[0])),
                "size": _size(listings[listing][part], actual),
                "repeated": counts[signatures[listing]] > 1,
            }
            for part, key in mapping.items()
            for path, member, actual in sources.get(key, [])
        ]
    return result


def display_consistent(byte_count: int, displayed: str) -> bool | None:
    """Check whole binary KB, MB or GB labels, rounding half up.

    Compare only the same object, such as a ZIP with its published ZIP label.
    Unsupported labels return None. Neither outcome establishes identity.
    """
    if type(byte_count) is not int or byte_count < 0:
        raise ValueError("Expected a nonnegative integer byte count.")
    match = re.fullmatch(r"([0-9]{1,18})\s*([KMG])B", displayed.strip(), re.IGNORECASE | re.ASCII)
    if not match:
        return None
    unit = {"K": 1024, "M": 1024**2, "G": 1024**3}[match[2].upper()]
    return (byte_count + unit // 2) // unit == int(match[1])
