"""Manual size decisions survive newly inferred catalog evidence."""

from pathlib import Path

import frontmatter
import pytest

from stl_curator.catalog_notes import CatalogItem, write_catalog


def _edited_note(vault: Path, tags: list[str]) -> Path:
    write_catalog(vault, items=[CatalogItem("chair", "Chair", ())])
    note = vault / "catalog/items/chair.md"
    post = frontmatter.loads(note.read_text(encoding="utf-8"))
    post["tags"] = tags
    note.write_text(frontmatter.dumps(post) + "\n", encoding="utf-8")
    return note


def test_manual_size_wins_over_new_inference_across_reruns(tmp_path: Path) -> None:
    manual = ["Size/Huge", "format/stl", "supported/lychee", "orc"]
    note = _edited_note(tmp_path, manual)
    for size in ("medium", "huge", "large"):
        tags = (f"size/{size}", "supported/chitubox", "gnoll")
        item = CatalogItem("chair", "Chair", (), semantic_tags=tags)
        write_catalog(tmp_path, items=[item])
        post = frontmatter.loads(note.read_text(encoding="utf-8"))
        assert post["tags"] == [*manual, "gnoll", "supported/chitubox"]
        assert write_catalog(tmp_path, items=[item]) == []


def test_multiple_manual_sizes_require_review_without_mutation(tmp_path: Path) -> None:
    note = _edited_note(tmp_path, ["size/huge", "size/large"])
    before = note.read_bytes()
    with pytest.raises(ValueError, match=r"Conflicting manual size tags.*chair.md"):
        write_catalog(tmp_path, items=[CatalogItem("chair", "Chair", ())])
    assert note.read_bytes() == before
