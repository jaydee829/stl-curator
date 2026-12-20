"""Reviewed item presentation and whole-family replacement."""

import json
from pathlib import Path
from urllib.parse import quote

import pytest
from PIL import Image

from stl_curator.catalog_command import run_catalog


def test_reviewed_pose_join_preserves_links_and_rejects_partial_claims(tmp_path: Path) -> None:
    store = tmp_path / "store"
    folder = store / "Forest Scouts"
    folder.mkdir(parents=True)
    vault = tmp_path / "vault"
    catalog = vault / "catalog"
    decisions = tmp_path / "review.json"
    for number in ("01", "02"):
        for stem in ("body", "base"):
            (folder / f"Scout_{number}_{stem}.stl").touch()
            (folder / f"LYS_Scout_{number}_{stem}_Supported.lys").touch()
    for label in ("Running", "Standing"):
        Image.new("RGB", (12, 12)).save(folder / f"{label}.png")

    def run(path: Path | None = None) -> dict:
        return run_catalog(
            store, [folder], vault, tmp_path / "cache", dry_run=False, decisions=path
        )

    run()
    original = json.loads((catalog / "inventory.json").read_bytes())
    first = catalog / "items" / (original["items"][0]["title"] + ".md")
    first.write_text(first.read_text(encoding="utf8") + "\nMy edit.", encoding="utf8")
    builds = []
    for record, label in zip(original["items"], ("Running", "Standing"), strict=True):
        image = next(
            row["files"][0] for row in original["review"] if row["path"].endswith(label + ".png")
        )
        builds.append(
            {
                "name": record["title"],
                "pose": label,
                "preview": image,
                "parts": [
                    {"name": part["title"], "files": part["files"]}
                    for part in record["choices"][0]["parts"]
                ],
            }
        )
    item = {
        "key": "scouts",
        "title": "Scouts",
        "path": "Forest Scouts",
        "creator": "Example Studio",
        "mmf_url": "https://www.myminifactory.com/object/3d-print-example-42",
        "reason": "Reviewed numbered pose sheet",
        "tags": ["scout", "size/medium"],
        "replace_items": [row["id"] for row in original["items"]],
        "builds": builds,
    }
    data = {"schema_version": 1, "store_id": "3d-printing", "items": [item]}
    decisions.write_text(json.dumps(data))
    assert run(decisions) == {"items": 1, "sets": 0, "image_embeds": 2, "needs_review": 0}
    note = catalog / "items" / "Scouts.md"
    text = note.read_text(encoding="utf8")
    for label in (
        "### Running",
        "### Standing",
        "Creator",
        "Example Studio",
        "supported/lychee",
        "format/stl",
        "size/medium",
        "scout",
        item["mmf_url"],
        "Forest%20Scouts/Scout_01_body.stl",
    ):
        assert label in text
    assert text.count("![Preview]") == 2
    assert "Scout_02" not in text.split("### Running")[1].split("### Standing")[0]
    assert "My edit." in first.read_text(encoding="utf8")
    assert quote(first.name) in (catalog / "Review.md").read_text(encoding="utf8")
    assert quote(first.name) not in (catalog / "Index.md").read_text(encoding="utf8")
    run(decisions)
    assert note.read_text(encoding="utf8") == text
    item["builds"][0]["parts"].pop()
    decisions.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Publication paused"):
        run(decisions)
    assert note.read_text(encoding="utf8") == text
