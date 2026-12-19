"""Replay local, evidence-checked assignments for unresolved model files."""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath

from stl_curator.catalog_inventory import _id
from stl_curator.catalog_notes import _check_relative_path, _text


def _label(row: dict, field: str) -> str:
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Missing decision field: {field}")
    return value.strip()


def _rows(row: dict, field: str, unique: str) -> list[dict]:
    values = row.get(field)
    if not isinstance(values, list) or not values or not all(isinstance(v, dict) for v in values):
        raise ValueError(f"Expected nonempty list of records: {field}")
    labels = [_label(v, unique) for v in values]
    if len(labels) != len(set(labels)):
        raise ValueError(f"Duplicate {unique} in {field}")
    return values


def apply_decisions(inventory: dict, data: dict, previous_keys: set[str]) -> list[str]:
    """Apply a complete batch only when every claim has fresh, unambiguous evidence."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("Expected a version 1 catalog decision file.")
    if data.get("store_id") != inventory["store_id"]:
        raise ValueError("Decisions belong to a different logical store.")
    items = _rows(data, "items", "key")
    if previous_keys.difference(_label(i, "key") for i in items):
        raise ValueError("A previous reviewed item is missing. Supply the complete decision file.")
    assigned = {
        f["path"]
        for item in inventory["items"]
        for choice in item["choices"]
        for part in choice["parts"]
        for f in part["files"]
    }
    candidates = {
        f["path"]: (f, row["source_id"])
        for row in inventory["review"]
        for f in row["files"]
        if f["kind"] in {"mesh", "slicer_project"} and f["path"] not in assigned
    }
    claims: set[str] = set()
    errors = []
    reviewed = []
    folders = [PurePosixPath(p) for s in inventory["sources"] for p in s["scan_folders"]]
    for item in items:
        key = _label(item, "key")
        path = _label(item, "path")
        _check_relative_path(path)
        item_id = _id("reviewed", inventory["store_id"], key)
        choices = []
        sources = set()
        for build in _rows(item, "builds", "name"):
            name = _label(build, "name")
            choice_id = _id("choice", item_id, name)
            parts = []
            for part in _rows(build, "parts", "name"):
                label = _label(part, "name")
                variants = []
                for file in _rows(part, "files", "path"):
                    relative = _label(file, "path")
                    _check_relative_path(relative)
                    if not PurePosixPath(relative).is_relative_to(path):
                        raise ValueError(f"File outside the reviewed family: {relative}")
                    if relative in claims:
                        errors.append(f"Conflicting assignments for {relative}")
                        continue
                    claims.add(relative)
                    if relative not in candidates:
                        covered = any(PurePosixPath(relative).is_relative_to(f) for f in folders)
                        reason = "Missing or already grouped" if covered else "Outside the scan"
                        errors.append(f"{reason}: {relative}")
                        continue
                    record, source = candidates[relative]
                    if any(
                        type(file.get(k)) is not int or file[k] != record[k]
                        for k in ("size", "mtime_ns")
                    ):
                        errors.append(f"Changed or incomplete evidence for {relative}")
                        continue
                    support = file.get("support", "unknown")
                    if support not in ("unknown", "supported", "unsupported"):
                        raise ValueError(f"Invalid support label for {relative}")
                    variants.append({**record, "support": support})
                    sources.add(source)
                parts.append(
                    {"id": _id("part", choice_id, label), "title": label, "files": variants}
                )
            choices.append(
                {
                    "id": choice_id,
                    "title": name,
                    "kind": "build",
                    "pose": None,
                    "build": name,
                    "parts": parts,
                    "part_count": len(parts),
                    "sidecars": [],
                    "evidence": ["reviewed_assignment"],
                }
            )
        reviewed.append(
            {
                "id": item_id,
                "title": _label(item, "title"),
                "path": path,
                "source_ids": sorted(sources),
                "set_id": None,
                "choices": choices,
                "sidecars": [],
                "decision_key": key,
                "reason": _label(item, "reason"),
                "evidence": ["reviewed_assignment"],
            }
        )
    if errors:
        return errors
    remaining = []
    for row in inventory["review"]:
        files = [f for f in row["files"] if f["path"] not in claims]
        if files or not row["files"]:
            remaining.append({**row, "files": files})
    inventory["review"] = remaining
    inventory["items"].extend(reviewed)
    return []


def review_report(inventory: dict, errors: list[str]) -> str:
    """Summarize related evidence by folder and reason for local review."""
    lines = ["# Catalog review", ""]
    if errors:
        lines.extend(
            ["## Publication paused", "", "Resolve these decisions and rerun the scan.", ""]
        )
        lines.extend(f"- {_text(error)}" for error in errors)
        lines.append("")
    groups: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for row in inventory["review"]:
        for record in row["files"] or [row]:
            path = PurePosixPath(record["path"])
            groups[str(path.parent)][row["reason"]].append(path.name)
    if not groups and not errors:
        lines.append("No unresolved groups.")
    for folder, reasons in sorted(groups.items()):
        lines.extend([f"## {_text(folder)}", ""])
        for reason, names in sorted(reasons.items()):
            sample = ", ".join(_text(name) for name in names[:4])
            rest = f" (+{len(names) - 4} more)" if len(names) > 4 else ""
            lines.append(
                f"- {reason.replace('_', ' ').capitalize()} ({len(names)}) — {sample}{rest}"
            )
        lines.append("")
    if not errors:
        lines.extend(["[File evidence](inventory.json)", ""])
    return "\n".join(lines)
