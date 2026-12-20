"""Replay local, evidence-checked assignments for unresolved model files."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path, PurePosixPath

from stl_curator.catalog_art import root_image
from stl_curator.catalog_inventory import _id
from stl_curator.catalog_notes import _check_relative_path, _text, valid_mmf_link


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


def _release_items(inventory: dict, items: list[dict]) -> list[str]:
    """Release only complete automatic records to their explicit successor."""
    automatic = {item["id"]: item for item in inventory["items"]}
    removed: set[str] = set()
    for item in items:
        replacements = item.get("replace_items", [])
        if not isinstance(replacements, list) or not all(isinstance(v, str) for v in replacements):
            raise ValueError("Expected an array of item IDs in replace_items.")
        if not replacements:
            continue
        requested = {
            _label(f, "path")
            for build in _rows(item, "builds", "name")
            for part in _rows(build, "parts", "name")
            for f in _rows(part, "files", "path")
        }
        for old_id in replacements:
            if old_id in removed or old_id not in automatic:
                return ["Conflicting or stale replacement item"]
            old = automatic[old_id]
            models = [f for c in old["choices"] for part in c["parts"] for f in part["files"]]
            if not all(f["path"] in requested for f in models):
                return [f"Incomplete assignment of {old['title']}"]
            removed.add(old_id)
            sidecars = old["sidecars"] + [f for c in old["choices"] for f in c["sidecars"]]
            for record in models + sidecars:
                inventory["review"].append(
                    {
                        "source_id": old["source_id"],
                        "path": record["path"],
                        "files": [record],
                        "reason": "reassigned_item_sidecar",
                    }
                )
    if not removed:
        return []
    inventory["items"] = [row for k, row in automatic.items() if k not in removed]
    retained = []
    for group in inventory["sets"]:
        group["item_ids"] = [k for k in group["item_ids"] if k not in removed]
        if group["item_ids"]:
            retained.append(group)
        else:
            for f in group["sidecars"]:
                inventory["review"].append(
                    {
                        "source_id": group["source_ids"][0],
                        "path": f["path"],
                        "files": [f],
                        "reason": "former_set_sidecar",
                    }
                )
    inventory["sets"] = retained
    return []


def _preview(
    row: dict, role: str, directory: str, images: dict, claims: set[str], errors: list[str]
) -> list[dict]:
    evidence = row.get("preview")
    if evidence is None:
        return []
    if not isinstance(evidence, dict) or not evidence:
        raise ValueError("Expected image evidence for preview.")
    path = _label(evidence, "path")
    image = images.get(path)
    if (
        path in claims
        or not PurePosixPath(path).is_relative_to(directory)
        or not image
        or any(
            type(evidence.get(k)) is not int or evidence[k] != image[k]
            for k in ("size", "mtime_ns")
        )
    ):
        errors.append(f"Conflicting, missing or stale preview: {path}")
        return []
    claims.add(path)
    return [{**image, "preview_role": role}]


def _reviewed_sets(
    data: dict, reviewed: list[dict], root: Path | None, previous: set[str], errors: list[str]
) -> list[dict]:
    groups = [] if data.get("sets") == [] or "sets" not in data else _rows(data, "sets", "key")
    if previous.difference(_label(g, "key") for g in groups):
        raise ValueError("A previous reviewed set is missing. Supply the complete decision file.")
    available = {row["decision_key"]: row for row in reviewed}
    claimed: set[str] = set()
    result = []
    for group in groups:
        key = _label(group, "key")
        identity = _id("reviewed-set", data["store_id"], key)
        members = group.get("members")
        if not isinstance(members, list) or not members:
            raise ValueError("Expected a nonempty list of reviewed set members.")
        rows = []
        for member in members:
            if not isinstance(member, str) or member not in available:
                raise ValueError("Unknown or duplicate reviewed set member.")
            row = available.pop(member)
            row["set_id"] = identity
            rows.append(row)
        art = []
        evidence = group.get("preview")
        if evidence is not None:
            if not isinstance(evidence, dict):
                raise ValueError("Expected set image evidence.")
            name = _label(evidence, "path")
            image = root_image(root, name) if root else None
            if not image or name.casefold() in claimed:
                errors.append(f"Missing or conflicting root image: {name}")
            else:
                claimed.add(name.casefold())
                art = _preview(group, "set", ".", {name: image}, set(), errors)
        result.append(
            {
                "id": identity,
                "title": _label(group, "title"),
                "decision_key": key,
                "item_ids": [row["id"] for row in rows],
                "source_ids": sorted({s for row in rows for s in row["source_ids"]}),
                "sidecars": art,
                "evidence": ["reviewed_assignment"],
            }
        )
    return result


def apply_decisions(
    inventory: dict,
    data: dict,
    previous_keys: set[str],
    *,
    root: Path | None = None,
    previous_sets: set[str] | None = None,
) -> list[str]:
    """Apply a complete batch only when every claim has fresh, unambiguous evidence."""
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ValueError("Expected a version 1 catalog decision file.")
    if data.get("store_id") != inventory["store_id"]:
        raise ValueError("Decisions belong to a different logical store.")
    items = _rows(data, "items", "key")
    if previous_keys.difference(_label(i, "key") for i in items):
        raise ValueError("A previous reviewed item is missing. Supply the complete decision file.")
    if errors := _release_items(inventory, items):
        return errors
    images = {
        f["path"]: f for row in inventory["review"] for f in row["files"] if f["kind"] == "image"
    }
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
        tags = item.get("tags", [])
        if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
            raise ValueError("Expected a list of tags.")
        creator = _label(item, "creator") if "creator" in item else None
        mmf = _label(item, "mmf_url") if "mmf_url" in item else None
        if mmf and not valid_mmf_link(mmf):
            raise ValueError("Invalid MyMiniFactory link.")
        choices = []
        pose_names: set[str] = set()
        sources = set()
        for build in _rows(item, "builds", "name"):
            name = _label(build, "name")
            pose = _label(build, "pose") if "pose" in build else None
            if pose:
                if pose in pose_names:
                    raise ValueError("Duplicate pose name.")
                pose_names.add(pose)
            elif "preview" in build:
                raise ValueError("A build preview requires a named pose.")
            if type(build.get("complete", True)) is not bool:
                raise ValueError("Expected a boolean for complete.")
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
                    support = file.get("support", record.get("support", "unknown"))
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
                    "kind": "pose" if pose else "build",
                    "pose": pose,
                    "build": name,
                    "parts": parts,
                    "part_count": len(parts) if build.get("complete", True) else None,
                    "sidecars": _preview(build, "pose", path, images, claims, errors),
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
                "sidecars": _preview(item, "item", path, images, claims, errors),
                "creator": creator,
                "mmf_url": mmf,
                "tags": tags,
                "replace_items": item.get("replace_items", []),
                "decision_key": key,
                "reason": _label(item, "reason"),
                "evidence": ["reviewed_assignment"],
            }
        )
    groups = _reviewed_sets(data, reviewed, root, previous_sets or set(), errors)
    if errors:
        return errors
    inventory["sets"].extend(groups)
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
