"""Creator identity and review-only path evidence, independent of listing ownership."""

import re
from collections import defaultdict
from collections.abc import Iterable

_NAMES = {
    "Artisan Guild": ("AG",),
    "Archvillain Games": ("AvG",),
    "Rescale Miniatures": ("Lord of the Print", "LotP"),
}
_ALIASES = {
    name.casefold(): canonical
    for canonical, aliases in _NAMES.items()
    for name in (canonical, *aliases)
}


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
