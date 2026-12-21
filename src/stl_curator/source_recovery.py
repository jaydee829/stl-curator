"""Review private source metadata without fetching or assigning files."""

import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import PurePosixPath

from stl_curator.creators import canonical_creator, non_miniature

_PARTS = {
    "base",
    "bases",
    "arm",
    "arms",
    "leg",
    "legs",
    "head",
    "hand",
    "hands",
    "body",
    "part",
    "parts",
    "weapon",
    "weapons",
    "left",
    "right",
    "supported",
    "presupported",
    "unsupported",
    "support",
    "pre",
    "main",
    "torso",
    "model",
    "file",
    "stl",
}


def _signature(name: str, size: object) -> tuple[str, int] | None:
    path = PurePosixPath(name.replace("\\", "/").casefold())
    if (
        type(size) is not int
        or size <= 0
        or path.suffix not in {".stl", ".lys", ".chitubox", ".obj", ".3mf"}
    ):
        return None
    words = re.findall(r"[^\W\d_]+", path.stem)
    if "base" in words or "bases" in words or len({w for w in words if len(w) > 2} - _PARTS) < 2:
        return None
    return path.name, size


def recover(
    local: Mapping[str, Mapping[str, int]], references: Iterable[Mapping[str, object]]
) -> dict[str, dict[str, object]]:
    """Return review leads grouped by note, retaining all conflicting makers.

    Local records map relative paths to byte counts. References have name,
    bytes, creator and optionally an explicit guest maker from a delivery.
    """
    index: dict[tuple[str, int], set[str]] = defaultdict(set)
    for row in references:
        maker = row.get("guest", row.get("creator"))
        name = row.get("name")
        if not isinstance(name, str) or not isinstance(maker, str) or not maker.strip():
            continue
        if sig := _signature(name, row.get("bytes")):
            index[sig].add(canonical_creator(maker.strip()))
    results: dict[str, dict[str, object]] = {}
    for note, files in local.items():
        credits: dict[str, list[str]] = defaultdict(list)
        poses: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
        for path, size in sorted(files.items()):
            if non_miniature(path):
                continue
            sig = _signature(path, size)
            if sig is None:
                continue
            for creator in sorted(index.get(sig, set())):
                credits[creator].append(path)
            stem = re.sub(r"[\W_]+", " ", PurePosixPath(sig[0]).stem).strip()
            match = re.fullmatch(
                r"(.+) (adventuring|storytelling)(?: (?:pre ?supported|supported|unsupported))?",
                stem,
            )
            if match:
                poses[match[1]][match[2]].append(path)
        pairs = {
            k: sorted(v["adventuring"] + v["storytelling"]) for k, v in poses.items() if len(v) == 2
        }
        if credits or pairs:
            results[note] = {
                "credits": dict(credits),
                "conflict": len(credits) > 1,
                "paired_poses": pairs,
            }
    return results
