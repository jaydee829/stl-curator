"""Suggest related accessory notes from a full-store file-to-note map."""

import json
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath

import typer

from stl_curator.curation import MODEL_SUFFIXES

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


def _part(stem: str) -> str | None:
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
    return " ".join(words)


def find_bits(files: dict[str, str]) -> dict[str, dict[str, dict[str, list[str]]]]:
    """Return review candidates by accessory note, model note and shared part name.

    Only wholly separate accessory notes can be packs. Keep original paths
    as evidence, including variants, without implying mechanical compatibility.
    """
    packs = set(files.values())
    index: dict[str, dict[str, list[tuple[str, str]]]] = defaultdict(lambda: defaultdict(list))
    for path, note in files.items():
        p = PurePosixPath(path)
        if p.suffix.lower() not in MODEL_SUFFIXES:
            continue
        directories = [_words(d) for d in p.parts[:-1]]
        if not any(_accessory(d) for d in directories):
            packs.discard(note)
        part = _part(p.stem)
        if part:
            name = part
            side = _side(p)
            if side is not None:
                index[name][note].append((path, side))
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


_GEAR = re.compile(
    r"\b(?:\w*hand|fist|sword|bow|dagger|staff|axe|fang|spear|shield|hammer|blade|crossbow|gauntlet|claw|grimoire|flail|kanabo|halberd|lance|pickaxe|greatsword|wakizashi)\b"
)
_SKIP = _GENERIC | {
    "and",
    "bit",
    "bits",
    "standalone",
    "interchangeable",
    "pack",
    "set",
    "of",
    "human",
    "weapons",
    "supported",
    "unsupported",
    "presupported",
    "clan",
    "the",
    "with",
    "models",
    "miniatures",
    "parts",
    "stl",
    "lys",
    "extra",
    "regular",
    "stand",
    "giant",
    "armor",
    "mounted",
    "female",
    "knight",
    "guard",
}
_ORDER = ("shared folder", "named range", "named character", "equipment")


def _family(name: str) -> set[str]:
    return {w for w in _words(name).split() if len(w) > 2 and w.isalpha() and w not in _SKIP}


def _accessory(name: str) -> bool:
    return bool(_PACK.search(name) or name in {"hands", "weapons"})


def _side(p: PurePosixPath) -> str | None:
    words = _words(p.stem).split()
    sides = {_SIDE[d.casefold()] for d in p.parts[:-1] if d.casefold() in _SIDE}
    for word in reversed(words):
        if word in {"supported", "unsupported", "repaired", "presupported"}:
            continue
        if word in _SIDE:
            sides.add(_SIDE[word])
        break
    return next(iter(sides), "") if len(sides) <= 1 else None


def _pack_context(path: PurePosixPath) -> tuple[PurePosixPath, set[str]]:
    # The innermost marker may be a generic "Hands" within a named bits directory.
    labels = set()
    parent = PurePosixPath()
    for folder in reversed(path.parents[:-1]):
        if _accessory(_words(folder.name)):
            if parent == PurePosixPath():
                parent = folder.parent
            if _words(folder.name) in {"bit", "bits"} and folder != path.parent:
                labels.update(_family(path.relative_to(folder).parts[0]))
            labels.update(_family(folder.name))
    if _words(parent.name) in {"bits", "hands", "weapons"}:
        parent = PurePosixPath()
    return parent, labels


def _characters(
    items: dict[str, list[PurePosixPath]], packs: set[str]
) -> dict[str, tuple[str, PurePosixPath]]:
    # A name in a note title alone can be an editorial alias or an entire faction.
    mentions: dict[str, set[str]] = defaultdict(set)
    sources = {}
    for note, paths in items.items():
        if note in packs:
            continue
        title = _words(note.split("/")[-1]).split()
        if not title:
            continue
        for word in set(title):
            mentions[word].add(note)
        name = title[0]
        if len(name) < 5 or name in _SKIP or not name.isalpha():
            continue
        for p in paths:
            stem = _words(p.stem).split()
            if name in stem and "base" not in stem and not _GEAR.search(" ".join(stem)):
                sources[name] = (note, p)
                break
    return {name: pair for name, pair in sources.items() if len(mentions[name]) == 1}


def _references(paths: list[str]) -> dict[PurePosixPath, set[str]]:
    refs: dict[PurePosixPath, set[str]] = defaultdict(set)
    for path in paths:
        f = PurePosixPath(path)
        if f.suffix.lower() not in {".jpg", ".jpeg", ".webp", ".png", ".pdf", ".txt", ".md"}:
            continue
        folder = f.parent
        refs[folder].add(path)
        while folder.parts and re.fullmatch(
            r"\d* *(?:renders?|images?|artwork|square|previews?)", _words(folder.name)
        ):
            folder = folder.parent
            refs[folder].add(path)
    return refs


