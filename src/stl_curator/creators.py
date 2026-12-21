"""Creator identity and review-only path evidence, independent of listing ownership."""

import re
from collections import defaultdict
from collections.abc import Iterable
from pathlib import PurePosixPath

_NAMES = {
    "Epic Miniatures": ("Epic-Miniatures",),
    "The Dragon Trappers Lodge": ("Dragon Trappers Lodge", "DTL"),
    "Sordane Publishing": ("Arcane Minis",),
    "Hero Forge": ("HeroForge",),
    "Artisan Guild": ("AG",),
    "Archvillain Games": ("AvG",),
    "Rescale Miniatures": ("Lord of the Print", "LotP"),
}
_ALIASES = {
    name.casefold(): canonical
    for canonical, aliases in _NAMES.items()
    for name in (canonical, *aliases)
}


def non_miniature(path: str) -> bool:
    """Recognize the top-level non-miniatures category in a store-relative path."""
    parts = PurePosixPath(path.replace("\\", "/")).parts
    return bool(parts and re.sub(r"[-_\s]+", "", parts[0].casefold()) == "nonminiatures")


def research_exempt(note: dict) -> bool:
    """Check explicit exemptions or exclusively non-miniature source metadata."""
    if note.get("identification_status") == "exempt" or note.get("credit_priority") == "low":
        return True
    category = note.get("category")
    if isinstance(category, str) and non_miniature(category):
        return True
    paths = []
    for field in ("files", "source_folders"):
        values = note.get(field)
        if isinstance(values, (list, dict)):
            paths.extend(values)
    return bool(paths) and all(isinstance(p, str) and non_miniature(p) for p in paths)


def canonical_creator(value: str) -> str:
    """Resolve a complete credit while retaining unrecognized or composite names."""
    return _ALIASES.get(" ".join(value.split()).casefold(), value)


def creator_signals(paths: Iterable[str]) -> dict[str, list[str]]:
    """Collect source paths for review, preserving competing or collaborator credits.

    Require delimited labels and retain case restrictions for ambiguous initials.
    These suggestions alone cannot prove authorship, ownership or release identity.
    """
    hits: dict[str, set[str]] = defaultdict(set)
    for path in paths:
        if non_miniature(path):
            continue
        normalized = re.sub(r"[\W_]+", " ", path)
        for canonical, aliases in _NAMES.items():
            for label in (canonical, *aliases):
                flags = 0 if label in ("AG", "AvG") else re.IGNORECASE
                if re.search(r"\b" + re.escape(label) + r"\b", normalized, flags) or (
                    label == "AvG" and re.search(r"\bAVG\b", normalized)
                ):
                    hits[canonical].add(path)
                    break
    return {name: sorted(hits[name]) for name in sorted(hits)}


def version_credits(owners: dict[str, str], confirmed: dict[str, str]) -> list[dict]:
    """Suggest credits for explicitly versioned sibling files without merging notes.

    Use a reviewed mapping of note IDs to creators. Suppress ambiguous families,
    including notes that appear under multiple versioned titles.
    """
    families = defaultdict(set)
    membership = defaultdict(set)
    for path, note in owners.items():
        if non_miniature(path):
            continue
        p = PurePosixPath(path)
        if p.suffix.lower() not in {".stl", ".chitubox", ".lys"}:
            continue
        stem = " ".join(re.split(r"[\s_]+", p.stem.casefold()))
        match = re.fullmatch(
            r"(.+?) +v(?:ersion *)?[0-9]+(?:[. ][0-9]+)*(?: (?:sup|supported|unsupported))?", stem
        )
        if match:
            family = (p.parent.as_posix(), match[1])
            families[family].add(note)
            membership[note].add(family)
    rows = []
    for _, group in sorted(families.items()):
        known = group.intersection(confirmed)
        names = {canonical_creator(confirmed[n].strip()) for n in known}
        if (
            len(names) != 1
            or not all(names)
            or known == group
            or any(len(membership[n]) > 1 for n in group)
        ):
            continue
        creator = next(iter(names))
        signals = creator_signals([p for p, n in owners.items() if n in group])
        if set(signals) - {creator}:
            continue
        rows.append(
            {"creator": creator, "confirmed": sorted(known), "suggest": sorted(group - known)}
        )
    return rows
