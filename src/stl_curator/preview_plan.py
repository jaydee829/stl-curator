"""Suggest a fallback source for reviewed model notes without embedded images."""

import json
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath
from typing import Annotated

import frontmatter
import typer

from .catalog_command import _ordinary_chain
from .catalog_inventory import _parse, _tokens
from .catalog_previews import _relative_art_path

_IMAGE = re.compile(
    r"!\[\[[^\]\n]*\.(?:png|jpe?g|avif|webp|gif|bmp|svg)(?:\|[^\]\n]*)?\]\]|!\[[^\]\n]*\]\(|<img\b",
    re.IGNORECASE,
)
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+)$", re.MULTILINE)
_ACCESSORIES = {
    "base",
    "bases",
    "stand",
    "connector",
    "connectors",
    "socket",
    "peg",
    "joint",
    "sprue",
}
_GENERIC = {
    "model",
    "lychee",
    "supported",
    "unsupported",
    "presupported",
    "stl",
    "lys",
    "pose",
    "the",
    "and",
    "set",
    "mm",
    "sup",
    "pre",
    "support",
    "mini",
    "miniature",
}


def _relative(value: object) -> PurePosixPath:
    path = _relative_art_path(value) if isinstance(value, str) else None
    if path is None or ".." in path.parts:
        raise ValueError("Invalid relative path")
    return path


def _missing_poses(body: str) -> list[str]:
    headings = list(_HEADING.finditer(body))
    missing = []
    poses_level = None
    for i, m in enumerate(headings):
        level = len(m[1])
        name = m[2].strip()
        if poses_level is not None and level <= poses_level:
            poses_level = None
        if name.casefold() == "poses":
            poses_level = level
            continue
        if re.match(
            r"pose\s+(?:(?:and|&)\s+base|pairings?|references?|index|table|guide|overview)\b",
            name,
            re.IGNORECASE,
        ):
            continue
        if not (
            (poses_level is not None and level == poses_level + 1)
            or re.match(r"pose(?:\b|\d)", name, re.IGNORECASE)
        ):
            continue
        end = next((h.start() for h in headings[i + 1 :] if len(h[1]) <= level), len(body))
        if not _IMAGE.search(body[m.end() : end]):
            missing.append(name)
    return missing


def _words(name: str) -> list[str]:
    return [t.casefold() for t in _tokens(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name))]


def _rank(path: PurePosixPath, size: int, title: str) -> tuple | None:
    ext = path.suffix.casefold()
    if (
        ext not in {".lys", ".stl", ".chitubox"}
        or not size
        or path.name.startswith("._")
        or "__MACOSX" in path.parts
    ):
        return None
    tokens = _words(path.stem)
    words = set(tokens)
    title_tokens = _words(title)
    named = any(
        w.isalpha() and len(w) > 1
        for w in (words.intersection(title_tokens)) - _GENERIC - _ACCESSORIES
    )
    accessory = any(
        token in _ACCESSORIES
        and (i == 0 or tokens[i - 1] not in {"with", "without", "no", "plus", "and"})
        for i, token in enumerate(tokens)
    )
    if ext in {".lys", ".chitubox"} and (accessory or not named):
        return None
    # Compare part labels outside the title so a model named "Severed Head" stays whole.
    parts = words.difference(title_tokens)
    if "plate" in parts and re.search(r"\b(?:print|build|printing) plate\b", " ".join(tokens)):
        return None
    # Exporters often name the assembly simply whole.stl and prefix only the parts.
    fragments = {"arm", "leg", "claw", "wing", "tail", "hand", "foot", "antler"}
    assembly = bool(parts & {"whole", "assembled", "complete"})
    fragment = not assembly and any(
        word in parts
        and word.removesuffix("s") in fragments
        and not {"with", "without", "no", "plus"}.intersection(tokens[:i])
        for i, word in enumerate(tokens)
    )
    detail = 0
    if parts & {"body", "torso"}:
        detail = 2
    elif parts & {"head", "heads"}:
        detail = 1
    elif fragment:
        detail = -1
    elif parts & {"base", "bases"} and not accessory:
        detail = 3
    support = _parse(_tokens(path.stem)).support
    # Some exports use an attached pose number and the spelling "Unsplited".
    unsplit = (
        bool(parts & {"unsplit", "unsplited", "unsplitted"})
        and "full" in parts
        and bool(
            {re.sub(r"\d+$", "", w) for w in words} & (set(title_tokens) - _GENERIC - _ACCESSORIES)
        )
    )
    if support == "unknown" and parts & {"support", "supports"}:
        support = "supported"
    if support == "unknown":
        support = _parse(_tokens(path.parent.name)).support
    return (
        not accessory,
        not fragment,
        # A project can show just the rider. Keep qualified variants below the named assembly.
        bool(
            named
            and tokens[:-1] == title_tokens
            and tokens[-1] in {"whole", "assembled", "complete"}
        ),
        named and tokens == title_tokens,
        unsplit or assembly,
        detail if named else min(detail, 0),
        ext in {".lys", ".chitubox"},
        bool(words & {"whole", "assembled", "complete"}),
        support == "unsupported",
        support != "supported",
        size,
    )


