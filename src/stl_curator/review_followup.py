"""Replay reviewed comparisons and suggest credits from verified memberships."""

import json
from pathlib import Path

import typer

from .creators import canonical_creator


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


def _credits(data: dict, listings: dict[str, dict], source: str) -> dict[str, str]:
    if data.get("local_status") not in (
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
        evidence[f"MMF {mid}"] = listings.get(str(mid), {}).get("creator") or ""
    return evidence


def creator_proposals(
    notes: dict[str, dict], sets: dict[str, dict], listings: dict[str, dict]
) -> dict[str, dict]:
    """Suggest a single agreed creator from reviewed note links and exact set IDs.

    Inputs contain verified memberships only. Never infer ownership, a new
    listing link or a set from a title, folder or neighboring model.
    """
    result = {}
    for key, note in sorted(notes.items()):
        if note.get("creator"):
            continue
        evidence = _credits(note, listings, key)
        group = note.get("set")
        if group:
            if not isinstance(group, str):
                continue
            if group.startswith("[[") and group.endswith("]]"):
                group = group[2:-2]
            if group not in sets:
                continue
            parent = _credits(sets[group], listings, group)

            evidence.update(parent)
            if sets[group].get("creator_candidate") and parent:
                evidence[f"{group} candidate"] = sets[group]["creator_candidate"]
        if not evidence or not all(isinstance(v, str) and v.strip() for v in evidence.values()):
            continue
        names = {canonical_creator(v.strip()) for v in evidence.values()}
        if note.get("creator_candidate"):
            names.add(canonical_creator(note["creator_candidate"].strip()))
        if len(names) == 1:
            result[key] = {"creator": names.pop(), "sources": sorted(evidence)}
    return result


def review_followup(snapshot: Path) -> None:
    """Read private comparison and membership JSON and print the remaining work."""
    data = json.loads(snapshot.read_text(encoding="utf-8-sig"))
    queue = review_queue(data["pairs"], data["decisions"])
    proposals = creator_proposals(data["notes"], data["sets"], data["listings"])
    typer.echo(json.dumps({"pending": queue, "creator_proposals": proposals}, indent=2))
