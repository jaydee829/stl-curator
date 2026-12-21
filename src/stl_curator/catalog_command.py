"""Glue for the opt-in catalog. Legacy ingest and its cache are not used."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections.abc import Iterable
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from stl_curator.catalog_art import group_art
from stl_curator.catalog_decisions import apply_decisions, review_report
from stl_curator.catalog_inventory import (
    DEFAULT_STORE_ID,
    INVENTORY_VERSION,
    build_catalog_inventory,
)
from stl_curator.catalog_notes import (
    CatalogBuild,
    CatalogFile,
    CatalogItem,
    CatalogPose,
    CatalogSet,
    _publish_note,
    _text,
    item_filenames,
    member_preview,
    write_catalog,
)
from stl_curator.catalog_previews import PreviewCandidate, select_previews, stage_preview


def _ordinary_chain(path: Path) -> None:
    """Reject junctions and symlinks even on existing path prefixes."""
    for p in (*reversed(path.parents), path):
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError(f"Cannot use a linked or reparse-point catalog path: {p}")


def _write_report(path: Path, data: str, *, replace: bool) -> None:
    _ordinary_chain(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not replace:
        try:
            with path.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(data)
        except FileExistsError:
            return  # Don't replace the private vault's existing landing note.
        return
    if path.is_file() and path.read_bytes() == data.encode("utf-8"):
        return
    temp = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, mode="w", encoding="utf-8", newline="\n", delete=False
        ) as fd:
            temp = Path(fd.name)
            fd.write(data)
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


_REVIEW_BLOCK = re.compile(
    r"(?ms)^<!-- catalog:review ([a-f0-9]{64}) -->\n(.*?)^<!-- /catalog:review -->$"
)


def _write_review(path: Path, content: str) -> None:
    _ordinary_chain(path.absolute())
    original = path.read_bytes() if path.exists() else None
    prior = (original or b"").decode("utf-8").replace("\r\n", "\n")
    digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
    block = f"<!-- catalog:review {digest} -->\n{content}<!-- /catalog:review -->"
    for match in _REVIEW_BLOCK.finditer(prior):
        if hashlib.sha256(match[2].encode("utf-8")).hexdigest() == match[1]:
            updated = prior[: match.start()] + block + prior[match.end() :]
            break
    else:
        # Keep feedback even inside an annotated older report.
        updated = block + "\n\n" + prior
    if updated != prior:
        _publish_note(path, updated.encode("utf-8"), original, path.parent.parent)


_ITEM_SIZE = re.compile(r"\((tiny|small|medium|large|huge|gigantic)\)", re.IGNORECASE)


def _size_tags(title: str) -> tuple[str, ...]:
    """Only use a single explicit parenthesized suffix on the item title."""
    stripped = title.rstrip()
    matches = list(_ITEM_SIZE.finditer(stripped))
    if len(matches) != 1 or matches[0].end() != len(stripped):
        return ()
    return (f"size/{matches[0][1].lower()}",)


def _ranked_candidates(item: dict) -> list[PreviewCandidate]:
    paths = [
        PreviewCandidate(f["path"], "item", item_id=item["id"])
        for f in item.get("sidecars", ())
        if f.get("preview_role") == "item"
    ]
    paths.extend(
        PreviewCandidate(f["path"], "pose", item_id=item["id"], pose_id=choice["id"])
        for choice in item["choices"]
        if choice.get("pose")
        for f in choice.get("sidecars", ())
        if f.get("preview_role") == "pose"
    )
    return paths


def _item_record(
    row: dict, source_root: Path, vault: Path, cache: Path | None
) -> tuple[CatalogItem, int]:
    files = {}
    pose_rows: dict[str, list[dict]] = {}
    for choice in row["choices"]:
        if choice.get("pose"):
            pose_rows.setdefault(choice["pose"], []).append(choice)
    reviewed = "decision_key" in row
    source_root = source_root.absolute()
    builds = []
    for choice in row["choices"]:
        pieces = []
        for part in choice["parts"]:
            links = []
            for f in part["files"]:
                if f["kind"] not in {"mesh", "slicer_project"}:
                    continue
                support = f.get("support")
                if reviewed:
                    label = f["format"].upper()
                    if support in {"supported", "unsupported"}:
                        label += f" ({support})"
                    links.append(f"[{label}](<{(source_root / f['path']).as_uri()}>)")
                files[f["path"]] = CatalogFile(
                    f["path"],
                    format=f.get("format"),
                    support=support if support in {"supported", "unsupported"} else None,
                    facts={"part_id": part["id"], "choice_id": choice["id"]},
                )
            if links:
                pieces.append(f"- **{_text(part['title'])}** · " + " · ".join(links))
        builds.append(
            CatalogBuild(
                choice["title"],
                choice.get("part_count"),
                tuple(pieces),
                choice.get("pose") if reviewed else None,
            )
        )
    previews = None
    if cache:
        previews = select_previews(
            row["id"],
            [p["id"] for choices in pose_rows.values() for p in choices],
            _ranked_candidates(row),
        )
    images = 0

    def preview(candidate: PreviewCandidate | None) -> str | None:
        nonlocal images
        if not candidate or cache is None:
            return None
        result = stage_preview(
            candidate,
            source_root=source_root,
            vault_root=vault,
            cache_root=cache,
            note_path=vault / "catalog" / "items" / f"{row['id']}.md",
        )
        uri = getattr(result, "uri", None)
        if uri:
            images += 1
        return uri

    cover = preview(previews.item) if previews else None
    poses = []
    for label, choices in pose_rows.items():
        candidates = {
            found.path: found
            for choice in choices
            if previews and (found := previews.poses.get(choice["id"]))
        }
        candidate = next(iter(candidates.values())) if len(candidates) == 1 else None
        pieces = next((b.pieces for b in builds if b.pose == label), ())
        poses.append(
            CatalogPose(
                label if reviewed else f"Pose {label}", preview=preview(candidate), pieces=pieces
            )
        )
    return (
        CatalogItem(
            row["id"],
            row["title"],
            tuple(files.values()),
            set_id=row.get("set_id"),
            semantic_tags=tuple(row.get("tags", [])) or _size_tags(row["title"]),
            creator_link=row.get("creator"),
            mmf_url=row.get("mmf_url"),
            folder_uri=(source_root / row["path"]).as_uri() if reviewed else None,
            poses=tuple(poses),
            configurations=tuple(builds),
            preview=cover,
        ),
        images,
    )


def _set_record(group: dict, root: Path, vault: Path, cache: Path | None) -> CatalogSet:
    candidates = [
        f["path"]
        for f in group["sidecars"]
        if f["kind"] == "image" and (f.get("preview_role") == "set" or group_art(f["path"]))
    ]
    if cache and len(candidates) == 1:
        name = candidates[0]
        result = stage_preview(
            PreviewCandidate(name, "set", set_id=group["id"]),
            source_root=root,
            vault_root=vault,
            cache_root=cache,
            note_path=vault / "catalog" / "sets" / (group["id"] + ".md"),
        )
        if result.uri:
            return CatalogSet(
                group["id"], group["title"], preview=result.uri, original=(root / name).as_uri()
            )
    return CatalogSet(group["id"], group["title"])


def run_catalog(
    store_root: Path,
    folders: Iterable[Path],
    vault: Path,
    preview_cache: Path | None,
    *,
    dry_run: bool,
    store_id: str | None = None,
    decisions: Path | None = None,
) -> dict[str, int]:
    """Build the inventory and optional vault without touching the source collection."""
    input_root = store_root.resolve()
    output = vault.resolve()
    cache = preview_cache.resolve() if preview_cache else None
    for path in (output, cache):
        if path is None:
            continue
        if path.is_relative_to(input_root):
            raise ValueError("Catalog outputs cannot be inside the source store.")
        if input_root.is_relative_to(path):
            raise ValueError("Catalog outputs cannot contain the source store.")
    if cache and (cache.is_relative_to(output) or output.is_relative_to(cache)):
        raise ValueError("The thumbnail cache and vault must be separate folders.")
    for path in (vault, preview_cache):
        if path is not None:
            _ordinary_chain(path.absolute())
    inventory_path = vault / "catalog" / "inventory.json"
    binding_path = inventory_path.with_name("store.json")
    previous_keys: set[str] = set()
    previous_sets: set[str] = set()
    for existing in (binding_path, inventory_path):
        _ordinary_chain(existing.absolute())
        if not existing.exists():
            continue
        prior = json.loads(existing.read_bytes())
        if not isinstance(prior, dict) or prior.get("schema_version") != INVENTORY_VERSION:
            raise ValueError(
                "Catalog identity version differs. Use a fresh vault or migrate the existing catalog."
            )
        prior_id = prior.get("store_id")
        if not isinstance(prior_id, str) or not prior_id or store_id not in (None, prior_id):
            raise ValueError(
                "The vault belongs to another or unidentified logical store. Use a fresh vault."
            )
        store_id = prior_id
        if existing == inventory_path:
            previous_sets = {
                g["decision_key"] for g in prior.get("sets", []) if "decision_key" in g
            }
            previous_keys = {i["decision_key"] for i in prior["items"] if "decision_key" in i}
    if previous_keys and decisions is None:
        raise ValueError("Supply --decisions to retain previous reviewed items.")
    inventory = build_catalog_inventory(
        store_root, folders, store_id=DEFAULT_STORE_ID if store_id is None else store_id
    )
    review_path = inventory_path.with_name("Review.md")
    errors = []
    if decisions is not None:
        _ordinary_chain(decisions.absolute())
        if decisions.resolve().is_relative_to(input_root) or decisions.resolve().is_relative_to(
            output / "catalog"
        ):
            raise ValueError(
                "Keep decisions outside the source store and generated catalog folder."
            )
        errors = apply_decisions(
            inventory,
            json.loads(decisions.read_bytes()),
            previous_keys,
            root=input_root,
            previous_sets=previous_sets,
        )
        if errors:
            if not dry_run:
                _write_review(review_path, review_report(inventory, errors))
            raise ValueError("Publication paused. " + errors[0])
    summary = {
        "items": len(inventory["items"]),
        "sets": len(inventory["sets"]),
        "needs_review": len(inventory["review"]),
        "image_embeds": 0,
    }
    if dry_run:
        return summary
    binding = {"schema_version": INVENTORY_VERSION, "store_id": inventory["store_id"]}
    _write_report(binding_path, json.dumps(binding) + "\n", replace=False)
    if json.loads(binding_path.read_bytes()) != binding:
        raise ValueError("The vault's logical store changed. Use a fresh vault.")
    records = [_item_record(i, store_root, vault, preview_cache) for i in inventory["items"]]
    sets = [_set_record(s, input_root, vault, preview_cache) for s in inventory["sets"]]
    write_catalog(
        vault,
        items=[item for item, _ in records],
        named_items=True,
        sets=sets,
    )
    _write_report(inventory_path, json.dumps(inventory, indent=2) + "\n", replace=True)

    report = review_report(inventory, errors)
    filenames = item_filenames(vault)
    former = [
        old
        for row in inventory["items"]
        for old in row.get("replace_items", [])
        if old in filenames
    ]
    if former:
        report += "\n## Previous item notes\n\n" + "".join(
            f"- [Prior note {i}](items/{quote(filenames[old])})\n"
            for i, old in enumerate(former, 1)
        )
    _write_review(review_path, report)

    def entry(record: dict, folder: str) -> str:
        title = re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", " ".join(record["title"].split()))
        filename = filenames[record["id"]] if folder == "items" else f"{record['id']}.md"
        return f"- [{title}]({folder}/{quote(filename)})"

    index = ["# Browse the catalog", "", "## Sets", ""]
    index += [entry(row, "sets") for row in inventory["sets"]] or ["No sets in this batch."]
    index += ["", "## Standalone items", ""]
    index += [entry(row, "items") for row in inventory["items"] if not row.get("set_id")] or [
        "No standalone items in this batch."
    ]
    index += [
        "",
        f"Items: {summary['items']} · Needs review: {summary['needs_review']}",
        "",
        "[Review by folder](Review.md)",
        "",
        "[Full inventory and unresolved groups](inventory.json)",
        "",
    ]
    if (vault / "catalog" / "History.md").is_file():
        index.extend(["[Reviewed history](History.md)", ""])
    _write_report(vault / "catalog" / "Index.md", "\n".join(index), replace=True)
    _write_report(
        vault / "Start Here.md",
        "# STL Catalog\n\n[Browse the catalog](catalog/Index.md). "
        "This is a file index, not a record of ownership or print status.\n",
        replace=False,
    )
    covered = {s.id for s in sets if s.preview}
    summary["image_embeds"] = (
        sum(count for _, count in records)
        + len(covered)
        + sum(
            1
            for item, _ in records
            if item.set_id and item.set_id not in covered and member_preview(item)
        )
    )
    return summary
