"""Add private Obsidian notes from explicitly owned MyMiniFactory listings."""

import csv
import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

import frontmatter
import typer
from rapidfuzz import process, utils
from yaml import YAMLError

from stl_curator.catalog_command import _ordinary_chain
from stl_curator.catalog_notes import _available_filename, _text, _yaml

_OBJECT = re.compile(
    r"https://(?:www\.)?myminifactory\.com/object/(?:[A-Za-z0-9._~-]+-)?([1-9][0-9]{0,17})/?"
)


def _object_id(url: object) -> int | None:
    if isinstance(url, str) and (match := _OBJECT.fullmatch(url.partition("?")[0])):
        return int(match[1])
    return None


def _library(path: Path) -> dict[int, dict]:
    _ordinary_chain(path.absolute())
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            reader = csv.DictReader(stream, strict=True)
            names = reader.fieldnames or []
            if len(set(names)) != len(names):
                raise ValueError("Duplicate CSV headings.")
            rows = list(reader)
        elif path.suffix.lower() == ".json":
            rows = json.load(stream)
        else:
            raise ValueError("Use a CSV or JSON library.")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Expected a nonempty list of library records.")
    listings = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or None in row:
            raise ValueError(f"Invalid library row {index}.")
        owned = row.get("owned")
        if owned is False or owned == "false":
            continue
        if owned is not True and owned != "true":
            raise ValueError(f"Expected explicit true or false ownership in row {index}.")
        title = row.get("title")
        creator = row.get("creator", "")
        link = row.get("mmf", row.get("url"))
        if not isinstance(title, str) or not title.strip() or not isinstance(creator, str):
            raise ValueError(f"Invalid title or creator in row {index}.")
        if not isinstance(link, str) or not (identity := _object_id(link)):
            raise ValueError(f"Expected an HTTPS MyMiniFactory object URL in row {index}.")
        metadata = {
            "title": " ".join(title.split()),
            "kind": "item",
            "mmf_id": identity,
            "mmf": link.partition("?")[0],
            "status": "local-unverified",
            "tags": ["source/myminifactory", "status/local-unverified"],
        }
        if creator.strip():
            metadata["creator"] = " ".join(creator.split())
        listings.setdefault(identity, metadata)
    return listings


@dataclass
class ListingIndex:
    """Keep exact listing identities separate from references to a larger bundle."""

    references: dict[int, list[Path]] = field(default_factory=lambda: defaultdict(list))
    bundles: dict[int, list[Path]] = field(default_factory=lambda: defaultdict(list))
    titles: dict[Path, str] = field(default_factory=dict)
    notes: dict[Path, dict] = field(default_factory=dict)


def listing_index(vault: Path) -> ListingIndex:
    """Read local and remote notes without changing user-authored metadata."""
    index = ListingIndex()
    pending = [
        vault / "Models",
        vault / "catalog/items",
        vault / "MMF",
        vault / "Sets",
        vault / "catalog/sets",
    ]
    while pending:
        folder = pending.pop()
        _ordinary_chain(folder)
        if not folder.exists():
            continue
        for path in sorted(folder.iterdir()):
            _ordinary_chain(path)
            if path.is_dir():
                pending.append(path)
                continue
            if path.suffix.lower() != ".md":
                continue
            if not path.is_file():
                raise ValueError(f"Expected ordinary note at {path}")
            post = frontmatter.loads(path.read_text(encoding="utf-8-sig"))
            index.titles[path] = str(post.get("title", path.stem))
            index.notes[path] = post.metadata
            linked = _object_id(post.get("mmf"))
            value = post.get("mmf_id")
            if value is not None:
                if not re.fullmatch(r"[1-9][0-9]{0,17}", str(value)) or (
                    linked and linked != int(str(value))
                ):
                    raise ValueError(f"Check the MyMiniFactory identity in {path}")
                linked = int(str(value))
            poses = post.get("mmf_pose_ids", {})
            if not isinstance(poses, dict) or any(
                not re.fullmatch(r"[1-9][0-9]{0,17}", str(i)) for i in poses.values()
            ):
                raise ValueError(f"Check mmf_pose_ids in {path}")
            identities = {int(i) for i in poses.values()}
            if linked:
                identities.add(linked)
            for identity in identities:
                index.references[identity].append(path)
            if bundle := _object_id(post.get("mmf_bundle")):
                index.bundles[bundle].append(path)
    return index


def _import(library: Path, vault: Path, dry_run: bool) -> None:
    rows = _library(library)
    vault = vault.absolute()
    index = listing_index(vault)
    references, titles = index.references, index.titles
    folder = vault / "MMF"
    occupied = {p.name.casefold() for p in titles}
    occupied.update(p.name.casefold() for p in vault.glob("*.md"))
    planned = {}
    for identity, meta in rows.items():
        if identity in index.bundles:
            paths = ", ".join(p.relative_to(vault).as_posix() for p in index.bundles[identity])
            typer.echo(f"Bundle reference {identity} · {paths}")
        if identity in references:
            paths = ", ".join(p.relative_to(vault).as_posix() for p in references[identity])
            typer.echo(f"Already referenced {identity} · {paths}")
            continue
        title = meta["title"]
        match = process.extractOne(title, titles, processor=utils.default_process, score_cutoff=90)
        if match:
            typer.echo(f"Check similar title for {identity} · {match[2].relative_to(vault)}")
        filename = _available_filename(title, occupied)
        occupied.add(filename.casefold())
        target = folder / filename
        _ordinary_chain(target)
        body = [_yaml(meta), "", f"# {_text(title)}", ""]
        if "creator" in meta:
            body.extend([f"**Creator** · {_text(meta['creator'])}", ""])
        body.extend(
            [
                f"[Open in MyMiniFactory](<{meta['mmf']}>)",
                "",
                "No matching local object ID at import.",
                "",
            ]
        )
        planned[target] = "\n".join(body)
    if planned and not dry_run:
        folder.mkdir(parents=True, exist_ok=True)
        for target, text in planned.items():
            _ordinary_chain(target)
            with target.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(text)
    typer.echo(
        f"{'Would create' if dry_run else 'Created'} {len(planned)} of {len(rows)} owned listings."
    )


def register(app: typer.Typer) -> None:
    """Register the offline library command on the main CLI."""

    @app.command("mmf-import")
    def mmf_import(
        library: Annotated[
            Path, typer.Option("--library", help="Private CSV or JSON list of library records")
        ],
        vault: Annotated[Path, typer.Option("--vault", help="Private Obsidian vault")],
        dry_run: bool = typer.Option(
            False, "--dry-run", help="Show counts and matches without writing"
        ),
    ) -> None:
        """Create missing owned listing notes without downloading files or modifying notes."""
        try:
            _import(library, vault, dry_run)
        except (ValueError, OSError, csv.Error, YAMLError) as exc:
            raise typer.BadParameter(str(exc)) from exc
