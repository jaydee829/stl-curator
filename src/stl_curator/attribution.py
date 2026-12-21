"""Plan identification metadata and queue only fresh sculptor evidence."""

import json
from pathlib import Path
from typing import Annotated

import typer

from stl_curator.creators import canonical_creator, research_exempt


def _claim(row: dict) -> dict[str, str]:
    if (
        not isinstance(row, dict)
        or not isinstance(row.get("source"), str)
        or not row["source"].strip()
    ):
        raise TypeError("Each claim requires a non-empty source identifier")
    result = {"source": row["source"].strip()}
    for role in ("sculptor", "publisher", "distributor", "campaign_creator"):
        value = row.get(role)
        if value is None:
            continue
        if not isinstance(value, str) or not value.strip():
            raise TypeError(f"Invalid {role}")
        result[role] = canonical_creator(value.strip()) if role == "sculptor" else value.strip()
    return result


def attribution_report(notes: dict, evidence: dict, seen: dict | None = None) -> dict:
    """Report suggested note fields and new evidence, without crediting any leads.

    Args:
        notes: Model keys mapped to frontmatter.
        evidence: Model keys mapped to independent source claims.
        seen: Previously reviewed claims, retained across partial imports.

    Returns:
        Metadata suggestions, pending evidence and the next review checkpoint.
    """
    if seen is None:
        seen = {}
    if not all(isinstance(v, dict) for v in (notes, evidence, seen)):
        raise TypeError("Expected mappings keyed by model note")
    if evidence.keys() - notes.keys():
        raise TypeError("Evidence references an unknown model")
    history = {}
    for key, rows in seen.items():
        if not isinstance(rows, list):
            raise TypeError("Invalid checkpoint")
        history[key] = [_claim(row) for row in rows]
    suggestions = {}
    review: dict[str, list[dict[str, str]]] = {}
    for key, note in notes.items():
        if not isinstance(note, dict):
            raise TypeError(f"Invalid metadata for {key}")
        if note.get("kind", "item") not in ("model", "item") or note.get("catalog_excluded"):
            continue
        known = any(note.get(field) for field in ("creator", "creators", "collaborators"))
        status = "confirmed" if known else "exempt" if research_exempt(note) else "unresolved"
        suggestions[key] = {
            "identification_status": status,
            "add_tags": ["creator/unknown"] if status == "unresolved" else [],
        }
        if status != "unresolved":
            continue
        rejected = note.get("rejected_sources", [])
        rows = evidence.get(key, [])
        if (
            not isinstance(rejected, list)
            or not all(isinstance(v, str) for v in rejected)
            or not isinstance(rows, list)
        ):
            raise TypeError(f"Expected lists of rejected sources and evidence for {key}")
        for raw in rows:
            claim = _claim(raw)
            if "sculptor" not in claim or claim["source"] in rejected:
                continue
            prior = history.setdefault(key, [])
            if claim not in prior:
                review.setdefault(key, []).append(claim)
                prior.append(claim)
    return {"notes": suggestions, "review": review, "seen": history}


def attribution_review(
    notes: Path, evidence: Path, previous: Annotated[Path | None, typer.Option("--previous")] = None
) -> None:
    """Print private attribution suggestions and a checkpoint as JSON."""

    def load(path: Path) -> dict:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            raise TypeError(f"Expected an object in {path.name}")
        return data

    try:
        seen = load(previous).get("seen") if previous else {}
        if not isinstance(seen, dict):
            raise TypeError("Missing or invalid previous checkpoint")
        result = attribution_report(load(notes), load(evidence), seen)
    except (TypeError, ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    typer.echo(json.dumps(result, indent=2))