def _release(
    parent: PurePosixPath, family: set[str], guides: set[str], evidence: set[PurePosixPath]
) -> bool:
    # A category directory can also contain a generic standalone weapons folder.
    # Require a release marker, an assembly guide, or an independently matched sibling.
    words = set(_words(parent.name).split())
    if not words or words <= {"bits", "hands", "weapons", "models", "figures"}:
        return False
    if family & words or words & {"release", "ag", "set"}:
        return True
    if any(
        "modular" in _words(PurePosixPath(r).stem).split()
        for r in guides
        if PurePosixPath(r).suffix.lower() in {".txt", ".pdf", ".md"}
    ):
        return True
    return not family and len(_family(parent.name)) >= 2 and parent in evidence


def review_bits(files: dict[str, str], inventory: list[str]) -> list[dict]:
    """Rank candidate links without treating the directory tree as ground truth.

    Return one row per pair with example paths, exact part matches and nearby
    reference files. References require manual inspection before assigning fit.
    """
    exact = find_bits(files)
    items: dict[str, list[PurePosixPath]] = defaultdict(list)
    for path, note in sorted(files.items()):
        p = PurePosixPath(path)
        if p.suffix.lower() in MODEL_SUFFIXES:
            items[note].append(p)
    refs = _references(inventory)
    packs = {
        k
        for k, paths in items.items()
        if all(any(_accessory(_words(d)) for d in p.parts[:-1]) for p in paths)
    }
    gear: dict[str, list[tuple[PurePosixPath, set[str]]]] = defaultdict(list)
    for k in items.keys() - packs:
        for p in items[k]:
            stem = _words(p.stem)
            if _GEAR.search(stem) and "base" not in stem.split():
                gear[k].append((p, _family(k.split("/")[-1]) | _family(" ".join(p.parts[:-1]))))
    characters = _characters(items, packs)
    rows = []
    for pack in sorted(packs):
        pairs: dict[str, tuple[int, PurePosixPath, PurePosixPath, PurePosixPath]] = {}
        for model, parts in exact.get(pack, {}).items():
            proof = parts[min(parts)]
            a = next(PurePosixPath(p) for p in proof if files[p] == pack)
            b = next(PurePosixPath(p) for p in proof if files[p] == model)
            pairs[model] = (3, a, b, PurePosixPath())
        for source in items[pack]:
            stem = _words(source.stem)
            if not _GEAR.search(stem) or "base" in stem.split() or _side(source) is None:
                continue
            for token in stem.split():
                if token in characters:
                    model, target = characters[token]
                    if model not in pairs or pairs[model][0] > 2:
                        pairs[model] = (2, source, target, PurePosixPath())
        anchors = {
            folder
            for parts in exact.get(pack, {}).values()
            for paths in parts.values()
            for path in paths
            if files[path] != pack
            for folder in PurePosixPath(path).parents
        }
        examples = {}
        for a in items[pack]:
            if "base" not in _words(a.stem).split():
                side = _side(a)
                if side is not None:
                    examples.setdefault((a.parent, side), a)
        for (_, side), a in examples.items():
            parent, family = _pack_context(a)
            shared = _release(parent, family, refs.get(parent, set()), anchors)
            for model, choices in gear.items():
                for b, words in choices:
                    if shared and parent in b.parents:
                        rank = 0
                    elif family and family <= words:
                        rank = 1
                    else:
                        continue
                    target_side = _side(b)
                    if target_side is None or (side and target_side and side != target_side):
                        continue
                    if model not in pairs or rank < pairs[model][0]:
                        pairs[model] = (rank, a, b, parent if rank == 0 else PurePosixPath())
                    if rank == 0:
                        break
        for model, (rank, a, b, folder) in pairs.items():
            near = set()
            for d in {a.parent, b.parent, folder}:
                if d.parts:
                    near.update(refs.get(d, ()))
            if rank == 1:
                _, family = _pack_context(a)
                for ancestor in b.parents:
                    if family and family <= _family(ancestor.name):
                        near.update(refs.get(ancestor, ()))
                        break
            rows.append(
                {
                    "pack": pack,
                    "model": model,
                    "basis": _ORDER[rank],
                    "examples": [str(a), str(b)],
                    "parts": exact.get(pack, {}).get(model, {}),
                    "references": sorted(near),
                }
            )
    return sorted(rows, key=lambda row: (_ORDER.index(row["basis"]), row["pack"], row["model"]))


def bits(file_notes: Path, context: bool = False, inventory: Path | None = None) -> None:
    """Print suggested modular part links from file-notes.json for human review."""
    data = json.loads(file_notes.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or not all(isinstance(v, str) and v for v in data.values()):
        raise typer.BadParameter("Expected a mapping from relative paths to note names.")
    if context or inventory:
        paths = list(data)
        if inventory:
            with inventory.open(encoding="utf-8-sig") as stream:
                for line in stream:
                    row = json.loads(line)
                    if not isinstance(row, dict) or not isinstance(row.get("path"), str):
                        raise typer.BadParameter("Expected inventory rows with a path.")
                    paths.append(row["path"])
        typer.echo(json.dumps(review_bits(data, paths), indent=2, sort_keys=True))
    else:
        typer.echo(json.dumps(find_bits(data), indent=2, sort_keys=True))
