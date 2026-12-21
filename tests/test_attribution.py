"""Creator research should only reopen when evidence changes."""

import json
from pathlib import Path

from typer.testing import CliRunner

from stl_curator.attribution import attribution_report
from stl_curator.cli import app


def test_unresolved_is_searchable_and_old_evidence_stays_closed() -> None:
    notes = {"Water": {"creator": None, "creator_leads": ["AG"]}}
    evidence = {"Water": [{"source": "release 3", "sculptor": "AG", "publisher": "Another Studio"}]}
    first = attribution_report(notes, evidence)
    assert first["notes"]["Water"]["identification_status"] == "unresolved"
    assert first["review"]["Water"][0]["sculptor"] == "Artisan Guild"
    assert not attribution_report(notes, evidence, first["seen"])["review"]
    evidence["Water"][0]["sculptor"] = "Hero Forge"
    assert "Water" in attribution_report(notes, evidence, first["seen"])["review"]


def test_exempt_known_and_source_records_stay_out() -> None:
    notes = {
        "Gauge": {"source_folders": ["Non-miniatures"]},
        "Known": {"creator": "AG"},
        "Copy": {"kind": "source"},
        "Base": {"credit_priority": "low"},
        "Done": {"identification_status": "exempt"},
    }
    report = attribution_report(
        notes, {n: [{"source": "release", "sculptor": "AG"}] for n in notes}
    )
    assert not report["review"]
    assert report["notes"]["Gauge"]["identification_status"] == "exempt"
    assert report["notes"]["Known"]["identification_status"] == "confirmed"
    assert "Copy" not in report["notes"]


def test_distributor_is_not_a_sculptor_and_rejections_are_source_specific() -> None:
    notes = {"Model": {"rejected_sources": ["mmf:99"]}}
    evidence = {
        "Model": [
            {"source": "mmf:99", "sculptor": "AG"},
            {"source": "catalog", "publisher": "AG"},
            {"source": "index:99", "sculptor": "AG", "campaign_creator": "Publisher"},
        ]
    }
    report = attribution_report(notes, evidence)
    assert report["review"]["Model"] == [
        {"source": "index:99", "sculptor": "Artisan Guild", "campaign_creator": "Publisher"}
    ]
    assert notes["Model"] == {"rejected_sources": ["mmf:99"]}


def test_cli_keeps_checkpoint_across_partial_imports(tmp_path: Path) -> None:
    notes = tmp_path / "notes.json"
    sources = tmp_path / "evidence.json"
    checkpoint = tmp_path / "previous.json"
    notes.write_text('{"Scout":{},"Goblin":{}}')
    args = ["attribution-review", str(notes), str(sources)]
    runner = CliRunner()
    claim = '{"Scout":[{"source":"campaign:7","sculptor":"AG"}]}'
    sources.write_text(claim)
    initial = runner.invoke(app, args)
    assert list(json.loads(initial.stdout)["review"]) == ["Scout"]
    checkpoint.write_text(initial.stdout)
    sources.write_text("{}")
    args.extend(["--previous", str(checkpoint)])
    checkpoint.write_text(runner.invoke(app, args).stdout)
    sources.write_text(claim)
    assert not json.loads(runner.invoke(app, args).stdout)["review"]
    assert notes.read_text() == '{"Scout":{},"Goblin":{}}'
