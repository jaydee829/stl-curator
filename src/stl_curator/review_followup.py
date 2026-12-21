"""Replay reviewed comparisons and suggest credits from verified memberships."""

import json
from collections import defaultdict
from pathlib import Path, PurePosixPath

import typer

from .creators import canonical_creator, research_exempt
from .duplicate_catalog import _MESH, _base


def _identity(row: dict) -> tuple[tuple[str, str | None], ...]:
    notes, images = row["notes"], row["images"]
    if (
        not isinstance(notes, list)
        or len(notes) != 2
        or not all(isinstance(n, str) and n.strip() for n in notes)
        or notes[0] == notes[1]
        or not isinstance(images, list)
        or len(images) != 2
        or any(x is not None and not isinstance(x, str) for x in images)
    ):
        raise ValueError("Expected two distinct notes with aligned image IDs")
    return tuple(sorted(zip(notes, images, strict=True)))


def review_queue(pairs: list[dict], decisions: list[dict]) -> list[dict]:
    """Keep new, changed and pending comparisons. Never infer a match from pixels."""
    reviewed = {}
    for row in decisions:
        key = _identity(row)
        outcome = row["decision"]
        if key in reviewed or outcome not in ("matched", "distinct", "pending"):
            raise ValueError("Duplicate or invalid decision")
        if not isinstance(row.get("reason"), str) or not row["reason"].strip():
            raise ValueError("Missing decision reason")
        reviewed[key] = outcome
    return [row for row in pairs if reviewed.get(_identity(row), "pending") == "pending"]


def _joint(data: dict) -> bool:
    return bool(data.get("creators") or data.get("collaborators") or data.get("collaboration"))


def subset_sources(
    files: dict[str, list[str]], digests: dict[str, str], confirmed: set[str]
) -> dict[str, list[str]]:
    """Find credited notes containing every file of an uncredited note.

    Supply complete note file lists and full content hashes of nonempty files.
    At least one shared mesh must be a non-base on both sides.
    """
    owners: dict[str, set[str]] = defaultdict(set)
    figures: dict[str, set[str]] = defaultdict(set)
    for key in confirmed:
        for path in files.get(key, []):
            if digest := digests.get(path):
                owners[digest].add(key)
                if _figure(path):
                    figures[digest].add(key)
    result = {}
    for key, paths in sorted(files.items()):
        if key in confirmed or not paths:
            continue
        shared: set[str] = set()
        candidates = confirmed.copy()
        for path in paths:
            digest = digests.get(path)
            if not digest:
                candidates.clear()
                break
            candidates.intersection_update(owners[digest])
            if not candidates:
                break
            if _figure(path):
                shared.update(figures[digest])
        if sources := candidates & shared:
            result[key] = sorted(sources)
    return result


def _figure(path: str) -> bool:
    return PurePosixPath(path).suffix.lower() in _MESH and not _base(path)


def _links(value: object) -> set[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return set()
    return {v[2:-2] if v.startswith("[[") and v.endswith("]]") else v for v in value}


def _related(key: str, note: dict, notes: dict[str, dict]) -> set[str]:
    if "bits" not in _links(note.get("tags")):
        return set()
    models = _links(note.get("related_models"))
    if not all(key in _links(notes.get(m, {}).get("bits")) for m in models):
        return set()
    return models


def _credits(data: dict, listings: dict[str, dict], source: str) -> dict[str, str]:
    if _joint(data) or data.get("local_status") not in (
        None,
        "local",
        "linked",
        "verified local members",
        "release",
        "pose",
    ):
        return {"unverified": ""}
    evidence = {}
    if data.get("creator"):
        evidence[source] = data["creator"]
    raw = data.get("mmf_release_ids", [])
    if not isinstance(raw, list):
        return {"invalid": ""}
    ids = raw.copy()
    if data.get("mmf_id") is not None:
        ids.append(data["mmf_id"])
    for mid in ids:
        if not str(mid).isdecimal():
            return {"invalid": ""}
        listing = listings.get(str(mid), {})
        if _joint(listing):
            return {"collaboration": ""}
        evidence[f"MMF {mid}"] = listing.get("creator") or ""
    return evidence


def _membership(
    key: str, note: dict, sets: dict[str, dict], listings: dict[str, dict]
) -> tuple[dict[str, str], list]:
    evidence = _credits(note, listings, key)
    candidates = [note.get("creator_candidate")]
    group = note.get("set")
    if group:
        if not isinstance(group, str):
            return {"invalid": ""}, []
        if group.startswith("[[") and group.endswith("]]"):
            group = group[2:-2]
        if group not in sets:
            return {"invalid": ""}, []
        evidence.update(_credits(sets[group], listings, group))
        candidates.append(sets[group].get("creator_candidate"))
    return evidence, candidates


def creator_proposals(
    notes: dict[str, dict],
    sets: dict[str, dict],
    listings: dict[str, dict],
    *,
    subsets: dict[str, list[str]] | None = None,
) -> dict[str, dict]:
    """Suggest a single agreed creator from reviewed note links and exact set IDs.

    Inputs contain verified memberships only. Never infer ownership, a new
    listing link or a set from a title, folder or neighboring model.
    """
    result = {}
    for key, note in sorted(notes.items()):
        if note.get("creator") or research_exempt(note):
            continue
        evidence, candidates = _membership(key, note, sets, listings)
        sources = _related(key, note, notes) | set((subsets or {}).get(key, []))
        blocked = False
        for source in sources:
            other = notes.get(source, {})
            if not other.get("creator") or _joint(other):
                blocked = True
                break
            related, priors = _membership(source, other, sets, listings)
            evidence.update(related)
            candidates.extend(priors)
        if (
            blocked
            or not evidence
            or not all(isinstance(v, str) and v.strip() for v in evidence.values())
        ):
            continue
        names = {canonical_creator(v.strip()) for v in evidence.values()}
        for candidate in candidates:
            if candidate:
                names.add(canonical_creator(candidate.strip()))
        if len(names) == 1:
            result[key] = {"creator": names.pop(), "sources": sorted(evidence)}
    return result


def review_followup(snapshot: Path) -> None:
    """Read private comparison and membership JSON and print the remaining work."""
    data = json.loads(snapshot.read_text(encoding="utf-8-sig"))
    queue = review_queue(data["pairs"], data["decisions"])
    notes = data["notes"]
    subsets = subset_sources(
        {k: v.get("files", []) for k, v in notes.items()},
        data.get("digests", {}),
        {k for k, v in notes.items() if v.get("creator") or _joint(v)},
    )
    proposals = creator_proposals(notes, data["sets"], data["listings"], subsets=subsets)
    typer.echo(json.dumps({"pending": queue, "creator_proposals": proposals}, indent=2))
