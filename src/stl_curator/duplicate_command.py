"""Produce separate, review-only duplicate reports without changing any notes."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Annotated

import frontmatter
import typer

from .duplicate_catalog import catalog_groups
from .duplicate_geometry import geometry_groups
from .duplicate_scan import _walk, index_records, outside, scan
from .mmf import _object_id


def _ids(value: object) -> list[int]:
    if value is None:
        return []
    values = (
        list(value.values())
        if isinstance(value, dict)
        else value
        if isinstance(value, list)
        else [value]
    )
    if any(not str(i).isdecimal() or int(str(i)) <= 0 for i in values):
        raise ValueError("Expected positive listing IDs")
    return [int(str(i)) for i in values]


def read_notes(vault: Path, owners: dict[str, str], records: list[dict]) -> dict[str, dict]:
    """Read native catalog manifests or a supplied store-path to note-key map."""
    if not vault.is_dir():
        raise ValueError("Vault must exist")
    by_note = defaultdict(set)
    for p, key in owners.items():
        by_note[key.removesuffix(".md")].add(p)
    archives = {r["path"]: [m["path"] for m in r["members"]] for r in records if "members" in r}
    notes = {}
    for path, file in _walk(vault):
        if path.startswith("catalog/manifests/") and path.endswith(".json"):
            manifest = json.loads(file.read_text(encoding="utf-8-sig"))
            if "note_path" in manifest:
                key = manifest["note_path"].removesuffix(".md")
                for entry in manifest.get("files", []):
                    p = entry["relative_path"]
                    by_note[key].add(p)
            continue
        if not path.endswith(".md") or not (
            path.startswith(
                ("MMF/", "Models/", "models/", "Sets/", "catalog/items/", "catalog/sets/")
            )
            or path[:-3] in by_note
        ):
            continue
        post = frontmatter.loads(file.read_text(encoding="utf-8-sig"))
        key = path[:-3]
        if path.startswith("models/"):
            entries = post.metadata.get("files") or []
            if not isinstance(entries, list):
                raise TypeError(f"Expected model file records in {path}")
            for entry in entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                    raise TypeError(f"Invalid model file record in {path}")
                by_note[key].add(entry["path"].replace("\\", "/"))
        kind = str(post.get("kind", "item"))
        direct = _ids(post.get("mmf_id")) + _ids(post.get("mmf_pose_ids"))
        linked = _object_id(post.get("mmf"))
        if linked:
            direct.append(linked)
        bundles = _ids(post.get("mmf_release_id")) + _ids(post.get("mmf_release_ids"))
        if bundle := _object_id(post.get("mmf_bundle")):
            bundles.append(bundle)
        if kind in ("release", "bundle", "set"):
            bundles += direct
            direct = []
        notes[key] = {
            "title": str(post.get("title") or file.stem),
            "creator": str(post.get("creator") or ""),
            "kind": kind,
            "mmf_ids": sorted(set(direct)),
            "release_ids": sorted(set(bundles)),
        }
        packages = post.get("archives") or []
        if not isinstance(packages, list):
            raise TypeError(f"Expected an archive list in {path}")
        for z in packages:
            by_note[key].update(archives.get(z) or [z])
    missing = set(by_note) - set(notes)
    if missing:
        raise ValueError(f"Missing catalog notes: {sorted(missing)[:5]}")
    for key, note in notes.items():
        note["files"] = sorted(by_note[key])
    return notes


def build_report(records: list[dict], notes: dict[str, dict]) -> dict:
    """Return SHA-256 matches, non-identical shape leads, and catalog candidates."""
    hashes, signatures, errors = index_records(records)
    sizes = {
        r["path"]: r["size"]
        for rec in records
        for r in (rec, *rec.get("members", ()))
        if "size" in r
    }
    by_hash = defaultdict(list)
    for path, h in sorted(hashes.items()):
        by_hash[h].append(path)
    exact = [
        {"sha256": h, "paths": ps, "bytes": sizes[ps[0]]}
        for h, ps in by_hash.items()
        if len(ps) > 1
    ]
    shapes = geometry_groups(signatures)
    similar = [r for r in shapes if len({hashes[p] for p in r["paths"]}) > 1]
    candidates = catalog_groups(notes, hashes, shapes)
    unmapped = sorted(
        {p for n in notes.values() for p in n["files"] if p not in hashes and p not in errors}
    )
    return {
        "version": 1,
        "review_only": True,
        "files": len(records),
        "members": sum(len(r.get("members", ())) for r in records),
        "hashed": len(hashes),
        "meshes": len(signatures),
        "notes": len(notes),
        "exact": exact,
        "geometry": similar,
        "catalog": candidates,
        "errors": errors,
        "unmapped": unmapped,
    }


def write_report(output: Path, report: dict) -> None:
    """Write a new self-contained results directory, never replace earlier reviews."""
    output.mkdir(exist_ok=False, parents=True)
    (output / "duplicates.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False), encoding="utf8"
    )
    counts = Counter(r["type"] for r in report["catalog"])
    lines = [
        "# Duplicate review",
        f"{report['files']:,} files and {report['members']:,} archive members inspected. {report['hashed']:,} hashes, {report['meshes']:,} mesh descriptors and {report['notes']:,} catalog notes.",
        f"**{len(report['exact']):,}** exact groups · **{len(report['geometry']):,}** shape groups with differing bytes · **{len(report['catalog']):,}** catalog candidates.",
        "Review each pair before consolidation. Shape descriptors can match reflections and different models. A shared asset or bundle alone does not establish identical items.",
        f"See duplicates.json for paths, source IDs, {len(report['errors'])} diagnostics and {len(report['unmapped'])} unmatched catalog paths.",
        "## Catalog candidates",
    ]
    for kind, count in sorted(counts.items()):
        lines.append(f"### {kind.replace('_', ' ').title()} ({count})")
        for group in report["catalog"]:
            if group["type"] == kind:
                lines.append(" · ".join(group["notes"]) + " — " + " ".join(group["evidence"]))
    if "support_geometry" in report:
        lines.extend(
            [
                "## Supported variants",
                "Compare each file pair separately. Extra surfaces can be supports or different parts. Keep both files.",
            ]
        )
        for row in report["support_geometry"]:
            label = row["status"].title()
            if "matched" in row:
                label += f" ({row['matched']:,} of {row['tested']:,} tested triangles)"
            lines.append(label + " — " + " · ".join(row["paths"]))
    (output / "Review.md").write_text("\n\n".join(lines) + "\n", encoding="utf8")


def register(app: typer.Typer) -> None:
    """Register the duplicate review command."""

    @app.command("duplicates")
    def duplicates(
        store_root: Annotated[Path, typer.Option("--store-root")],
        vault: Annotated[Path, typer.Option("--vault")],
        cache: Annotated[Path, typer.Option("--cache")],
        output: Annotated[Path, typer.Option("--output")],
        owners: Annotated[Path | None, typer.Option("--owners")] = None,
        workers: int = 1,
        refresh: bool = False,
        support_aware: bool = False,
    ) -> None:
        """Review duplicate files, geometric similarity and catalog overlap."""
        try:
            for path in (cache, output):
                outside(store_root, path)
                outside(vault, path)
            if output.exists() or cache.resolve().is_relative_to(output.resolve()):
                raise ValueError("Select a fresh output directory separate from the cache")
            mapping = json.loads(owners.read_text(encoding="utf-8-sig")) if owners else {}
            records = scan(store_root, cache, workers, refresh=refresh)
            notes = read_notes(vault, mapping, records)
            report = build_report(records, notes)
            if support_aware:
                from .support_geometry import support_reviews

                report["support_geometry"] = support_reviews(store_root, notes)
            write_report(output, report)
            typer.echo(f"Review {output / 'Review.md'}")
        except (OSError, ValueError, TypeError) as exc:
            raise typer.BadParameter(str(exc)) from exc
