"""Read-only variant planning from the catalog's file ownership map."""

import json
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath

import typer

from .creators import non_miniature


def _stem(stem: str) -> tuple[str, str]:
    label = re.sub(r"[\s_-]+", " ", stem.casefold()).strip()
    label = re.sub(r" (?:stl|(?:pre ?|un)?supported)$", "", label)
    value = re.sub(r"^(?:resin|fdm) ", "", label)
    value = re.sub(r" \d+(?:\.\d+)?(?:%| ?percent| scale)$", "", value)
    value = re.sub(r"(\d+mm)\d+d$", r"\1", value)
    tree = re.fullmatch(r"tree *(\d*) *(?:top|bottom) *(\d+x\d+)?", value)
    if tree:
        value = " ".join(filter(None, ("tree", *tree.groups())))
    else:
        value = re.sub(
            r" (?:final|based|baseless|(?:no ?|without |simple |with (?:thicker )?)?base|head|top|bottom)$",
            "",
            value,
        )
    return value, label


def family_report(owners: dict[str, str]) -> dict:
    """Suggest same-folder variants without combining files or assigning credits.

    A note spanning several unrelated stems cannot safely enter a family as
    a unit. Preserve folder case and the exact path-to-note mapping for review.
    """
    exempt = set(owners.values())
    families: dict[tuple[str, str], dict[str, str]] = defaultdict(dict)
    membership: dict[str, set[tuple[str, str]]] = defaultdict(set)
    labels: dict[tuple[str, str], set[str]] = defaultdict(set)
    for raw, note in sorted(owners.items()):
        path = PurePosixPath(raw.replace("\\", "/"))
        if path.is_absolute() or PureWindowsPath(raw).drive or ".." in path.parts or not path.name:
            raise ValueError("Expected a relative store path")
        if not non_miniature(raw):
            exempt.discard(note)
        if path.suffix.casefold() not in {".stl", ".obj", ".3mf", ".lys", ".chitubox"}:
            continue
        stem, label = _stem(path.stem)
        key = (str(path.parent), stem)
        membership[note].add(key)
        families[key][raw] = note
        labels[key].add(label)
    rows = []
    for key, files in sorted(families.items()):
        notes = set(files.values())
        if len(notes) < 2 or len(labels[key]) < 2 or any(len(membership[n]) != 1 for n in notes):
            continue
        folder, stem = key
        if not any(t.isalpha() for t in stem):
            continue
        rows.append({"folder": folder, "stem": stem, "files": files, "review_only": True})
    return {"exempt": sorted(exempt), "families": rows}


def family_review(owners: Path) -> None:
    """Print related model candidates and research exemptions from file-notes.json."""
    try:
        data = json.loads(owners.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or not all(
            path.strip() and isinstance(note, str) and note.strip() for path, note in data.items()
        ):
            raise ValueError("Expected a mapping from relative paths to note IDs")
        typer.echo(json.dumps(family_report(data), indent=2))
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
