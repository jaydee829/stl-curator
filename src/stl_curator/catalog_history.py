"""Link reviewed migrations, splits and joins without rewriting original notes."""

import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

import frontmatter
import typer

from .catalog_command import _ordinary_chain
from .catalog_notes import _ID, _RESERVED, _check_relative_path, item_filenames


@dataclass(frozen=True)
class _Owner:
    identity: str
    note: Path
    group: str | None


def _load(path: Path) -> dict:
    _ordinary_chain(path)
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise TypeError(f"Expected an object in {path}")
    return data


def _owners(root: Path, store: str, *, prior: bool) -> dict[str, tuple[int, int, _Owner]]:
    catalog = root / "catalog"
    data = _load(catalog / "inventory.json")
    version = data["schema_version"]
    if type(version) is not int or not (
        (version == 1 and prior and "store_id" not in data)
        or (version == 2 and data["store_id"] == store)
    ):
        raise ValueError("Unsupported inventory or mismatched logical store.")
    names = item_filenames(root)
    memberships = {}
    groups = set()
    for group in data["sets"]:
        key = group["id"]
        if (
            not _ID.fullmatch(key)
            or _RESERVED.fullmatch(key)
            or key in groups
            or not isinstance(group["item_ids"], list)
            or not group["item_ids"]
        ):
            raise ValueError("Invalid or duplicate set.")
        groups.add(key)
        note = catalog / "sets" / f"{key}.md"
        _ordinary_chain(note)
        header = frontmatter.loads(note.read_text(encoding="utf-8-sig"))
        if header.get("kind") != "set" or header.get("id") != key:
            raise ValueError("Mismatched set note.")
        for member in group["item_ids"]:
            if member in memberships:
                raise ValueError("Multiple set assignments.")
            memberships[member] = key
    result = {}
    seen = set()
    for row in data["items"]:
        identity = row["id"]
        if (
            _RESERVED.fullmatch(identity)
            or identity in seen
            or memberships.pop(identity, None) != row["set_id"]
        ):
            raise ValueError("Duplicate identity or conflicting set membership.")
        seen.add(identity)
        owner = _Owner(identity, catalog / "items" / names[identity], row["set_id"])
        before = len(result)
        for choice in row["choices"]:
            for part in choice["parts"]:
                for file in part["files"]:
                    name = file["path"]
                    _check_relative_path(name)
                    size, stamp = file["size"], file["mtime_ns"]
                    if type(size) is not int or size < 0 or type(stamp) is not int:
                        raise ValueError("Invalid file evidence.")
                    claim = (size, stamp, owner)
                    if result.setdefault(name, claim) != claim:
                        raise ValueError("Conflicting file assignments.")
        if len(result) == before:
            raise ValueError("Item has no file evidence.")
    if memberships or not result:
        raise ValueError("Unresolved members or empty catalog.")
    return result


def _link(owner: _Owner, directory: Path, prior: Path | None = None) -> str:
    def link_to(label: str, path: Path) -> str:
        url = quote(Path(os.path.relpath(path, directory)).as_posix(), safe="/")
        text = f"[{label}]({url})"
        if prior:
            vault = quote(prior.name, safe="")
            file = quote(path.relative_to(prior).as_posix(), safe="")
            text += f" [Open in Obsidian](obsidian://open?vault={vault}&file={file})"
        return text

    link = link_to(owner.identity, owner.note)
    if owner.group:
        note = owner.note.parent.parent / "sets" / f"{owner.group}.md"
        link += " in " + link_to(owner.group, note)
    return link


def _publish(prior: Path, vault: Path, aliases: Path) -> Path:
    for root in (prior, vault):
        _ordinary_chain(root)
    if prior.is_relative_to(vault) or vault.is_relative_to(prior):
        raise ValueError("Use separate non-overlapping vaults.")
    plan = _load(aliases)
    store = plan["store_id"]
    if (
        type(plan["schema_version"]) is not int
        or plan["schema_version"] != 1
        or not isinstance(store, str)
        or not store.strip()
    ):
        raise ValueError("Expected alias schema 1 and a logical store ID.")
    old = _owners(prior, store, prior=True)
    new = _owners(vault, store, prior=False)
    edges = {}
    for name, (size, stamp, source) in old.items():
        if name not in new or new[name][:2] != (size, stamp):
            raise ValueError(f"Missing or changed evidence for {name}. Review before migrating.")
        target = new[name][2]
        edges[(source.identity, target.identity)] = (source, target)
    expected = [
        {"from": a.identity, "from_set": a.group, "to": b.identity, "to_set": b.group}
        for a, b in edges.values()
    ]
    if not isinstance(plan["aliases"], list) or sorted(
        plan["aliases"], key=lambda a: (a["from"], a["to"])
    ) != sorted(expected, key=lambda a: (a["from"], a["to"])):
        raise ValueError("Review all predecessor, successor and set IDs against the file evidence.")
    directory = vault / "catalog"
    index = directory / "Index.md"
    _ordinary_chain(index)
    if not index.is_file():
        raise ValueError("Missing current catalog index.")
    lines = [
        "# Reviewed catalog history",
        "",
        "[Current catalog](Index.md)",
        "",
        "## Review annotations and references",
        "",
        "Open the original on the left before transferring edits. Review every destination for splits and joins. No text or references have been moved.",
        "",
    ]
    successors = Counter(a for a, b in edges)
    predecessors = Counter(b for a, b in edges)
    for key in sorted(edges):
        source, target = edges[key]
        warning = "**Review split** " if successors[source.identity] > 1 else ""
        if predecessors[target.identity] > 1:
            warning += "**Review join** "
        lines.append(f"- {warning}{_link(source, directory, prior)} → {_link(target, directory)}")
    page = directory / "History.md"
    _ordinary_chain(page)
    payload = ("\n".join(lines) + "\n").encode()
    try:
        with page.open("xb") as stream:
            stream.write(payload)
    except FileExistsError:
        if page.read_bytes() != payload:
            raise ValueError("History differs. Preserve it and use a fresh destination.") from None
    return page


def catalog_history(
    prior: Annotated[Path, typer.Option()],
    vault: Annotated[Path, typer.Option()],
    aliases: Annotated[Path, typer.Option()],
) -> None:
    """Verify explicit item and set aliases and publish a private navigation page."""
    try:
        typer.echo(
            _publish(Path(os.path.abspath(prior)), Path(os.path.abspath(vault)), aliases.absolute())
        )
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
        raise typer.BadParameter(f"Cannot verify catalog history: {exc}") from exc
