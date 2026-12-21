"""Preview owned release notes and additive Obsidian frontmatter changes."""

import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated

import frontmatter
import typer
from yaml import YAMLError

from stl_curator.catalog_command import _ordinary_chain
from stl_curator.catalog_notes import (
    _available_filename,
    _check_relative_path,
    _preview_lines,
    _text,
    _yaml,
)
from stl_curator.mmf import _object_id, listing_index
from stl_curator.mmf_match import _creator
from stl_curator.mmf_releases import match_releases


def _read(path: Path) -> object:
    _ordinary_chain(path.absolute())
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _link(path: Path, vault: Path) -> str:
    target = path.relative_to(vault).as_posix()
    _check_relative_path(target)
    if re.search(r"[\[\]|#^<>%]", target):
        raise ValueError(f"Unsafe Obsidian link {target}")
    return f"[[{target.removesuffix('.md')}]]"


def _covers(vault: Path, artwork: Path | None, ids: set[int]) -> dict[int, str]:
    raw = _read(artwork) if artwork else {}
    if not isinstance(raw, dict):
        raise TypeError("Expected an artwork object keyed by release ID")
    covers = {}
    for key, value in raw.items():
        if key not in {str(i) for i in ids} or not isinstance(value, str):
            raise ValueError(f"Check release artwork for {key}")
        _check_relative_path(value)
        path = vault / value
        _ordinary_chain(path)
        if not path.is_file():
            raise ValueError(f"Missing artwork for {key}")
        covers[int(key)] = _preview_lines(value)[0]
    return covers


def _insert(original: bytes, values: dict) -> bytes | None:
    # Keep comments, order, BOM, line endings and the entire note body byte-for-byte.
    opening = re.match(rb"^(?:\xef\xbb\xbf)?---(\r?\n)", original)
    if not opening:
        return None
    fields = _yaml(values).splitlines()[1:-1]
    addition = opening[1].join(line.encode() for line in [*fields, ""])
    result = original[: opening.end()] + addition + original[opening.end() :]
    try:
        before = frontmatter.loads(original.decode("utf-8-sig"))
        after = frontmatter.loads(result.decode("utf-8-sig"))
    except YAMLError:
        return None
    if (
        values.keys() & before.metadata.keys()
        or after.metadata != before.metadata | values
        or before.content != after.content
    ):
        return None
    return result


def _page(row: dict, links: list[str], cover: str | None) -> str:
    meta = {
        "title": row["title"],
        "creator": row["creator"],
        "kind": "release",
        "mmf_id": row["mmf_id"],
        "mmf": row["url"],
        "owned": True,
        "tags": ["mmf/owned", "mmf/release"],
    }
    body = [
        _yaml(meta),
        "",
        f"# {_text(row['title'])}",
        "",
        f"**{_text(row['creator'])}** · [Release on MyMiniFactory](<{row['url']}>)",
        "",
    ]
    if cover:
        body.extend([cover, ""])
    if links:
        body.extend(["## Linked models", "", *sorted(links), ""])
    body.extend(
        [
            "## Creator inventory",
            "",
            "Entries may include separate poses. Local availability requires a file check.",
            "",
        ]
    )
    body.extend(f"- {_text(entry)}" for entry in row["entries"])
    return "\n".join(body) + "\n"


