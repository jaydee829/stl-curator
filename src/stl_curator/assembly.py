"""Review one flat folder of multipart exports in their original coordinate frame."""

import json
import re
from pathlib import Path

import numpy as np
import typer

from .duplicate_geometry import _chunks

Bounds = tuple[np.ndarray, np.ndarray]
_ROLES = {
    "base",
    "body",
    "torso",
    "head",
    "leg",
    "arm",
    "wing",
    "tail",
    "antlers",
    "paw",
    "hand",
    "foot",
    "horn",
}
_SKIP = {
    "supported",
    "support",
    "supports",
    "presupported",
    "plate",
    "plates",
    "layout",
    "raft",
    "sprue",
}


def _words(stem: str) -> list[str]:
    return re.findall("[a-z]+", re.sub("([a-z])([A-Z])", r"\1 \2", stem).lower())


def _bounds(path: Path) -> Bounds:
    low = np.full(3, np.inf)
    high = -low
    for triangles in _chunks(path, {}):
        points = triangles.reshape(-1, 3)
        low = np.minimum(low, points.min(axis=0))
        high = np.maximum(high, points.max(axis=0))
    if not np.isfinite([low, high]).all() or (high <= low).any():
        raise ValueError(f"Invalid part bounds for {path.name}")
    return low, high


def _connected(parts: list[Bounds]) -> bool:
    # A single connected bounds graph is a necessary condition, not a fit test.
    edges = [set() for _ in parts]
    for i, (a, b) in enumerate(parts):
        for j, (c, d) in enumerate(parts[:i]):
            scale = min(max(b - a), max(d - c))
            if np.linalg.norm((a + b - c - d) * 0.5) < scale * 0.02:
                return False
            gap = np.maximum(a, c) - np.minimum(b, d)
            if max(gap) <= scale * 0.01:
                edges[i].add(j)
                edges[j].add(i)
    seen = set()
    stack = [0]
    while stack:
        node = stack.pop()
        if node not in seen:
            seen.add(node)
            stack.extend(edges[node])
    return len(seen) == len(parts)


def assemblies(folder: Path) -> dict[str, list[Path]]:
    """Suggest configurations for a single subject without transforming its parts."""
    common = []
    wings: dict[str, list[Path]] = {}
    bodies = 0
    if set(_words(folder.name)) & _SKIP:
        return {}
    for p in sorted(folder.iterdir()):
        if p.suffix.lower() != ".stl" or p.name.startswith("._"):
            continue
        if not p.is_file() or p.is_symlink():
            raise ValueError("Expected ordinary STL files")
        tokens = _words(p.stem)
        words = set(tokens)
        if words & _SKIP or re.search(r"\b(?:no ?base|without base|baseless)\b", " ".join(tokens)):
            continue
        if not words & (_ROLES | {"closed"}) or words & {"whole", "assembled", "complete"}:
            return {}
        bodies += bool(words & {"body", "torso"})
        if "wing" in words or "closed" in words:
            kind = (
                "closed" if "closed" in words else "open" if words & {"open", "op"} else "default"
            )
            wings.setdefault(kind, []).append(p)
        else:
            common.append(p)
    if bodies != 1 or ("default" in wings and len(wings) > 1):
        return {}
    bounds: dict[Path, Bounds] = {}
    plans = {}
    for kind, files in (wings or {"default": []}).items():
        full = [p for p in files if "full" in _words(p.stem)]
        if full and (len(full) != 2 or sum("left" in _words(p.stem) for p in full) != 1):
            continue
        paths = common + (full or files)
        if len(paths) < 2:
            continue
        for path in paths:
            if path not in bounds:
                bounds[path] = _bounds(path)
        if _connected([bounds[p] for p in paths]):
            plans[kind] = paths
    return plans


def assembly_preview(folder: Path, output: Path | None = None, up: str = "z") -> None:
    """List STL assembly candidates or render them to a new external directory."""
    try:
        if up not in ("y", "z"):
            raise ValueError("Choose y or z for the up axis")
        plans = assemblies(folder)
        if output is not None and plans:
            if output.resolve().is_relative_to(folder.resolve()):
                raise ValueError("Output must be outside the source folder")
            output.mkdir(exist_ok=False)
            from .assembly_render import render_views

            for name, paths in plans.items():
                render_views(paths, output, name, up)
        typer.echo(json.dumps({k: [p.name for p in v] for k, v in plans.items()}, indent=2))
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
