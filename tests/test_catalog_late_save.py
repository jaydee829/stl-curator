"""Regression checks for edits made after catalog planning."""

from pathlib import Path

import pytest

from stl_curator import catalog_notes as notes


@pytest.mark.parametrize("action", ["save", "recreate", "delete"])
def test_late_save(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, action: str) -> None:
    item = notes.CatalogItem("chair", "Chair", ())
    notes.write_catalog(tmp_path, items=[item])
    note = tmp_path / "catalog/items/chair.md"
    manifest = tmp_path / "catalog/manifests/item-chair.json"
    prior = manifest.read_bytes()
    edited = note.read_bytes() + b"\nLate save\n"
    original = notes._atomic_write

    def save(path: Path, data: bytes) -> None:
        original(path, data)
        if path == manifest and b"pending_note" in data:
            if action != "save":
                note.unlink()
            if action != "delete":
                note.write_bytes(edited)

    updated = notes.CatalogItem("chair", "Chair", (), semantic_tags=("furniture",))
    with monkeypatch.context() as patch:
        patch.setattr(notes, "_atomic_write", save)
        with pytest.raises(ValueError, match="changed"):
            notes.write_catalog(tmp_path, items=[updated])
    assert manifest.read_bytes() == prior
    if action == "delete":
        assert not note.exists()
        return
    assert note.read_bytes() == edited
    notes.write_catalog(tmp_path, items=[updated])
    assert b"Late save" in note.read_bytes()
    assert b"furniture" in note.read_bytes()
    assert not notes.write_catalog(tmp_path, items=[updated])


def test_displaced_note_is_recoverable(tmp_path: Path) -> None:
    notes.write_catalog(tmp_path, items=[notes.CatalogItem("chair", "Chair", ())])
    note = tmp_path / "catalog/items/chair.md"
    before = note.read_bytes()
    notes.write_catalog(tmp_path, items=[notes.CatalogItem("chair", "Seat", ())])
    assert before in [p.read_bytes() for p in (tmp_path / "catalog/recovery").rglob("*.bak")]


def test_history_link_survives_regeneration(tmp_path: Path) -> None:
    from stl_curator.catalog_command import run_catalog

    store = tmp_path / "store"
    (store / "Studio").mkdir(parents=True)
    (store / "Studio/Scout.stl").write_bytes(b"mesh")
    vault = tmp_path / "vault"
    catalog = vault / "catalog"
    catalog.mkdir(parents=True)
    (catalog / "History.md").write_text("Reviewed history")
    run_catalog(
        store_root=store, folders=[Path("Studio")], vault=vault, preview_cache=None, dry_run=False
    )
    assert "(History.md)" in (catalog / "Index.md").read_text(encoding="utf-8")


def test_review_save_after_plan(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from stl_curator.catalog_command import _write_review

    review = tmp_path / "catalog/Review.md"
    _write_review(review, "Initial\n")
    rename = Path.rename

    def edit(path: Path, target: Path) -> Path:
        if path == review:
            with path.open("ab") as out:
                out.write(b"Keep this feedback\n")
        return rename(path, target)

    monkeypatch.setattr(Path, "rename", edit)
    with pytest.raises(ValueError, match="changed"):
        _write_review(review, "New report\n")
    assert b"Keep this feedback" in review.read_bytes()


def test_competing_creation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    note = tmp_path / "catalog/items/chair.md"
    original = notes._atomic_write

    def save(path: Path, data: bytes) -> None:
        if path == note:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"Editor draft")
        original(path, data)

    with monkeypatch.context() as patch:
        patch.setattr(notes, "_atomic_write", save)
        with pytest.raises(ValueError, match="changed"):
            notes.write_catalog(tmp_path, items=[notes.CatalogItem("chair", "Chair", ())])
    assert note.read_bytes() == b"Editor draft"
    assert not (tmp_path / "catalog/manifests/item-chair.json").exists()
