"""Score offline MMF release reports against independently reviewed note labels."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Annotated

import typer

from stl_curator.catalog_command import _ordinary_chain

app = typer.Typer()
_OUTCOMES = ("correct", "false_matches", "deferred", "unknown_truth", "missing_predictions")


def _index(rows: object, *, truth: bool) -> dict[str, dict]:
    if not isinstance(rows, list):
        raise TypeError("Expected an array of note records.")
    records = {}
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("Expected a note record.")
        note = row.get("note")
        if (
            not isinstance(note, str)
            or not note.startswith(("Models/", "catalog/items/"))
            or not note.lower().endswith(".md")
            or "\\" in note
            or ":" in note
            or any(p in ("", ".", "..") for p in note.split("/"))
        ):
            raise ValueError("Expected a vault-relative model note path.")
        if note in records:
            raise ValueError(f"Duplicate note path {note}")
        value = row.get("mmf_release_id")
        if "mmf_release_id" not in row or (
            value is not None and (type(value) is not int or not 0 < value < 10**18)
        ):
            raise ValueError(f"Expected a positive release ID or explicit null for {note}")
        if truth:
            if not isinstance(row.get("creator"), str) or not row["creator"].strip():
                raise ValueError(f"Missing reviewed creator for {note}")
        elif row.get("status") != ("review" if value is None else "matched"):
            raise ValueError(f"Inconsistent status and release ID for {note}")
        records[note] = row
    return records


def _metrics(counts: Counter[str]) -> dict:
    total = counts.total()
    reviewed = total - counts["unknown_truth"]
    automatic = counts["correct"] + counts["false_matches"]
    return {
        **{key: counts[key] for key in _OUTCOMES},
        "total": total,
        "reviewed": reviewed,
        "precision": counts["correct"] / automatic if automatic else None,
        "coverage": automatic / reviewed if reviewed else None,
    }


def evaluate(report: dict, truth: list[dict]) -> dict:
    """Compare exact note paths, counting unreviewed and omitted rows separately."""
    if not isinstance(report, dict):
        raise TypeError("Expected an MMF release report.")
    labels = _index(truth, truth=True)
    predicted = _index(report.get("decisions"), truth=False)
    overall: Counter[str] = Counter()
    groups: dict[str, Counter[str]] = defaultdict(Counter)
    for note in labels.keys() | predicted.keys():
        if note not in labels:
            outcome = "unknown_truth"
        elif note not in predicted:
            outcome = "missing_predictions"
        elif predicted[note]["status"] == "review":
            outcome = "deferred"
        elif predicted[note]["mmf_release_id"] == labels[note]["mmf_release_id"]:
            outcome = "correct"
        else:
            outcome = "false_matches"
        creator = (labels.get(note) or predicted[note]).get("creator")
        name = creator.strip() if isinstance(creator, str) and creator.strip() else "(unattributed)"
        groups[name][outcome] += 1
        overall[outcome] += 1
    return {
        "overall": _metrics(overall),
        "creators": {k: _metrics(groups[k]) for k in sorted(groups)},
    }


@app.command()
def main(report: Annotated[Path, typer.Option()], truth: Annotated[Path, typer.Option()]) -> None:
    """Print aggregate release agreement without modifying either input."""
    try:
        for path in (report, truth):
            _ordinary_chain(path.absolute())
        result = evaluate(
            json.loads(report.read_text(encoding="utf-8-sig")),
            json.loads(truth.read_text(encoding="utf-8-sig")),
        )
        typer.echo(json.dumps(result, indent=2))
    except (TypeError, ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc


if __name__ == "__main__":
    app()