def _update(path: Path, old: bytes, new: bytes) -> None:
    _ordinary_chain(path)
    temp = None
    try:
        with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(new)
        temp.chmod(path.stat().st_mode)
        if path.read_bytes() != old:
            raise ValueError(f"Note changed during enrichment, rerun for {path.name}")
        os.replace(temp, path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def enrich(vault: Path, releases: Path, artwork: Path | None, apply: bool) -> None:
    """Recompute release evidence and add only compatible missing properties."""
    vault = vault.absolute()
    rows = _read(releases)
    if not isinstance(rows, list):
        raise TypeError("Expected a JSON array of releases")
    index = listing_index(vault)
    originals = {p: p.read_bytes() for p in index.notes}
    report = match_releases(vault, rows)
    owned = {r["mmf_id"]: r for r in report["releases"] if r["owned"]}
    covers = _covers(vault, artwork, set(owned))
    occupied = {p.name.casefold() for p in index.notes}
    occupied.update(p.name.casefold() for p in vault.glob("*.md"))
    pages: dict[int, Path] = {}
    links: dict[int, list[str]] = {}
    blocked: dict[int, str] = {}
    for identity, row in owned.items():
        refs = index.references.get(identity, [])
        poses = row["profile"] == "poses"
        if poses and not refs:
            blocked[identity] = "missing linked pose set"
            typer.echo(f"Review {identity} · {blocked[identity]}")
            continue
        if refs:
            page = refs[0]
            note = index.notes[page]
            primary = note.get("mmf_id") or _object_id(note.get("mmf"))
            if poses:
                compatible = (
                    note.get("kind") == "set"
                    and page.relative_to(vault).as_posix().startswith(("Sets/", "catalog/sets/"))
                    and note.get("owned", True) is True
                )
            else:
                compatible = note.get("kind") == "release" and note.get("owned") is True
            if (
                len(refs) != 1
                or not compatible
                or str(primary) != str(identity)
                or _creator(note) != _creator(row)
            ):
                blocked[identity] = "existing identity conflict"
                typer.echo(f"Review {identity} · {blocked[identity]}")
                continue
        else:
            filename = _available_filename(
                row["title"].removesuffix(" Set").replace("%", " "), occupied
            )
            occupied.add(filename.casefold())
            page = vault / "MMF" / "Releases" / filename
            _ordinary_chain(page)
        pages[identity] = page
        links[identity] = []
    changes: dict[Path, bytes] = {}
    for decision in report["decisions"]:
        name = decision["note"]
        identity = decision["mmf_release_id"]
        if decision["status"] != "matched":
            typer.echo(f"Review {name} · {decision['reason']}")
            continue
        if decision["ownership"] != "owned":
            typer.echo(f"Review {name} · release membership matched but ownership is unverified")
            continue
        if identity not in pages:
            reason = blocked.get(identity, "missing release page")
            typer.echo(f"Review {name} · release {identity} · {reason}")
            continue
        if (
            owned[identity]["profile"] == "poses"
            and decision.get("set_path") != pages[identity].relative_to(vault).as_posix()
        ):
            typer.echo(f"Review {name} · inconsistent pose set link")
            continue
        path = vault / name
        note = index.notes[path]
        fields = {
            "release": _link(pages[identity], vault),
            "mmf_release_id": identity,
            "ownership": "owned",
            "ownership_source": "release",
        }
        # Partial fields may reflect intentional deletions from a previous application.
        if (
            fields.keys() & note.keys() and any(note.get(k) != v for k, v in fields.items())
        ) or note.get("owned", True) is not True:
            typer.echo(f"Review {name} · existing release or ownership conflict")
            continue
        if "release" not in note:
            edited = _insert(originals[path], fields)
            if edited is None:
                typer.echo(f"Review {name} · preserve custom frontmatter")
                continue
            changes[path] = edited
            typer.echo(f"Link {name} · {identity}")
        links[identity].append(f"- {_link(path, vault)}")
    new = {}
    for identity, path in pages.items():
        # A pose inventory belongs to a curated set. Never repurpose its content.
        if owned[identity]["profile"] == "poses":
            continue
        body = _page(owned[identity], links[identity], covers.get(identity))
        if path in originals:
            if not originals[path].decode("utf-8-sig").replace("\r\n", "\n").startswith(body):
                typer.echo(
                    f"Review {identity} · kept existing release page {path.relative_to(vault)}"
                )
            continue
        new[path] = body
        typer.echo(f"Create {path.relative_to(vault).as_posix()} · {identity}")
    if apply:
        for path, original in originals.items():
            _ordinary_chain(path)
            if path.read_bytes() != original:
                raise ValueError(f"Note changed during enrichment, rerun for {path.name}")
        for path, body in new.items():
            _ordinary_chain(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf8", newline="\n") as stream:
                stream.write(body)
        for path, edited in changes.items():
            _update(path, originals[path], edited)
    typer.echo(
        f"{'Applied' if apply else 'Preview'} · {len(new)} releases · {len(changes)} updates"
    )


def register(app: typer.Typer) -> None:
    """Register preview-first enrichment on the main CLI."""

    @app.command("mmf-enrich")
    def mmf_enrich(
        vault: Annotated[Path, typer.Option()],
        releases: Annotated[Path, typer.Option()],
        artwork: Annotated[Path | None, typer.Option()] = None,
        apply: bool = False,
    ) -> None:
        """Preview owned release links and notes. Pass --apply to write."""
        try:
            enrich(vault, releases, artwork, apply)
        except (OSError, TypeError, ValueError, YAMLError) as exc:
            raise typer.BadParameter(str(exc)) from exc
