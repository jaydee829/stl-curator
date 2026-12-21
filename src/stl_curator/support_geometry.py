"""Rigid triangle containment for repeated titles, without altering source meshes."""

import re
from collections import defaultdict
from itertools import combinations, permutations
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree  # ty: ignore[missing-module-member]

from .duplicate_geometry import _STL
from .duplicate_scan import _walk
from .mmf_triage import _key

_TOL = 0.0001
_LIMIT = 3_200_000


def _edges(tri: np.ndarray) -> np.ndarray:
    lengths = np.empty((len(tri), 3))
    for i in range(3):
        lengths[:, i] = np.linalg.norm(tri[:, i].astype(float) - tri[:, i - 1], axis=1)
    lengths.sort(axis=1)
    return lengths


def _align(sample: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray] | None:
    # Edge lengths seed correspondence even when supports dominate the target.
    distances, indices = cKDTree(_edges(target)).query(_edges(sample))
    keep = distances < 3e-5
    x = sample[keep].mean(1)
    y = target[indices[keep]].mean(1, dtype=float)
    for _ in range(4):
        if len(x) < 32:
            return None
        a, b = x.mean(0), y.mean(0)
        u, _, v = np.linalg.svd((x - a).T @ (y - b))
        rotation = u @ v
        if np.linalg.det(rotation) < 0:
            return None
        shift = b - a @ rotation
        errors = np.linalg.norm(x @ rotation + shift - y, axis=1)
        keep = errors <= max(3 * _TOL, 2 * np.median(errors))
        x, y = x[keep], y[keep]
    return rotation, shift


def compare_surfaces(first: np.ndarray, second: np.ndarray) -> dict:
    """Compare two finite millimetre triangle arrays by rigid alignment.

    Returns a review lead, never a claim that extra triangles are supports.
    The reference index identifies the mesh with fewer triangles. Large meshes
    use deterministic sampling and cannot receive a full containment verdict.
    """
    reference = int(len(second) < len(first))
    source, target = (second, first) if reference else (first, second)
    for mesh in (source, target):
        if mesh.shape[1:] != (3, 3) or not np.isfinite(mesh).all():
            raise ValueError("Expected finite triangles")
    result: dict = {
        "reference": reference,
        "faces": len(source),
        "target_faces": len(target),
        "status": "inconclusive",
    }
    if len(source) < 100:
        return result
    sample = source[
        np.random.default_rng(61).choice(len(source), min(10000, len(source)), replace=False)
    ].astype(float)
    alignment = _align(sample, target)
    if alignment is None:
        return result
    rotation, shift = alignment
    tested = source if len(source) <= 500_000 else sample
    tree = cKDTree(target.mean(1, dtype=float))
    matches = set()
    for start in range(0, len(tested), 8192):
        transformed = tested[start : start + 8192] @ rotation + shift
        _, indices = tree.query(transformed.mean(1))
        candidates = target[indices]
        # Check all corners, including reversed winding. Never reuse a target face.
        good = np.zeros(len(indices), dtype=bool)
        for order in permutations(range(3)):
            good |= np.max(np.abs(transformed - candidates[:, order, :]), axis=(1, 2)) <= _TOL
        matches.update(indices[good].tolist())
    result.update(matched=len(matches), tested=len(tested))
    if len(matches) == len(source):
        result["status"] = "contained"
    elif len(matches) >= 0.8 * len(tested):
        result["status"] = "sampled" if len(tested) < len(source) else "partial"
    return result


def _read(path: Path) -> np.ndarray:
    with path.open("rb") as stream:
        header = stream.read(84)
        count = int.from_bytes(header[80:84], "little")
        if not 0 < count <= _LIMIT or path.stat().st_size != 84 + count * 50:
            raise ValueError("Expected a binary STL with at most 3.2 million faces")
        return np.memmap(stream, mode="r", offset=84, dtype=_STL, shape=(count,))["xyz"]


_WITHOUT_BASE = re.compile(r" (?:no ?base|without base|baseless)$")
_WITH_BASE = re.compile(r" (?:with base|plus base|and base|based|simple base)$")


def _variant_key(label: str) -> str:
    name = _key(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label))
    return re.sub(
        r"^(?:stl |lys )?(?:sup |supported |unsupported )?| (?:sup|unsupported|beefed)$", "", name
    ).strip()


def _model_name(label: str) -> str:
    return _WITH_BASE.sub("", _WITHOUT_BASE.sub("", label))


def support_reviews(root: Path, notes: dict[str, dict]) -> list[dict]:
    """Compare corresponding loose STL parts in matching notes and same-folder baseless variants."""
    paths = {k: p for k, p in _walk(root) if p.suffix.lower() == ".stl"}
    groups = defaultdict(set)
    variants = defaultdict(set)
    without_base = set()
    for key, note in notes.items():
        title = _key(note.get("title") or "")
        if not title or note.get("kind") in {"release", "set", "bundle", "index"}:
            continue
        for p in note.get("files", []):
            if p not in paths:
                continue
            stem = _key(paths[p].stem)
            part = re.sub(
                r"^(?:stl |lys )?(?:sup |supported |unsupported )?| (?:sup|unsupported|beefed)$",
                "",
                stem,
            ).strip()
            # Variant suffixes can change both title and filename. Constrain these
            # additional comparisons to one folder and matching model stems.
            variant_part = _variant_key(paths[p].stem)
            stem_key = _model_name(variant_part)
            if _WITHOUT_BASE.search(variant_part):
                without_base.add(p)
            if stem_key and not re.search(r"\bbases?\b", stem_key):
                variants[paths[p].parent, _model_name(_variant_key(note["title"])), stem_key].add(
                    (key, p)
                )
            if part and not re.search(r"\bbases?\b", part):
                groups[title, part].add((key, p))
    rows = []
    seen = set()
    batches = [(False, groups[k]) for k in sorted(groups)]
    batches.extend((True, variants[k]) for k in sorted(variants))
    for variant, group in batches:
        for (left, a), (right, b) in combinations(sorted(group), 2):
            if variant and (a in without_base) == (b in without_base):
                continue
            if (left == right and not variant) or a == b or (a, b) in seen:
                continue
            seen.add((a, b))
            try:
                result = compare_surfaces(_read(paths[a]), _read(paths[b]))
            except (OSError, ValueError, np.linalg.LinAlgError) as exc:
                result = {
                    "status": "unavailable",
                    "reason": str(exc) if not isinstance(exc, OSError) else "Read error",
                }
            rows.append({"notes": [left, right], "paths": [a, b], **result})
    return rows
