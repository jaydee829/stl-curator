"""Compare public gallery filenames with reviewed source folders, without inferring ownership."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from typing import Annotated

import typer
from yaml import YAMLError

from stl_curator.catalog_command import _ordinary_chain
from stl_curator.creators import canonical_creator
from stl_curator.mmf import ListingIndex, _object_id, listing_index


def _tokens(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", text.casefold()))


def _folders(note: dict) -> list[str]:
    many = note.get("source_folders", [])
    if not isinstance(many, list) or not all(isinstance(n, str) for n in many):
        return []
    single = note.get("source_folder")
    return list(dict.fromkeys(many + ([single] if isinstance(single, str) else [])))


def _creator(note: dict) -> tuple[str, ...]:
    value = note.get("creator")
    return _tokens(canonical_creator(value)) if isinstance(value, str) else ()


def _targets(vault: Path, index: ListingIndex) -> dict[Path, list[str]]:
    targets = {}
    aliases = defaultdict(list)
    for page in vault.rglob("*.md"):
        parts = page.relative_to(vault).with_suffix("").parts
        for start in range(len(parts)):
            aliases["/".join(parts[start:]).casefold()].append(page)
    members = defaultdict(list)
    for path, note in index.notes.items():
        rel = path.relative_to(vault).as_posix()
        if rel.startswith(("Models/", "catalog/items/")):
            targets[path] = _folders(note)
            link = note.get("set")
            if isinstance(link, str) and (m := re.fullmatch(r"\[\[([^\[\]|]+)\]\]", link)):
                for page in aliases[m[1].casefold()]:
                    members[page].append(path if len(aliases[m[1].casefold()]) == 1 else None)
    for path, note in index.notes.items():
        rel = path.relative_to(vault).as_posix()
        if not rel.startswith(("Sets/", "catalog/sets/")):
            continue
        folders = _folders(note)
        if not folders:
            children = members[path]
            if (
                children
                and None not in children
                and all(targets[p] and _creator(index.notes[p]) == _creator(note) for p in children)
            ):
                folders = list(dict.fromkeys(f for p in children for f in targets[p]))
        targets[path] = folders
    return targets


def _signature(folders: list[str]) -> set[tuple[str, ...]]:
    result = set()
    numbers = set()
    for folder in folders:
        key = _tokens(PurePosixPath(folder).name)
        if len(key) < 2 or not key[0].isdecimal() or key[0] in numbers:
            return set()
        numbers.add(key[0])
        result.add(key)
    return result


def match_listings(vault: Path, rows: list[dict]) -> list[dict]:
    """Return deterministic matches and review reasons for a private batch of public evidence."""
    if not vault.is_dir() or not isinstance(rows, list):
        raise ValueError("Expected a vault directory and a JSON array of listings.")
    vault = vault.absolute()
    index = listing_index(vault)
    targets = _targets(vault, index)
    evidence = {p: _signature(folders) for p, folders in targets.items()}
    seen = set()
    report: list[dict] = []
    for row in rows:
        if (
            not isinstance(row, dict)
            or not (identity := _object_id(row.get("url")))
            or identity in seen
        ):
            raise ValueError("Provide a unique MMF object URL for each listing.")
        seen.add(identity)
        scope = row.get("scope")
        creator = row.get("creator")
        gallery = row.get("gallery", [])
        if (
            scope not in ("model", "set", "pose", "shared")
            or not isinstance(creator, str)
            or not _tokens(creator)
            or not isinstance(gallery, list)
            or not all(isinstance(f, str) for f in gallery)
        ):
            raise ValueError(f"Invalid creator, scope or gallery for {identity}")
        keys = set()
        for filename in gallery:
            image = PurePosixPath(filename)
            if image.suffix.lower() in {".jpeg", ".jpg", ".png", ".webp", ".avif"}:
                tokens = _tokens(image.stem)
                if tokens and tokens[0].isdecimal():
                    keys.add(tokens)
        # A second camera view can have a trailing -1. Require its original in the gallery.
        keys = {k for k in keys if not (len(k) > 2 and k[-1] == "1" and k[:-1] in keys)}
        numbers = {key[0] for key in keys}
        candidates = []
        complete = []
        for path, signature in evidence.items():
            meta = index.notes[path]
            if _creator(meta) != _creator(row):
                continue
            if any(k[0] in numbers for k in signature) or (
                isinstance(row.get("title"), str)
                and _tokens(index.titles[path]) == _tokens(row["title"])
            ):
                candidates.append(path)
            is_set = path.relative_to(vault).as_posix().startswith(("Sets/", "catalog/sets/"))
            if keys and keys == signature and scope == ("set" if is_set else "model"):
                complete.append(path)
        status = "review"
        paths = candidates
        reason = "No unique complete numbered gallery for this creator and scope"
        if identity in index.references:
            paths = index.references[identity]
            if len(paths) == 1:
                status = "linked"
                reason = "Existing product or pose ID"
            else:
                reason = "ID appears on multiple notes"
        elif identity in index.bundles:
            paths = index.bundles[identity]
            reason = "Shared bundle reference only"
        elif len(complete) == 1:
            paths = complete
            note = index.notes[paths[0]]
            if note.get("mmf_id") or note.get("mmf"):
                reason = "Keep existing MMF metadata"
            else:
                status = "matched"
                reason = "Creator and all numbered gallery labels match"
        report.append(
            {
                "mmf_id": identity,
                "url": row["url"].partition("?")[0],
                "scope": scope,
                "status": status,
                "reason": reason,
                "notes": sorted(p.relative_to(vault).as_posix() for p in paths),
                "gallery": gallery,
                "creator": creator,
            }
        )
    counts = Counter(row["notes"][0] for row in report if row["status"] == "matched")
    for row in report:
        if row["status"] == "matched" and counts[row["notes"][0]] > 1:
            row.update(status="review", reason="Multiple listings match this note")
    return report


def register(app: typer.Typer) -> None:
    """Expose the read-only public evidence matcher."""

    @app.command("mmf-match")
    def mmf_match(
        vault: Annotated[Path, typer.Option()], listings: Annotated[Path, typer.Option()]
    ) -> None:
        """Match public listing JSON to a vault and print JSON without editing notes."""
        try:
            _ordinary_chain(listings.absolute())
            rows = json.loads(listings.read_text(encoding="utf-8-sig"))
            typer.echo(json.dumps(match_listings(vault, rows), indent=2))
        except (OSError, ValueError, YAMLError) as exc:
            raise typer.BadParameter(str(exc)) from exc
