"""Regression checks for private release benchmarks."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from stl_curator.mmf_evaluate import app, evaluate


def row(name: str, identity: int | None, creator: str = "Studio") -> dict:
    return {"note": f"Models/{name}.md", "creator": creator, "mmf_release_id": identity}


def report(*rows: dict) -> dict:
    return {
        "decisions": [dict(r, status="matched" if r["mmf_release_id"] else "review") for r in rows]
    }


def test_unknown_missing_and_confirmed_negative(tmp_path: Path) -> None:
    labels = [row("a", 1), row("b", 2), row("c", None), row("d", 1, "Other"), row("e", 1, "Other")]
    predictions = report(row("a", 1), row("b", 1), row("c", 2), row("d", None), row("f", 1))
    args = []
    for key, data in [("truth", labels), ("report", predictions)]:
        path = tmp_path / (key + ".json")
        path.write_text(json.dumps(data), encoding="utf-8-sig")
        args.extend(["--" + key, str(path)])
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0, result.output
    result_data = json.loads(result.output)
    assert result_data["overall"] == {
        "total": 6,
        "reviewed": 5,
        "correct": 1,
        "false_matches": 2,
        "deferred": 1,
        "unknown_truth": 1,
        "missing_predictions": 1,
        "precision": 1 / 3,
        "coverage": 3 / 5,
    }
    assert result_data["creators"]["Other"]["precision"] is None
    assert result_data["creators"]["Other"]["coverage"] == 0
    assert result_data["creators"]["Studio"]["coverage"] == 1


def test_prediction_without_creator_and_no_reviewed_rows() -> None:
    predictions = report(row("a", 1))
    del predictions["decisions"][0]["creator"]
    data = evaluate(predictions, [])
    assert data["overall"]["unknown_truth"] == 1
    assert data["overall"]["coverage"] is None


@pytest.mark.parametrize(
    "labels,predictions",
    [
        ([row("a", 1), row("a", 2)], report()),
        ([], report(row("a", 1), row("a", 1))),
        ([row("../x", 1)], report()),
        ([row("a", True)], report()),
        ([{"note": "Models/a.md", "creator": "Studio"}], report()),
        ([], {"decisions": [dict(row("a", 1), status="review")]}),
        ([], {"decisions": [dict(row("a", None), status="matched")]}),
    ],
)
def test_reject_ambiguous_inputs(labels: list[dict], predictions: dict) -> None:
    with pytest.raises(ValueError):
        evaluate(predictions, labels)
