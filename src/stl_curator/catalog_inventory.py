"""Read-only catalog discovery; intentionally separate from content-hashing ingest."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

DEFAULT_STORE_ID = "3d-printing"
INVENTORY_VERSION = 2

_MESHES = {"stl", "obj", "3mf"}
_PROJECTS = {"lys", "chitubox", "ctb"}
_IMAGES = {"png", "jpg", "jpeg", "webp", "bmp", "gif", "avif"}
_GUIDES = {"pdf", "md", "txt", "rtf", "doc", "docx"}
_ARCHIVES = {"zip", "7z", "rar", "tar", "tgz", "gz", "bz2", "xz"}
_PARTS = {
    "arm",
    "arms",
    "base",
    "body",
    "head",
    "hull",
    "leg",
    "legs",
    "stand",
    "tail",
    "wing",
    "wings",
}
_NEUTRAL_DIRS = {"stl", "stls", "obj", "3mf", "files", "parts", "meshes", "models"}
_NEUTRAL_DIR_KEYS = {(name,) for name in _NEUTRAL_DIRS}
_GENERIC = {"model", "mesh", "file", "object", "part", "export", "untitled", "piece"}
_PREVIEW = {"preview", "render", "promo", "image", "photo"}
_SUPPORT = {
    ("pre", "supported"): "supported",
    ("no", "supports"): "unsupported",
    ("with", "supports"): "supported",
    ("without", "supports"): "unsupported",
    ("presupported",): "supported",
    ("supported",): "supported",
    ("unsupported",): "unsupported",
    ("supportless",): "unsupported",
}


@dataclass(frozen=True)
class _Name:
    base: tuple[str, ...]
    pose: str = ""
    build: str = ""
    part: str = ""
    support: str = "unknown"
    conflict: bool = False


def _tokens(value: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", value, re.UNICODE))


def _key(tokens: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(token.casefold() for token in tokens)


def _parse(raw_tokens: tuple[str, ...], anchor: tuple[str, ...] = ()) -> _Name:
    """Interpret explicit token boundaries only; discard no free-form suffix."""
    tokens = list(raw_tokens)
    support = "unknown"
    for marker, value in _SUPPORT.items():
        for i in range(len(tokens) - len(marker) + 1):
            if _key(tuple(tokens[i : i + len(marker)])) == marker:
                if support not in {"unknown", value}:
                    return _Name((), conflict=True)
                support = value
                del tokens[i : i + len(marker)]
                break
    low = _key(tuple(tokens))
    if not low:
        return _Name((), support=support)
    # Known export marker, only when both an explicit support marker and an
    # exact item-folder match remain. Never discard arbitrary prefix words.
    if (
        anchor
        and support == "supported"
        and low[0] == "stl"
        and low[1 : len(anchor) + 1] == _key(anchor)
    ):
        tokens = tokens[1:]
        low = low[1:]
    # A named anatomical part is evidence only after the exact item-folder name
    # (or an explicit pose/build choice), never after a shared arbitrary prefix.
    anchor_len = len(anchor) if anchor and low[: len(anchor)] == _key(anchor) else 0
    markers = {"pose", "build", "part"}
    offset = next(
        (
            i
            for i, token in enumerate(low)
            if token in markers and i >= anchor_len and i + 1 < len(low)
        ),
        len(low),
    )
    named_part_at = next(
        (
            i
            for i, token in enumerate(low)
            if token in _PARTS and ((anchor_len and i == anchor_len) or i > offset)
        ),
        len(low),
    )
    base = tuple(tokens[: min(offset, named_part_at)])
    if anchor and len(low) == 1 and low[0] in _PARTS and _key(anchor) != low:
        return _Name((), part=low[0], support=support)
    details = {}
    i = min(offset, named_part_at)
    while i < len(low):
        token = low[i]
        if token in markers and i + 1 < len(low) and low[i + 1] not in markers:
            # Labels are one token in this first slice. Unexplained suffixes are
            # reviewed rather than silently folded into the choice.
            if token == "part" and details.get("part"):
                details["part"] += " part " + low[i + 1]
            elif token not in details:
                details[token] = ("part " if token == "part" else "") + low[i + 1]
            else:
                return _Name((), conflict=True)
            i += 2
        elif token in _PARTS and "part" not in details:
            details["part"] = token
            i += 1
        else:
            return _Name((), conflict=True)
    return _Name(
        base, details.get("pose", ""), details.get("build", ""), details.get("part", ""), support
    )


def _native(path: Path) -> str:
    value = str(path)
    if os.name != "nt" or value.startswith("\\\\?\\"):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value


def _linked(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _id(prefix: str, *scope: str) -> str:
    # Hash metadata only, never source file contents. JSON keeps separators
    # unambiguous even if names contain punctuation or unusual characters.
    data = json.dumps(scope, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return f"{prefix}-{hashlib.sha256(data).hexdigest()[:24]}"


def _kind(extension: str) -> str:
    for name, extensions in (
        ("mesh", _MESHES),
        ("slicer_project", _PROJECTS),
        ("image", _IMAGES),
        ("guide", _GUIDES),
        ("archive", _ARCHIVES),
    ):
        if extension in extensions:
            return name
    return "other"


def _entry(path: Path, store: Path, info: os.stat_result) -> dict:
    extension = path.suffix.removeprefix(".").lower()
    kind = _kind(extension)
    return {
        "path": path.relative_to(store).as_posix(),
        "kind": kind,
        "format": extension,
        "size": info.st_size,
        "mtime_ns": info.st_mtime_ns,
        **({"opened": False} if kind == "archive" else {}),
    }


def _review(source_id: str, path: str, reason: str, files: Iterable[dict] = ()) -> dict:
    return {"source_id": source_id, "path": path, "reason": reason, "files": list(files)}


def _scan(store: Path, root: Path, source_id: str) -> tuple[list[dict], list[dict]]:
    files, review = [], []
    pending = [root]
    while pending:
        directory = pending.pop()
        try:
            info = os.lstat(_native(directory))
            if _linked(info):
                review.append(
                    _review(source_id, directory.relative_to(store).as_posix(), "linked_path")
                )
                continue
            with os.scandir(_native(directory)) as entries:
                for entry in entries:
                    child = directory / entry.name
                    rel = child.relative_to(store).as_posix()
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except OSError:
                        review.append(_review(source_id, rel, "inaccessible_path"))
                        continue
                    if _linked(info):
                        review.append(_review(source_id, rel, "linked_path"))
                    elif stat.S_ISDIR(info.st_mode):
                        pending.append(child)
                    elif stat.S_ISREG(info.st_mode):
                        files.append(_entry(child, store, info))
                    else:
                        review.append(_review(source_id, rel, "non_regular_path"))
        except OSError:
            review.append(
                _review(source_id, directory.relative_to(store).as_posix(), "inaccessible_path")
            )
    return sorted(files, key=lambda f: f["path"]), review


def _validated_bounds(
    store_root: Path, source_roots: Iterable[Path | str]
) -> tuple[Path, list[Path]]:
    store = Path(os.path.abspath(store_root))
    requested = set()
    checked: set[Path] = set()
    for source in source_roots:
        root = Path(os.path.abspath(store / source))
        if root == store or not root.is_relative_to(store):
            raise ValueError("source roots must be explicit directories strictly under the store")
        for directory in (*reversed(root.parents), root):
            if directory in checked:
                continue
            try:
                info = os.lstat(_native(directory))
            except OSError as exc:
                raise ValueError(f"not an accessible directory: {directory}") from exc
            if _linked(info):
                raise ValueError(f"source root path crosses a link or reparse point: {directory}")
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError(f"not a directory: {directory}")
            checked.add(directory)
        # After rejecting aliases, recover the filesystem's actual spelling on Windows.
        requested.add(root.resolve(strict=True))
    if not requested:
        raise ValueError("at least one bounded source root is required")
    if any(parent in requested for root in requested for parent in root.parents):
        raise ValueError("source roots must not overlap")
    return store, sorted(requested, key=lambda root: root.relative_to(store).as_posix())


def _directory_layout(directory: Path) -> tuple[Path, dict[str, set[str]]]:
    inherited: dict[str, set[str]] = defaultdict(set)
    # Interpret the selected file's lexical ancestors without scanning siblings.
    # Selecting a support/pose subfolder must preserve its enclosing item.
    while len(directory.parts) > 1:
        tokens = _tokens(directory.name)
        parsed = _parse(tokens)
        recognized = (
            _key(tokens) in _NEUTRAL_DIR_KEYS
            or not parsed.base
            and not parsed.conflict
            and any((parsed.pose, parsed.build, parsed.part, parsed.support != "unknown"))
        )
        if not recognized:
            break
        for category in ("pose", "build", "part", "support"):
            value = getattr(parsed, category)
            if value and value != "unknown":
                inherited[category].add(value)
        directory = directory.parent
    return directory, inherited


def _layout(path: Path) -> tuple[Path, _Name]:
    directory, inherited = _directory_layout(path.parent)
    anchor = _tokens(directory.name)
    name = _parse(_tokens(path.stem), anchor)
    for category in ("pose", "build", "part", "support"):
        value = getattr(name, category)
        if value and value != "unknown":
            inherited[category].add(value)
    if name.conflict or any(len(values) > 1 for values in inherited.values()):
        return directory, _Name((), conflict=True)
    return directory, _Name(
        name.base,
        next(iter(inherited["pose"]), ""),
        next(iter(inherited["build"]), ""),
        next(iter(inherited["part"]), ""),
        next(iter(inherited["support"]), "unknown"),
    )


def _plain_label(base: tuple[str, ...]) -> bool:
    return bool(base and _key(base)[0] not in _GENERIC and any(not t.isdecimal() for t in base))


def _numbered_pairs(entries: list[tuple[dict, _Name]]) -> dict[str, _Name]:
    """Require repeated body/base mesh pairs before interpreting a number as an item."""
    parts: dict[tuple[str, ...], set[str]] = defaultdict(set)
    candidates: dict[str, _Name] = {}
    for record, name in entries:
        if name.conflict or name.part or name.build or name.pose:
            continue
        tokens = name.base
        if tokens and tokens[0].casefold() in {"lys", "stl"}:
            if tokens[0].casefold() != record["format"] or name.support != "supported":
                continue
            tokens = tokens[1:]
        if len(tokens) < 3 or not tokens[-2].isdecimal() or not _plain_label(tokens[:-2]):
            continue
        part = tokens[-1].casefold()
        if part not in {"base", "body"}:
            continue
        base = tokens[:-1]
        candidates[record["path"]] = _Name(base, part=part, support=name.support)
        if record["kind"] == "mesh":
            parts[_key(base)].add(part)
    complete = {base for base, labels in parts.items() if labels == {"base", "body"}}
    counts = Counter(base[:-1] for base in complete)
    return {
        path: name
        for path, name in candidates.items()
        if _key(name.base) in complete and counts[_key(name.base[:-1])] >= 2
    }


def _pose_series(entries: list[tuple[dict, _Name]], anchor: tuple[str, ...]) -> dict[str, _Name]:
    """Require one folder-matched series of mesh and numbered base pairs."""
    if not _plain_label(anchor):
        return {}
    stem = "".join(_key(anchor))
    candidates = {}
    styles = set()
    names = set()
    meshes = defaultdict(set)
    for record, name in entries:
        if name.conflict or name.pose or name.build or name.part:
            return {}
        tokens = _key(name.base)
        if tokens and tokens[0] in {"lys", "stl"}:
            if tokens[0] != record["format"] or name.support != "supported":
                return {}
            tokens = tokens[1:]
        part = "body"
        if len(tokens) >= 3 and tokens[-1] == "base":
            styles.add("suffix")
            tokens = tokens[:-1]
            part = "base"
        elif len(tokens) >= 3 and tokens[-2] == "base":
            styles.add("prefix")
            tokens = tokens[:-2] + tokens[-1:]
            part = "base"
        if len(tokens) < 2 or not tokens[-1].isdecimal():
            return {}
        base = tokens[:-1]
        names.add(base)
        if stem not in {"".join(base), "".join(base) + "s"}:
            return {}
        number = tokens[-1]
        if record["kind"] == "mesh":
            meshes[number].add(part)
        candidates[record["path"]] = _Name(anchor, pose=number, part=part, support=name.support)
    if len(styles) != 1 or len(names) != 1 or len(meshes) < 2:
        return {}
    if len({number.lstrip("0") for number in meshes}) != len(meshes):
        return {}
    if any(labels != {"base", "body"} for labels in meshes.values()):
        return {}
    if any(n.pose not in meshes for n in candidates.values()):
        return {}
    return candidates


def _group_meshes(
    files: list[dict], source_id: str, store_id: str
) -> tuple[list[dict], list[dict]]:
    layouts = defaultdict(list)
    review = []
    # Match only exact sibling exports. Treating slicer folders as globally
    # transparent would also merge unrelated meshes and their artwork.
    mesh_paths = {Path(f["path"]) for f in files if f["format"] == "stl"}
    mesh_directories = {Path(f["path"]).parent for f in files if f["kind"] == "mesh"}
    for record in files:
        path = Path(record["path"])
        if record["format"] == "lys" and path.parent.name.casefold() in {
            "lyche",
            "lychee",
            "lychee file",
        }:
            sibling = path.parent.parent / path.name
            if path.parent not in mesh_directories and sibling.with_suffix(".stl") in mesh_paths:
                path = sibling
        directory, name = _layout(path)
        layouts[directory].append((record, name))
    items = []
    for directory, entries in sorted(layouts.items()):
        anchor = _tokens(directory.name)
        series = _pose_series(entries, anchor)
        entries = [(record, series.get(record["path"], name)) for record, name in entries]
        paired = _numbered_pairs(entries)
        entries = [(record, paired.get(record["path"], name)) for record, name in entries]
        # Exact folder match (or a part and no conflicting sibling item) anchors
        # an item; otherwise use explicit names and choices, not prefix guesses.
        anchor_has_match = any(
            not n.conflict and _key(n.base) == _key(anchor)
            for f, n in entries
            if f["kind"] == "mesh"
        )
        explicit_parts_only = all(
            not n.conflict and not n.base and n.part for f, n in entries if f["kind"] == "mesh"
        )
        folder_anchor = _plain_label(anchor) and (
            anchor_has_match or (len(directory.parts) > 1 and explicit_parts_only)
        )
        fingerprints = defaultdict(set)
        for record, name in entries:
            if record["kind"] == "mesh" and not name.conflict:
                fingerprints[_key(name.base)].add((record["format"], name.support))
        # Support pairs can describe components within a kit. Restrict the flat
        # release fallback to a top-level folder or one explicitly named Release.
        flat_export_families = {
            key
            for key, variants in fingerprints.items()
            if _plain_label(key) and len(variants) > 1 and not _PARTS.intersection(key)
        }
        allow_flat_export_families = (
            len(directory.parts) == 1 or "release" in _key(anchor)
        ) and len(flat_export_families) > 1
        meshes = defaultdict(list)
        projects = []
        unresolved_meshes = False
        for record, name in entries:
            base = name.base or (anchor if folder_anchor else ())
            anchored = folder_anchor and _key(base) == _key(anchor)
            explicit = bool(name.pose or name.build or name.part)
            if name.conflict or not _plain_label(base):
                unresolved_meshes |= record["kind"] == "mesh"
                review.append(_review(source_id, record["path"], "unresolved_file_name", [record]))
            elif (
                folder_anchor
                and not anchored
                and _key(base)[: len(anchor)] == _key(anchor)
                and record["path"] not in paired
            ):
                unresolved_meshes |= record["kind"] == "mesh"
                review.append(_review(source_id, record["path"], "ambiguous_item_suffix", [record]))
            elif record["kind"] == "slicer_project":
                projects.append((record, name, _key(base)))
            elif (
                anchored
                or explicit
                or len(fingerprints) == 1
                or (allow_flat_export_families and _key(base) in flat_export_families)
            ):
                meshes[_key(base)].append((record, name, base, anchored))
            else:
                unresolved_meshes = True
                review.append(
                    _review(source_id, record["path"], "ambiguous_shared_directory", [record])
                )

        # An extra component may belong to just one member of a numbered series.
        uncertain_pairs = set()
        if paired:
            for record, name in entries:
                if record["path"] in paired or record["kind"] != "mesh":
                    continue
                tokens = _key(name.base or _tokens(Path(record["path"]).stem))
                if tokens and tokens[0] == record["format"]:
                    tokens = tokens[1:]
                for index, token in enumerate(tokens):
                    if token.isdecimal():
                        uncertain_pairs.add(tokens[: index + 1])

        candidate_projects = defaultdict(list)
        for record, name, base_key in projects:
            candidate_projects[(base_key, name.pose, name.build, name.part)].append((record, name))

        for base_key, candidates in sorted(meshes.items()):
            _file, _name, base, anchored = candidates[0]
            path = directory.as_posix()
            label = directory.name if anchored else " ".join(base)
            item_id = _id("item", store_id, path, " ".join(base_key))
            by_choice = defaultdict(list)
            for record, name, _base, _anchored in candidates:
                by_choice[(name.pose, name.build)].append((record, name))
            # If marked alternatives coexist with unmarked files, those unmarked
            # files might be shared components or an unmarked alternate. Do not
            # silently duplicate them across alternatives; surface the ambiguity.
            unassigned = ("", "") in by_choice and len(by_choice) > 1
            if unassigned:
                ambiguous = [record for record, _ in by_choice[("", "")]]
                review.append(_review(source_id, path, "unassigned_choice_files", ambiguous))
                del by_choice[("", "")]
            choices = []
            for (pose, build), members in sorted(by_choice.items()):
                choice_id = _id("choice", item_id, pose, build)
                parts = defaultdict(list)
                for record, name in members:
                    parts[name.part].append((record, name))
                evidence = [
                    "metadata_only",
                    "explicit_part_labels" if any(parts) else "one_logical_part",
                ]
                part_count = len(parts)
                if _file["path"] in paired and base_key in uncertain_pairs:
                    evidence.append("additional_mesh_with_same_number")
                    part_count = None
                if anchored and unresolved_meshes:
                    evidence.append("unresolved_meshes_in_item_folder")
                    part_count = None
                if "" in parts and len(parts) > 1:
                    evidence.append("mixed_named_and_unlabeled_parts")
                    part_count = None
                    review.append(
                        _review(
                            source_id,
                            path,
                            "mixed_named_and_unlabeled_parts",
                            [record for record, _ in parts[""]],
                        )
                    )
                if (
                    ("", "") not in by_choice
                    and len(by_choice) >= 1
                    and any(not n.pose and not n.build for _, n, _, _ in candidates)
                ):
                    evidence.append("unassigned_files_may_be_shared_parts")
                    part_count = None
                choice_parts = []
                for part, variants in sorted(parts.items()):
                    variants += candidate_projects.pop((base_key, pose, build, part), [])
                    variant_keys = [(f["format"], n.support) for f, n in variants]
                    if len(variant_keys) != len(set(variant_keys)):
                        evidence.append("duplicate_format_support_labels")
                        part_count = None
                        review.append(
                            _review(
                                source_id,
                                path,
                                "duplicate_format_support_labels",
                                [record for record, _ in variants],
                            )
                        )
                    choice_parts.append(
                        {
                            "id": _id("part", choice_id, part),
                            "title": part or "Whole",
                            "files": sorted(
                                ({**record, "support": n.support} for record, n in variants),
                                key=lambda f: f["path"],
                            ),
                        }
                    )
                kind = (
                    "pose_build"
                    if pose and build
                    else "pose"
                    if pose
                    else "build"
                    if build
                    else "default"
                )
                choices.append(
                    {
                        "id": choice_id,
                        "title": " / ".join(
                            title
                            for title in (
                                f"Pose {pose}" if pose else "",
                                f"Build {build}" if build else "",
                            )
                            if title
                        )
                        or "Default",
                        "kind": kind,
                        "pose": pose or None,
                        "build": build or None,
                        "part_count": part_count,
                        "evidence": sorted(set(evidence)),
                        "parts": choice_parts,
                        "sidecars": [],
                    }
                )
            items.append(
                {
                    "id": item_id,
                    "title": label,
                    "source_id": source_id,
                    "set_id": None,
                    "path": path,
                    "choices": choices,
                    "sidecars": [],
                    "evidence": [
                        "folder_matched_numbered_poses"
                        if series
                        else "repeated_numbered_body_base_pairs"
                        if _file["path"] in paired
                        else "exact_folder_anchor"
                        if anchored
                        else "exact_base_format_or_support_pair"
                        if len(fingerprints[base_key]) > 1
                        else "explicit_choice_or_part_marker"
                        if any(n.part or n.pose or n.build for _, n, _, _ in candidates)
                        else "single_mesh_family_in_directory"
                    ],
                }
            )
        for projects in candidate_projects.values():
            for record, _ in projects:
                review.append(
                    _review(source_id, record["path"], "unmatched_slicer_project", [record])
                )
    return sorted(items, key=lambda i: (i["path"], i["title"], i["id"])), review


def _sets(items: list[dict], store_id: str) -> list[dict]:
    local_counts = Counter(Path(item["path"]) for item in items)
    parents = {directory.parent for directory in local_counts}
    boundaries = defaultdict(list)
    for item in items:
        directory = Path(item["path"])
        if (
            local_counts[directory] == 1
            and directory not in parents
            and len(directory.parts) > 1
            and "exact_folder_anchor" in item["evidence"]
        ):
            directory = directory.parent
        boundaries[directory].append(item)
    sets = []
    for directory, members in sorted(boundaries.items()):
        if len(members) < 2:
            continue
        path = directory.as_posix()
        set_id = _id("set", store_id, path)
        for item in members:
            item["set_id"] = set_id
        sets.append(
            {
                "id": set_id,
                "title": directory.name,
                "source_ids": sorted({item["source_id"] for item in members}),
                "path": path,
                "item_ids": [item["id"] for item in members],
                "sidecars": [],
                "evidence": ["distinct_item_identities_in_shared_boundary"],
            }
        )
    return sets


def _sidecars(files: list[dict], items: list[dict], sets: list[dict], source_id: str) -> list[dict]:
    review = []
    by_parent = defaultdict(list)
    for item in items:
        by_parent[Path(item["path"])].append(item)
    sets_by_path = {Path(s["path"]): s for s in sets}
    for record in files:
        path = Path(record["path"])
        stem = _tokens(path.stem)
        image_words = {token.casefold() for token in stem}
        while stem and stem[-1].casefold() in _PREVIEW:
            stem = stem[:-1]
        directory, name = _layout(path.with_stem("_".join(stem) or "preview"))
        local_items = by_parent[directory]
        exact = [item for item in local_items if _key(_tokens(item["title"])) == _key(name.base)]
        if (
            not exact
            and record["kind"] == "image"
            and len(local_items) == 1
            and stem
            and stem[0].isdecimal()
            and _key(stem) == _key(_tokens(directory.name))
            and _key(stem[1:]) == _key(_tokens(local_items[0]["title"]))
        ):
            exact = local_items
        item = exact[0] if len(exact) == 1 else None
        anchored = (
            len(local_items) == 1
            and directory not in sets_by_path
            and "exact_folder_anchor" in local_items[0]["evidence"]
        )
        if item is None and anchored:
            item = local_items[0]
        if item is not None:
            if record["kind"] == "image":
                if image_words & {"assembly", "guide", "manual", "instruction", "instructions"}:
                    role = "guide"
                elif exact or (
                    anchored and image_words <= {"preview", "render", "thumbnail", "promo"}
                ):
                    role = "pose" if name.pose else "item"
                else:
                    role = "unknown"
                record = {**record, "preview_role": role}
            choices = [
                choice
                for choice in item["choices"]
                if (name.pose or None) == choice["pose"] and (name.build or None) == choice["build"]
            ]
            if name.conflict or ((name.pose or name.build) and len(choices) != 1):
                review.append(
                    _review(source_id, record["path"], "unresolved_sidecar_choice", [record])
                )
            elif name.pose or name.build:
                choices[0]["sidecars"].append(record)
            else:
                item["sidecars"].append(record)
        else:
            release = sets_by_path.get(directory)
            if (
                release is not None
                and record["kind"] == "image"
                and any(
                    "repeated_numbered_body_base_pairs" in member["evidence"]
                    for member in local_items
                )
            ):
                review.append(
                    _review(source_id, record["path"], "unassigned_numbered_preview", [record])
                )
            elif release is not None:
                release["sidecars"].append(record)
            else:
                review.append(_review(source_id, record["path"], "unassigned_sidecar", [record]))
    return review


def build_catalog_inventory(
    store_root: Path, source_roots: Iterable[Path | str], *, store_id: str = DEFAULT_STORE_ID
) -> dict:
    """Return a JSON-serializable inventory for explicit store-relative or absolute roots.

    IDs use the persistent logical store ID and store-relative identity. A remount
    or a narrower scan retains IDs for the same inferred entities. Source stamps
    are size/mtime only. Never opens file contents, descends
    links/reparse points, or modifies the source. Run against a quiescent tree;
    this is not designed to secure a concurrently replaced directory.
    """
    if not store_id.strip() or store_id != store_id.strip():
        raise ValueError("store ID must be nonempty and have no surrounding whitespace")
    store, roots = _validated_bounds(store_root, source_roots)
    sources, items, review = [], [], []
    pending_sidecars = []
    scope_groups: dict[Path, list[Path]] = defaultdict(list)
    for path in roots:
        directory, _ = _directory_layout(path.relative_to(store))
        scope_groups[directory].append(path)
    for relative, scopes in sorted(scope_groups.items()):
        source_id = _id("source", store_id, relative.as_posix())
        sources.append(
            {
                "id": source_id,
                "path": relative.as_posix(),
                "scan_folders": [path.relative_to(store).as_posix() for path in scopes],
            }
        )
        files = []
        for path in scopes:
            selected, scan_review = _scan(store, path, source_id)
            files.extend(selected)
            review.extend(scan_review)
        model_files = [f for f in files if f["kind"] in {"mesh", "slicer_project"}]
        sidecars = [f for f in files if f["kind"] not in {"mesh", "slicer_project"}]
        local_items, group_review = _group_meshes(model_files, source_id, store_id)
        review.extend(group_review)
        pending_sidecars.append((sidecars, local_items, source_id))
        items.extend(local_items)
    items.sort(key=lambda item: (item["path"], item["title"], item["id"]))
    sets = _sets(items, store_id)
    for sidecars, local_items, source_id in pending_sidecars:
        review.extend(_sidecars(sidecars, local_items, sets, source_id))
    return {
        "schema_version": INVENTORY_VERSION,
        "store_id": store_id,
        "sources": sources,
        "sets": sets,
        "items": items,
        "review": sorted(review, key=lambda r: (r["path"], r["reason"], r["source_id"])),
    }
