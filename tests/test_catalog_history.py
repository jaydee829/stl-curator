"""Exercise explicit catalog aliases using disposable vaults."""

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from stl_curator.catalog_command import run_catalog
from stl_curator.cli import app


def _edition(root: Path, name: str, split: bool) -> tuple[Path, dict]:
    store = root / "store"
    family = store / "Studio" / "Kit"
    family.mkdir(parents=True, exist_ok=True)
    files = []
    for label in ("Panel", "Rail", "Window", "Wheel"):
        path = family / (label + ".stl")
        if not path.exists():
            path.write_bytes(b"fixture")
        files.append(
            {
                "path": path.relative_to(store).as_posix(),
                "size": 7,
                "mtime_ns": path.stat().st_mtime_ns,
            }
        )
    items = []
    for key, members in [("Front", files[:2]), ("Back", files[2:])] if split else [("Cart", files)]:
        parts = [{"name": f["path"], "files": [f]} for f in members]
        items.append(
            {
                "key": key,
                "title": key,
                "path": "Studio/Kit",
                "reason": "Assembly diagram",
                "builds": [{"name": "Main", "parts": parts}],
            }
        )
    decisions = root / (name + ".json")
    group = {"key": name, "title": "Market", "members": [i["key"] for i in items]}
    decisions.write_text(
        json.dumps({"schema_version": 1, "store_id": "studio", "items": items, "sets": [group]})
    )
    vault = root / name
    run_catalog(
        store, [Path("Studio")], vault, None, dry_run=False, store_id="studio", decisions=decisions
    )
    return vault, json.loads((vault / "catalog/inventory.json").read_bytes())


@pytest.mark.parametrize(
    "case", ["legacy", "split", "join", "missing", "stale", "set", "edited", "unsafe"]
)
def test_history(tmp_path: Path, case: str) -> None:
    prior, old = _edition(tmp_path, "prior", case == "join")
    vault, new = _edition(tmp_path, "current", case not in {"legacy", "join"})
    if case == "legacy":
        old.pop("store_id")
        old["schema_version"] = 1
        legacy = next((prior / "catalog/items").glob("*.md"))
        identifier = old["items"][0]["id"]
        legacy.write_bytes(legacy.read_bytes().replace(identifier.encode(), b"legacy"))
        legacy.rename(legacy.with_name("legacy.md"))
        old["items"][0]["id"] = "legacy"
        old["sets"][0]["item_ids"] = ["legacy"]
    if case == "stale":
        old["items"][0]["choices"][0]["parts"][0]["files"][0]["size"] += 1
    if case == "unsafe":
        old["items"][0]["choices"][0]["parts"][0]["files"][0]["path"] = "../outside.stl"
    (prior / "catalog/inventory.json").write_text(json.dumps(old))
    note = next((prior / "catalog/items").glob("*.md"))
    note.write_bytes(note.read_bytes() + b"\nOriginal annotation\n")
    edges = [
        {"from": a["id"], "to": b["id"], "from_set": a["set_id"], "to_set": b["set_id"]}
        for a in old["items"]
        for b in new["items"]
    ]
    if case == "missing":
        edges.pop()
    if case == "set":
        edges[0]["to_set"] = None
    aliases = tmp_path / "aliases.json"
    aliases.write_text(json.dumps({"schema_version": 1, "store_id": "studio", "aliases": edges}))
    args = [
        "catalog-history",
        "--prior",
        str(prior),
        "--vault",
        str(vault),
        "--aliases",
        str(aliases),
    ]
    page = vault / "catalog/History.md"
    if case == "edited":
        page.write_text("Keep this")
    result = CliRunner().invoke(app, args)
    if case in {"missing", "stale", "set", "edited", "unsafe"}:
        assert result.exit_code != 0
        assert page.read_text() == "Keep this" if case == "edited" else not page.exists()
        return
    assert result.exit_code == 0, (result.output, result.exception)
    body = page.read_text(encoding="utf-8")
    assert "Index.md" in body and "Review" in body
    assert "obsidian://open?vault=prior&file=catalog%2Fitems%2F" in body
    assert "obsidian://open?vault=prior&file=catalog%2Fsets%2F" in body
    if case in {"split", "join"}:
        assert f"Review {case}" in body
    for row in old["items"] + new["items"]:
        assert row["id"] in body and row["set_id"] in body
    assert "Original annotation" in note.read_text(encoding="utf-8")
    (tmp_path / "store/Other").mkdir()
    with pytest.raises(ValueError, match="Publication paused"):
        run_catalog(
            tmp_path / "store",
            [Path("Other")],
            vault,
            None,
            dry_run=False,
            decisions=tmp_path / "current.json",
        )
    _edition(tmp_path, "current", case not in {"legacy", "join"})
    assert "History.md" in (vault / "catalog/Index.md").read_text(encoding="utf-8")
    assert CliRunner().invoke(app, args).exit_code == 0
    assert page.read_text(encoding="utf-8") == body
