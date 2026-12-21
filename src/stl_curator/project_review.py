"""Read-only review of Chitubox projects and confirmed version credits."""

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Annotated

import numpy as np
import typer

from .chitubox_preview import ordered_scale, read_preview, read_project
from .creators import version_credits
from .duplicate_geometry import _chunks
from .duplicate_scan import _walk
from .preview_plan import _relative
from .support_geometry import _read


def _stem(name: str) -> str:
    return re.sub(r"[\s_]+", " ", name.casefold()).strip()


def _stl(path: Path) -> np.ndarray:
    try:
        return _read(path)
    except ValueError:
        # Text parsing materializes the whole mesh. Keep a smaller budget for it.
        with path.open("rb") as stream:
            header = stream.read(84)
        if path.stat().st_size > 32 * 1024**2 or not header.lstrip().lower().startswith(b"solid"):
            raise
        return np.concatenate(list(_chunks(path, {})))


def review_projects(root: Path, owners: dict[str, str]) -> list[dict]:
    """Check mapped projects against a unique sibling STL using all vertices."""
    paths = {key: p for key, p in _walk(root) if key in owners}
    siblings = defaultdict(list)
    for key, p in paths.items():
        if p.suffix.lower() == ".stl":
            siblings[p.parent, _stem(p.stem)].append(key)
    rows = []
    for key in sorted(owners):
        if not key.lower().endswith(".chitubox"):
            continue
        row: dict = {"project": key, "note": owners[key], "status": "unavailable"}
        rows.append(row)
        if key not in paths:
            continue
        try:
            path = paths[key]
            with path.open("rb") as stream:
                try:
                    name, model = read_project(stream)
                except ValueError:
                    stream.seek(0)
                    read_preview(stream)
                    row.update(preview="thumbnail", status="unresolved")
                    continue
            row["preview"] = "model"
            row["status"] = "unresolved"
            if not name or any(c in name for c in "/\\:") or not name.lower().endswith(".stl"):
                continue
            # Never open an embedded filename. Select only scanned, mapped siblings.
            candidates = siblings[path.parent, _stem(name[:-4])]
            row["candidates"] = candidates
            if len(candidates) != 1:
                continue
            stl = candidates[0]
            row.update(stl=stl, stl_note=owners[stl], triangles=len(model))
            scale = ordered_scale(_stl(paths[stl]), model)
            if scale is None:
                row["status"] = "inconclusive"
            else:
                row.update(scale=scale, status="same" if scale == 1 else "scaled")
        except (ValueError, OSError, np.linalg.LinAlgError):
            row["status"] = "unavailable"
    return rows


def project_review(
    store_root: Annotated[Path, typer.Option(exists=True, file_okay=False)],
    owners: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    credits: Annotated[Path | None, typer.Option(exists=True, dir_okay=False)] = None,
) -> None:
    """Report project variants and optional curator-confirmed sibling credits as JSON."""
    try:
        raw = json.loads(owners.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict):
            raise TypeError("Expected a source to note mapping")
        mapping = {
            _relative(k).as_posix(): _relative(v).as_posix().removesuffix(".md")
            for k, v in raw.items()
        }
        if len(mapping) != len(raw) or any(not v for v in mapping.values()):
            raise ValueError("Ambiguous ownership paths")
        confirmed = {}
        if credits:
            data = json.loads(credits.read_text(encoding="utf-8-sig"))
            if not isinstance(data, dict) or not isinstance(data.get("confirmed"), dict):
                raise ValueError("Expected confirmed creator records")
            for k, record in data["confirmed"].items():
                if not isinstance(record, dict) or not isinstance(record.get("creator"), str):
                    raise TypeError("Invalid creator record")
                note = _relative(k).as_posix().removesuffix(".md")
                if note in confirmed:
                    raise ValueError("Duplicate creator key")
                confirmed[note] = record["creator"]
        report = {
            "review_only": True,
            "projects": review_projects(store_root, mapping),
            "version_credits": version_credits(mapping, confirmed),
        }
    except (OSError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(report, indent=2))
