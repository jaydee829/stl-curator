"""Suggest related accessory notes from a full-store file-to-note map."""

import json
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath

import typer

_PACK = re.compile(
    r"\b(?:bits?|standalone|interchangeable (?:hands?|weapons?)|hands? and weapons?|weapons? (?:and )?hands?)\b"
)
_SIDE = {"left": "L", "l": "L", "right": "R", "r": "R"}
_GENERIC = {
    "open",
    "empty",
    "closed",
    "hand",
    "hands",
    "fist",
    "weapon",
    "weapons",
    "sword",
    "spear",
    "shield",
    "bow",
    "arrow",
    "axe",
    "dagger",
    "greatsword",
    "hammer",
    "staff",
    "left",
    "right",
    "male",
    "female",
    "small",
    "large",
    "modular",
    "pointing",
}


def _words(name: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name).casefold()))


def _part(stem: str) -> tuple[str, str] | None:
    words = [
        w
        for w in _words(stem).split()
        if w
        not in {"lys", "stl", "supported", "presupported", "unsupported", "standalone", "repaired"}
    ]
    if "base" in words or len(words) < 2:
        return None
    side = _SIDE.get(words[-1], "")
    if side:
        words.pop()
    if len(words) < 2 or not any(w.isalpha() and w not in _GENERIC for w in words):
        return None
    return " ".join(words), side


def find_bits(files: dict[str, str]) -> dict[str, dict[str, dict[str, list[str]]]]:
    """Return review candidates by accessory note, model note and shared part name.

    Only wholly separate accessory notes can be packs. Keep original paths
    as evidence, including variants, without implying mechanical compatibility.
    """
    packs = set(files.values())
    for path, note in files.items():
        if not any(
            _PACK.search(_words(d)) or _words(d) in {"hands", "weapons"}
            for d in PurePosixPath(path).parts[:-1]
        ):
            packs.discard(note)

    index: dict[str, dict[str, list[tuple[str, str]]]] = defaultdict(lambda: defaultdict(list))
    for path, note in files.items():
        p = PurePosixPath(path)
        if p.suffix.lower() not in {".stl", ".lys", ".chitubox", ".obj", ".3mf"}:
            continue
        part = _part(p.stem)
        if part:
            name, side = part
            sides = {_SIDE[d.casefold()] for d in p.parts[:-1] if d.casefold() in _SIDE}
            if side:
                sides.add(side)
            if len(sides) <= 1:
                index[name][note].append((path, next(iter(sides), "")))
    result: dict[str, dict[str, dict[str, list[str]]]] = {}
    for name, owners in index.items():
        for pack in sorted(owners.keys() & packs):
            for model in sorted(owners.keys() - packs):
                evidence = set()
                for source, a in owners[pack]:
                    for target, b in owners[model]:
                        if not a or not b or a == b:
                            evidence.update((source, target))
                if evidence:
                    result.setdefault(pack, {}).setdefault(model, {})[name] = sorted(evidence)
    return result


def bits(file_notes: Path) -> None:
    """Print suggested modular part links from file-notes.json for human review."""
    data = json.loads(file_notes.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not all(isinstance(v, str) and v for v in data.values()):
        raise typer.BadParameter("Expected a mapping from relative paths to note names.")
    typer.echo(json.dumps(find_bits(data), indent=2, sort_keys=True))
