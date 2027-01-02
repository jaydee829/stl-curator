"""Render resolved item records without touching the legacy model index.

The caller supplies stable IDs, grouping decisions, and support/part evidence.
This module does not scan assets, infer identity, or create preview binaries.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from tempfile import NamedTemporaryFile, mkdtemp
from urllib.parse import quote, unquote, urlsplit

import frontmatter

_FORMATS = frozenset({"stl", "lys", "chitubox", "ctb", "obj", "3mf", "ply"})
_SUPPORT = frozenset({"supported", "unsupported"})
_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,99}\Z")
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])\Z")
_TAG = re.compile(r"[\w/-]+\Z")
_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".bmp"})
_START = "<!-- catalog:generated -->"
_END = "<!-- /catalog:generated -->"
_BLOCK = re.compile(r"(?m)^" + re.escape(_START) + r"\n.*?^" + re.escape(_END) + r"$", re.DOTALL)
_YAML = re.compile(r"\A---[ \t]*\n.*?^---[ \t]*(?=\n|$)", re.MULTILINE | re.DOTALL)
_MISSING = object()


@dataclass(frozen=True)
class CatalogFile:
    relative_path: str
    format: str | None = None
    support: str | None = None
    facts: dict = field(default_factory=dict)


@dataclass(frozen=True)
class CatalogPose:
    name: str
    description: str | None = None
    preview: str | None = None
    pieces: tuple[str, ...] = ()


@dataclass(frozen=True)
class CatalogBuild:
    name: str
    part_count: int | None = None
    pieces: tuple[str, ...] = ()
    pose: str | None = None


@dataclass(frozen=True)
class CatalogItem:
    id: str
    title: str
    files: tuple[CatalogFile, ...]
    set_id: str | None = None
    creator_link: str | None = None
    semantic_tags: tuple[str, ...] = ()
    poses: tuple[CatalogPose, ...] = ()
    configurations: tuple[CatalogBuild, ...] = ()
    preview: str | None = None
    description: str | None = None
    mmf_url: str | None = None
    folder_uri: str | None = None


@dataclass(frozen=True)
class CatalogSet:
    id: str
    title: str
    creator_link: str | None = None
    preview: str | None = None
    original: str | None = None


def member_preview(item: CatalogItem) -> str | None:
    """Choose one representative image without repeating a pose gallery."""
    return item.preview or next((p.preview for p in item.poses if p.preview), None)


def _check_id(value: str) -> None:
    if not _ID.fullmatch(value) or _RESERVED.fullmatch(value):
        raise ValueError(f"Unsafe or noncanonical catalog id: {value!r}")


def _check_relative_path(path: str) -> None:
    parts = path.split("/")
    if any(part in {"", ".", ".."} for part in parts) or re.search(r"[:\\\x00-\x1f]", path):
        raise ValueError(f"Expected a vault- or source-relative POSIX path: {path!r}")


def _text(value: str) -> str:
    """Keep scanner text on one Markdown line; do not interpret its markup."""
    return re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", " ".join(value.split()))


def _preview_lines(target: str | None) -> list[str]:
    if not target:
        return []
    if target.startswith("file:///"):
        uri = urlsplit(target)
        if (
            not re.fullmatch(r"file:///[A-Za-z0-9/_.:~%-]+", target)
            or re.search(r"%(?![a-fA-F0-9]{2})", target)
            or uri.path.startswith("//")
        ):
            raise ValueError(f"Unsafe preview URI: {target!r}")
        decoded = unquote(uri.path)
        if (
            re.search(r"[\\\x00-\x1f]", decoded)
            or any(part in {"", ".", ".."} for part in decoded[1:].split("/"))
            or PurePosixPath(decoded).suffix.lower() not in _IMAGE_SUFFIXES
        ):
            raise ValueError(f"Unsafe preview URI path: {target!r}")
        return [f"![Preview](<{target}>)", f"[Open preview](<{target}>)"]
    _check_relative_path(target)
    if re.search(r"[\[\]|#^<>%]", target) or (
        PurePosixPath(target).suffix.lower() not in _IMAGE_SUFFIXES
    ):
        raise ValueError(f"Unsafe preview target: {target!r}")
    return [f"![[{target}]]"]


def _item_metadata(item: CatalogItem, catalog_set: CatalogSet | None) -> dict:
    tags = {
        f"format/{entry.format.lower()}"
        for entry in item.files
        if entry.format and entry.format.lower() in _FORMATS
    }
    for entry in item.files:
        _check_relative_path(entry.relative_path)
        if entry.support in _SUPPORT:
            tags.add(entry.support)
            if (
                item.folder_uri
                and entry.support == "supported"
                and entry.format in {"lys", "chitubox", "ctb"}
            ):
                tags.add("supported/lychee" if entry.format == "lys" else "supported/chitubox")
        elif entry.support is not None:
            raise ValueError(f"Invalid support evidence: {entry.support!r}")

    part_counts = [build.part_count for build in item.configurations]
    if any(count is not None and (type(count) is not int or count < 1) for count in part_counts):
        raise ValueError(f"Part counts must be positive integers or unknown: {item.id}")
    fields = {}
    if len(part_counts) == 1 and part_counts[0] is not None and part_counts[0] > 1:
        fields["part_count"] = part_counts[0]
        tags.add(f"parts/{part_counts[0]}")
    for tag in item.semantic_tags:
        if (
            not _TAG.fullmatch(tag)
            or not any(char.isalpha() for char in tag)
            or tag.startswith(("format/", "parts/"))
            or tag in _SUPPORT
        ):
            raise ValueError(f"Invalid semantic tag: {tag!r}")
        tags.add(tag)
    if item.mmf_url:
        fields["mmf"] = item.mmf_url
    fields["tags"] = sorted(tags)
    if catalog_set:
        fields["set"] = f"[[catalog/sets/{catalog_set.id}]]"
    return fields


def _block(title: str, lines: list[str], manifest_name: str) -> str:
    return "\n".join(
        [
            _START,
            f"# {_text(title)}",
            "",
            *lines,
            f"[File manifest](../manifests/{manifest_name})",
            _END,
        ]
    )


def valid_mmf_link(value: object) -> bool:
    """Return whether this is an HTTPS link on the MyMiniFactory host."""
    return isinstance(value, str) and bool(
        re.fullmatch(r"https://(?:www\.)?myminifactory\.com/[A-Za-z0-9/%_.~?&=+-]+", value)
    )


def _review_header(meta: dict, folder_uri: str) -> list[str]:
    lines = []
    creator = meta.get("creator")
    if isinstance(creator, str) and creator.strip():
        lines.extend([f"**Creator** \u00b7 {_text(creator)}", ""])
    tags = meta.get("tags", [])
    if isinstance(tags, list):
        visible = " ".join(
            f"#{tag}" for tag in tags if isinstance(tag, str) and _TAG.fullmatch(tag)
        )
        if visible:
            lines.extend([visible, ""])
    links = [f"[Open files](<{folder_uri}>)"]
    if valid_mmf_link(meta.get("mmf")):
        links.append(f"[MyMiniFactory](<{meta['mmf']}>)")
    lines.extend([" \u00b7 ".join(links), ""])
    return lines


def _item_summary(item: CatalogItem, catalog_set: CatalogSet | None) -> list[str]:
    lines: list[str] = []
    if item.description:
        lines.extend([_text(item.description), ""])
    item_preview = _preview_lines(item.preview)
    if item_preview:
        lines.extend([*item_preview, ""])
    if catalog_set:
        lines.extend([f"Set: [{_text(catalog_set.title)}](../sets/{catalog_set.id}.md)", ""])
    builds = [
        b
        for b in item.configurations
        if not b.pose and (b.pieces or (b.name != "Default" and not b.name.startswith("Pose ")))
    ]
    if builds:
        lines.extend(["## Builds", ""])
        for build in builds:
            count = build.part_count
            detail = (
                "parts unknown" if count is None else f"{count} part" + ("" if count == 1 else "s")
            )
            if build.pieces:
                suffix = f" \u2014 {detail}" if count is not None else ""
                lines.extend([f"### {_text(build.name)}{suffix}", "", *build.pieces, ""])
                continue
            lines.append(f"- {_text(build.name)} — {detail}")
        lines.append("")
    if item.poses:
        lines.extend(["## Poses", ""])
        for pose in item.poses:
            if pose.pieces:
                lines.extend(
                    [
                        f"### {_text(pose.name)}",
                        "",
                        *_preview_lines(pose.preview),
                        "",
                        *pose.pieces,
                        "",
                    ]
                )
                continue
            description = f": {_text(pose.description)}" if pose.description else ""
            lines.append(f"- {_text(pose.name)}{description}")
            lines.extend(f"  {line}" for line in _preview_lines(pose.preview))
        lines.append("")
    return lines


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _yaml(metadata: dict) -> str:
    post = frontmatter.Post("")
    post.metadata = metadata
    return frontmatter.dumps(post).rstrip("\n")


def _is_size(tag: object) -> bool:
    return isinstance(tag, str) and tag.casefold().removeprefix("#").startswith("size/")


def _merge_metadata(current: dict, previous: dict, generated: dict, path: Path) -> dict:
    old = previous["metadata"]
    new = generated["metadata"]
    locked = set(previous.get("manual_fields", []))
    merged = current.copy()
    for key in old.keys() | new.keys():
        if key in locked:
            continue
        prior = old.get(key, _MISSING)
        value = current.get(key, _MISSING)
        updated = new.get(key, _MISSING)
        if key == "tags" and isinstance(value, list):
            previous_tags = previous.get("note_tags", old.get(key, []))
            added = [tag for tag in value if tag not in previous_tags]
            removed = [tag for tag in previous_tags if tag not in value]
            user_added = [
                tag for tag in previous.get("manual_tags_added", []) if tag not in removed
            ]
            user_added.extend(tag for tag in added if tag not in user_added)
            user_removed = [
                tag for tag in previous.get("manual_tags_removed", []) if tag not in added
            ]
            user_removed.extend(tag for tag in removed if tag not in user_removed)
            sizes = {tag.casefold().removeprefix("#") for tag in user_added if _is_size(tag)}
            if len(sizes) > 1:
                raise ValueError(
                    f"Conflicting manual size tags in {path.name}. Keep one size and rerun."
                )
            wanted = [
                tag
                for tag in new.get(key, [])
                if tag not in user_removed and not (sizes and _is_size(tag))
            ] + user_added
            merged[key] = [tag for tag in value if tag in wanted]
            merged[key].extend(tag for tag in wanted if tag not in merged[key])
            for field, tags in (
                ("manual_tags_added", user_added),
                ("manual_tags_removed", user_removed),
                ("note_tags", merged[key]),
            ):
                # An unchanged generated list does not need a separate snapshot.
                default = new.get(key, []) if field == "note_tags" else []
                if tags != default:
                    generated[field] = tags
        elif value == prior:
            if updated is _MISSING:
                merged.pop(key, None)
            else:
                merged[key] = updated
        else:
            locked.add(key)
    if locked:
        generated["manual_fields"] = sorted(locked)
    return merged


def _merge_note(
    path: Path,
    original: bytes | None,
    previous: dict | None,
    generated: dict,
    block: str,
    folder_uri: str | None = None,
) -> str:
    meta = generated["metadata"]
    if original is None:
        return f"{_yaml(meta)}\n\n{block}\n"
    if previous is None:
        raise ValueError(f"Refusing to overwrite unmanaged catalog note: {path}")
    # Keep unrelated prose bytes and existing YAML formatting when fields do not change.
    text = original.decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    normalized = text.removeprefix(bom).replace("\r\n", "\n")
    header = _YAML.match(normalized)
    if header is None:
        return text
    current = frontmatter.loads(header[0]).metadata
    new_meta = _merge_metadata(current, previous, generated, path)
    if folder_uri and new_meta != meta:
        original_header = "\n".join(_review_header(meta, folder_uri))
        effective_header = "\n".join(_review_header(new_meta, folder_uri))
        block = block.replace(original_header, effective_header, 1)
        generated["block_sha256"] = _digest(block)
    body = normalized[header.end() :]
    matches = list(_BLOCK.finditer(body))
    if (
        not previous.get("manual_block", False)
        and len(matches) == 1
        and _digest(matches[0][0]) == previous["block_sha256"]
    ):
        match = matches[0]
        body = body[: match.start()] + block + body[match.end() :]
    else:
        generated["manual_block"] = True
    result = (header[0] if new_meta == current else _yaml(new_meta)) + body
    return text if result == normalized else bom + result.replace("\n", newline)


def _check_output_path(path: Path, root: Path) -> None:
    # Refuse aliases inside the catalog tree, including Windows junctions.
    while path != root:
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"Refusing aliased catalog output: {path}")
        path = path.parent


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.close()
            if path.suffix.lower() == ".md":
                # A save can claim the name between displacement and publication.
                if os.name == "nt":
                    temporary.rename(path)
                else:
                    path.hardlink_to(temporary)
            else:
                temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def _publish_note(path: Path, payload: bytes, before: bytes | None, root: Path) -> None:
    """Keep the displaced file, including writes via still-open editor handles."""
    _check_output_path(path, root)
    conflict = f"Catalog note changed during publication. Review {path} and retry."
    backup = None
    if before is not None:
        recovery = root / "catalog" / "recovery"
        _check_output_path(recovery, root)
        recovery.mkdir(exist_ok=True)
        if not path.is_file() or path.read_bytes() != before:
            raise ValueError(conflict)
        backup = Path(mkdtemp(dir=recovery)) / (path.stem + ".bak")
        path.rename(backup)
    try:
        if backup is not None and backup.read_bytes() != before:
            raise ValueError(conflict)
        _atomic_write(path, payload)
    except (OSError, ValueError) as exc:
        if backup is not None:
            if not path.exists() and not path.is_symlink():
                _atomic_write(path, backup.read_bytes())
            raise ValueError(f"{conflict} Previous file saved at {backup}.") from exc
        if not isinstance(exc, FileExistsError):
            raise
        raise ValueError(conflict) from exc


def item_filenames(vault_root: Path) -> dict[str, str]:
    """Find renamed item notes by their stable frontmatter IDs."""
    directory = vault_root / "catalog" / "items"
    _check_output_path(directory, vault_root)
    names: dict[str, str] = {}
    if not directory.exists():
        return names
    for note in directory.iterdir():
        if note.suffix.lower() != ".md":
            continue
        _check_output_path(note, vault_root)
        if not note.is_file():
            continue
        header = _YAML.match(note.read_text(encoding="utf-8-sig"))
        if header is None:
            continue
        metadata = frontmatter.loads(header[0]).metadata
        identity = metadata.get("id")
        if metadata.get("kind") != "item":
            continue
        if not isinstance(identity, str) or not _ID.fullmatch(identity):
            raise ValueError(f"Invalid item ID in {note}")
        if identity in names:
            raise ValueError(f"Duplicate item ID {identity} in {names[identity]} and {note.name}")
        names[identity] = note.name
    return names


def _available_filename(title: str, occupied: set[str]) -> str:
    stem = re.sub(r'[<>:"/\\|?*#\[\]^\x00-\x1f]', " ", title)
    stem = " ".join(stem.split())[:60].strip(" .") or "Item"
    if _RESERVED.fullmatch(stem.split(".")[0].rstrip().casefold()):
        stem = "_" + stem
    name = f"{stem}.md"
    number = 2
    while name.casefold() in occupied:
        name = f"{stem} ({number}).md"
        number += 1
    return name


def write_catalog(
    vault_root: Path,
    *,
    items: Iterable[CatalogItem],
    sets: Iterable[CatalogSet] = (),
    named_items: bool = False,
    dry_run: bool = False,
) -> list[Path]:
    """Reconcile current records and return only paths that changed (or would).

    Items retain their filenames across renames within catalog/items. Existing user-added fields, links, and tags
    survive. An unchanged generated field or body block is refreshed; an edited
    field or block stays with the user. Full manifests always reflect the input.
    The method never prunes notes or writes outside the reserved catalog tree.
    """
    root = Path(vault_root)
    catalog = root / "catalog"
    by_item: dict[str, CatalogItem] = {}
    by_set: dict[str, CatalogSet] = {}
    members: dict[str, list[CatalogItem]] = defaultdict(list)
    for record_set in sets:
        _check_id(record_set.id)
        if record_set.id in by_set:
            raise ValueError(f"Duplicate catalog set id: {record_set.id}")
        by_set[record_set.id] = record_set
    for item in items:
        _check_id(item.id)
        if item.id in by_item:
            raise ValueError(f"Duplicate catalog item id: {item.id}")
        by_item[item.id] = item
        if item.set_id is not None:
            if item.set_id not in by_set:
                raise ValueError(f"Unknown set id for {item.id}: {item.set_id}")
            members[item.set_id].append(item)
    filenames = item_filenames(root)
    directory = catalog / "items"
    occupied = {p.name.casefold() for p in directory.iterdir()} if directory.exists() else set()
    for identity in sorted(by_item):
        if identity in filenames:
            continue
        if named_items:
            filename = _available_filename(by_item[identity].title, occupied)
        else:
            filename = f"{identity}.md"
            if filename.casefold() in occupied:
                raise ValueError(f"Refusing to overwrite unmanaged note: {filename}")
        filenames[identity] = filename
        occupied.add(filename.casefold())
    changes: dict[Path, bytes] = {}
    originals: dict[Path, bytes | None] = {}
    pending_updates: dict[Path, tuple[Path, bytes]] = {}
    initial: dict[Path, Path] = {}

    def schedule(
        record: CatalogItem | CatalogSet, kind: str, extra: dict, lines: list[str]
    ) -> None:
        manifest_name = f"{kind}-{record.id}.json"
        manifest = catalog / "manifests" / manifest_name
        filename = filenames[record.id] if kind == "item" else f"{record.id}.md"
        note = catalog / f"{kind}s" / filename
        for path in (manifest, note):
            _check_output_path(path, root)
            originals[path] = path.read_bytes() if path.exists() else None
        before = originals[note]
        metadata = {
            "id": record.id,
            "kind": kind,
            "title": record.title,
            "manifest": f"[[catalog/manifests/{manifest_name}]]",
            **extra,
        }
        if record.creator_link:
            metadata["creator"] = record.creator_link
        folder_uri = record.folder_uri if isinstance(record, CatalogItem) else None
        if folder_uri:
            lines = _review_header(metadata, folder_uri) + lines
        block = _block(record.title, lines, manifest_name)
        previous = None
        saved_manifest = originals[manifest]
        if saved_manifest is not None:
            prior = json.loads(saved_manifest)
            if prior["schema_version"] != 1 or prior["id"] != record.id or prior["kind"] != kind:
                raise ValueError(f"Unexpected catalog manifest schema or identity: {manifest}")
            if kind == "item" and before is None:
                prior_path = prior.get("note_path", f"catalog/items/{record.id}.md")
                _check_relative_path(prior_path)
                old_note = root / prior_path
                if old_note.parent != directory or old_note.exists():
                    raise ValueError(
                        f"Cannot confirm item identity for {prior_path}. Restore its id and kind before retrying."
                    )
            previous = prior["generated"]
            if "pending_note" in prior:
                if before is None:
                    raise ValueError(
                        f"Interrupted update. Check catalog/recovery before restoring {note}."
                    )
                pending = prior["pending_note"]
                actual = hashlib.sha256(before).hexdigest()
                if actual == pending["before"]:
                    previous = pending["previous_generated"]
                elif actual != pending["after"]:
                    raise ValueError(
                        f"Note changed during an interrupted catalog update. Review {note} and {manifest}."
                    )
        detail: dict = {
            "schema_version": 1,
            "kind": kind,
            **asdict(record),
            "note_path": note.relative_to(root).as_posix(),
            "generated": {"metadata": metadata, "block_sha256": _digest(block)},
        }
        # Display links are mount-specific. Keep relative file evidence canonical.
        if kind == "item":
            detail.pop("folder_uri")
            for part in [*detail["configurations"], *detail["poses"]]:
                part.pop("pieces")
                if part.get("pose") is None:
                    part.pop("pose", None)
        if kind == "set":
            detail["item_ids"] = [item.id for item in members[record.id]]
        note_data = _merge_note(
            note, before, previous, detail["generated"], block, folder_uri
        ).encode("utf-8")
        manifest_data = (
            json.dumps(detail, allow_nan=False, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
        # A first note needs its ownership record on disk before it becomes visible.
        outputs = [(note, note_data), (manifest, manifest_data)]
        if previous is None:
            outputs.reverse()
            initial[note] = manifest
        for path, payload in outputs:
            if originals[path] != payload:
                changes[path] = payload
        if previous is not None and before is not None and note in changes and manifest in changes:
            # Record both baselines before replacing an existing note. A retry can
            # then distinguish the old/new generated content from a human edit.
            pending_detail = {
                **detail,
                "pending_note": {
                    "before": hashlib.sha256(before).hexdigest(),
                    "after": hashlib.sha256(note_data).hexdigest(),
                    "previous_generated": previous,
                },
            }
            pending_updates[note] = (
                manifest,
                json.dumps(pending_detail, ensure_ascii=False).encode("utf-8"),
            )

    for item in sorted(by_item.values(), key=lambda item: item.id):
        catalog_set = by_set.get(item.set_id) if item.set_id is not None else None
        schedule(item, "item", _item_metadata(item, catalog_set), _item_summary(item, catalog_set))
    for record_set in sorted(by_set.values(), key=lambda record: record.id):
        members[record_set.id].sort(key=lambda item: (item.title.casefold(), item.id))
        lines = _preview_lines(record_set.preview)
        if lines and record_set.original:
            _preview_lines(record_set.original)
            lines[-1] = f"[Full-size lineup](<{record_set.original}>)"
        if lines:
            lines.append("")
        for item in members[record_set.id]:
            lines.append(f"- [{_text(item.title)}](../items/{quote(filenames[item.id])})")
            if not record_set.preview:
                lines.extend(f"  {line}" for line in _preview_lines(member_preview(item)))
        if lines:
            lines.append("")
        schedule(record_set, "set", {}, lines)
    if not dry_run:
        for path, payload in changes.items():
            if path in pending_updates:
                manifest, recovery = pending_updates[path]
                _atomic_write(manifest, recovery)
            if path.suffix.lower() != ".md":
                _atomic_write(path, payload)
                continue
            try:
                _publish_note(path, payload, originals[path], root)
            except (ValueError, OSError):
                if path in initial:
                    manifest = initial[path]
                    if manifest.read_bytes() == changes[manifest]:
                        manifest.unlink()
                if path in pending_updates:
                    manifest, recovery = pending_updates[path]
                    prior_bytes = originals[manifest]
                    if prior_bytes is not None and manifest.read_bytes() == recovery:
                        _atomic_write(manifest, prior_bytes)
                raise
    return list(changes)