def preview_plan(vault: Path, owners: Path, inventory: Path) -> dict:
    """Return deterministic suggestions without opening the source assets."""
    raw = json.loads(owners.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, dict):
        raise TypeError("Invalid ownership map")
    mapping = {}
    for source, owner in raw.items():
        key = _relative(source)
        note = _relative(owner).as_posix().removesuffix(".md")
        if key in mapping or not note:
            raise ValueError("Invalid duplicate path or empty note")
        mapping[key] = note
    candidates = defaultdict(list)
    with inventory.open(encoding="utf-8-sig") as stream:
        for line in stream:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or type(row.get("size")) is not int or row["size"] < 0:
                raise ValueError("Invalid inventory row")
            p = _relative(row.get("path"))
            if p in mapping:
                candidates[mapping[p]].append((p, row["size"]))
    suggestions = []
    missing = []
    unresolved = []
    for note in sorted(set(mapping.values())):
        file = vault.absolute() / (note + ".md")
        _ordinary_chain(file)
        if not file.is_file():
            raise ValueError(f"Invalid mapped note {note}")
        post = frontmatter.loads(file.read_text(encoding="utf-8-sig"))
        if post.get("kind", "item") not in ("item", "model"):
            continue
        missing.extend({"note": note, "heading": h} for h in _missing_poses(post.content))
        if _IMAGE.search(post.content):
            continue
        title = str(post.get("title") or file.stem)
        ranked = [
            (rank, p.as_posix()) for p, size in candidates[note] if (rank := _rank(p, size, title))
        ]
        if not ranked:
            unresolved.append(note)
            continue
        _, source = max(ranked)
        path = PurePosixPath(source)
        suggestions.append(
            {
                "note": note,
                "source": source,
                "filename": path.name,
                "kind": {".lys": "lychee", ".stl": "stl", ".chitubox": "chitubox"}[
                    path.suffix.casefold()
                ],
            }
        )
    return {"suggestions": suggestions, "missing_pose_previews": missing, "unresolved": unresolved}


def register(app: typer.Typer) -> None:
    """Register the read-only preview planner."""

    @app.command("preview-plan")
    def command(
        vault: Annotated[Path, typer.Option(exists=True, file_okay=False)],
        owners: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
        inventory: Annotated[Path, typer.Option(exists=True, dir_okay=False)],
    ) -> None:
        """Report fallback sources and missing pose previews as JSON."""
        try:
            report = preview_plan(vault, owners, inventory)
        except (OSError, TypeError, ValueError) as error:
            raise typer.BadParameter(str(error)) from error
        typer.echo(json.dumps(report, indent=2))
