"""Read-only maintenance planning for full-store curation bundles."""

import json
from collections import defaultdict
from pathlib import Path
from typing import Annotated

import typer

from .catalog_command import _ordinary_chain
from .catalog_notes import _check_relative_path
from .curation import _compare, _full_members, _load, _separate
from .mmf import _object_id
from .mmf_snapshot import snapshot
from .scan import hash_file


def _metadata(path: Path) -> list[int]:
    _ordinary_chain(path)
    st = path.stat()
    return [st.st_size, st.st_mtime_ns]


def _duplicates(
    root: Path, current: dict[str, list[int]], fresh: set[str], owners: dict[str, str]
) -> list[dict]:
    # Only read bytes in nonempty size buckets touched by a new or changed file.
    sizes = {current[name][0] for name in fresh} - {0}
    buckets: dict[int, list[str]] = defaultdict(list)
    for name, (size, _) in current.items():
        if size in sizes:
            buckets[size].append(name)
    result = []
    for size in sorted(buckets):
        names = buckets[size]
        if len(names) < 2:
            continue
        groups: dict[str, list[str]] = defaultdict(list)
        for name in sorted(names):
            path = root / name
            if _metadata(path) != current[name]:
                raise ValueError(f"Store changed during comparison: {name}")
            digest = hash_file(path)
            if _metadata(path) != current[name]:
                raise ValueError(f"Store changed during hashing: {name}")
            groups[digest].append(name)
        for paths in groups.values():
            if len(paths) > 1 and fresh.intersection(paths):
                result.append(
                    {
                        "paths": paths,
                        "existing_notes": sorted({owners[p] for p in paths if p in owners}),
                    }
                )
    return result


def monitor_store(root: Path, bundle: Path) -> dict:
    """Compare a mounted store with reviewed evidence without modifying either input."""
    _separate(root, bundle)
    root = root.resolve()
    data = _load(bundle)
    if data["schema_version"] != 2:
        raise ValueError("Use a record-full bundle for whole-store monitoring.")
    diff = _compare(root, data)
    fresh = set(diff["added"] + diff["changed"])
    current = data["evidence"].copy()
    for name in diff["missing"]:
        del current[name]
    for name in fresh:
        _check_relative_path(name)
        current[name] = _metadata(root / name)
    owners = {p: item["note"] for item in _full_members(data)["items"] for p in item["files"]}
    affected = sorted({owners[p] for p in diff["missing"] + diff["changed"] if p in owners})
    return {
        "schema": "monitor-v1",
        "store_id": data["store_id"],
        "local": diff,
        "affected_notes": affected,
        "duplicates": _duplicates(root, current, fresh, owners),
    }


def monitor(
    store_root: Annotated[Path, typer.Option()],
    bundle: Annotated[Path, typer.Option(help="Private record-full baseline.")],
    capture: Annotated[
        Path | None, typer.Option(help="Current signed-in MMF rows in JSON.")
    ] = None,
    previous: Annotated[Path | None, typer.Option(help="Previous mmf-snapshot file.")] = None,
    expected: Annotated[int | None, typer.Option(min=1)] = None,
    creator: Annotated[
        str | None, typer.Option(help="Exact creator for filtered MMF captures.")
    ] = None,
) -> None:
    """Print a private change report and exact duplicate leads. Never update the vault."""
    try:
        mmf = None
        if capture is not None and previous is not None:
            library = snapshot(capture, creator, expected, previous)
            review = set(library["added"] + library["changed"])
            mmf = {
                key: library[key]
                for key in ("creator", "expected", "complete", "added", "changed", "not_seen")
            }
            mmf["review"] = [r for r in library["listings"] if _object_id(r["url"]) in review]
        elif any(arg is not None for arg in (capture, previous, expected, creator)):
            raise ValueError("Supply both --capture and --previous for MMF monitoring.")
        result = monitor_store(store_root, bundle)
        typer.echo(json.dumps(dict(result, mmf=mmf), indent=2))
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise typer.BadParameter(str(exc)) from exc
