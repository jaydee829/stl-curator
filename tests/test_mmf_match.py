"""Conservative public listing matches and scoped library identities."""

import json
from pathlib import Path

from typer.testing import CliRunner

from stl_curator.cli import app

URL = "https://www.myminifactory.com/object/3d-print-collection-"


def note(root: Path, name: str, folders: list[str], extra: str = "", kind: str = "Models") -> Path:
    path = root / kind / (name + ".md")
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        f"---\ncreator: Test Studio\ntitle: {name}\nsource_folders: {json.dumps(folders)}\n{extra}---\nMy edits\n",
        encoding="utf8",
    )
    return path


def match(root: Path, *rows: dict) -> list[dict]:
    path = root / "input.json"
    path.write_text(json.dumps(rows))
    result = CliRunner().invoke(app, ["mmf-match", "--vault", str(root), "--listings", str(path)])
    assert result.exit_code == 0, (result.output, result.exception)
    return json.loads(result.output)


def listing(*gallery: str, identity: int = 11, scope: str = "model") -> dict:
    return {
        "url": URL + str(identity),
        "creator": "Test-Studio",
        "title": "Mystic",
        "scope": scope,
        "gallery": gallery,
    }


def test_gallery_matches_alias_only_with_complete_evidence(tmp_path: Path) -> None:
    p = note(
        tmp_path, "Mystic", ["Sea/071 - Ocean Mage (Large)", "Sea/072 - Ocean Mage Running (Large)"]
    )
    original = p.read_bytes()
    first = "071-ocean-mage-large.jpg"
    second = "072-ocean-mage-running-large.jpg"
    assert match(tmp_path, listing(first))[0]["status"] == "review"
    assert match(tmp_path, listing(first, second, "073-extra.jpg"))[0]["status"] == "review"
    row = match(tmp_path, listing(first, second, "group.jpg"))[0]
    assert row["status"] == "matched" and row["notes"] == ["Models/Mystic.md"]
    assert p.read_bytes() == original


def test_title_or_number_only_and_conflicting_creator_are_insufficient(tmp_path: Path) -> None:
    note(tmp_path, "Mystic", ["Sea/071 - Mystic"])
    for row in (
        listing(),
        listing("071-other.jpg"),
        listing("072-mystic.jpg"),
        dict(listing("071-mystic.jpg"), creator="Other"),
    ):
        assert match(tmp_path, row)[0]["status"] == "review"


def test_conflicting_candidates_and_manual_id_win(tmp_path: Path) -> None:
    note(tmp_path, "Mystic", ["Sea/071 - Mystic"])
    rows = match(tmp_path, listing("071-mystic.jpg"), listing("071-mystic.jpg", identity=12))
    assert all(r["status"] == "review" for r in rows)
    note(tmp_path, "Mystic", ["Sea/071 - Mystic"], "mmf_id: 88\n")
    assert match(tmp_path, listing("071-mystic.jpg"))[0]["status"] == "review"
    assert match(tmp_path, listing(identity=88))[0]["status"] == "linked"


def test_set_must_cover_all_members_and_respect_scope(tmp_path: Path) -> None:
    note(tmp_path, "Patrol", [], kind="Sets")
    for n in [11, 12]:
        note(tmp_path, f"Guard {n}", [f"Army/{n} - Guard"], 'set: "[[Patrol]]"\n')
    row = match(tmp_path, listing("11-guard.png", "12-guard.png", scope="set"))[0]
    assert row["notes"] == ["Sets/Patrol.md"] and row["status"] == "matched"
    assert match(tmp_path, listing("11-guard.png", scope="set"))[0]["status"] == "review"
    assert match(tmp_path, listing("11-guard.png", "12-guard.png"))[0]["status"] == "review"


def test_import_deduplicates_pose_and_flags_bundle_only(tmp_path: Path) -> None:
    note(tmp_path, "Mystic", [], f"mmf_pose_ids: {{Casting: 11}}\nmmf_bundle: {URL}12\n")
    path = tmp_path / "owned.json"
    path.write_text(
        json.dumps(
            [
                {"title": "Casting", "owned": True, "url": URL + "11"},
                {"title": "Patrol", "owned": True, "url": URL + "12"},
            ]
        )
    )
    result = CliRunner().invoke(
        app, ["mmf-import", "--vault", str(tmp_path), "--library", str(path)]
    )
    assert result.exit_code == 0
    assert "Bundle reference" in result.output and "Mystic.md" in result.output
    assert [p.name for p in (tmp_path / "MMF").glob("*.md")] == ["Patrol.md"]


def test_reused_number_or_existing_pose_evidence_needs_review(tmp_path: Path) -> None:
    note(tmp_path, "Mystic", ["071 - Mystic", "071 - Wizard"])
    assert match(tmp_path, listing("071-mystic.jpg", "071-wizard.jpg"))[0]["status"] == "review"
    note(tmp_path, "Mystic", ["071 - Mystic"], "mmf_pose_ids: {Casting: 88}\n")
    assert match(tmp_path, listing("071-mystic.jpg", scope="pose"))[0]["status"] == "review"
    note(tmp_path, "Other", [], "mmf_id: 88\n")
    assert match(tmp_path, listing(identity=88))[0]["status"] == "review"


def test_alternate_views_require_the_original_label(tmp_path: Path) -> None:
    note(tmp_path, "Mystic", ["071 - Mystic"])
    assert match(tmp_path, listing("071-mystic.jpg", "071-mystic-1.jpg"))[0]["status"] == "matched"
    assert match(tmp_path, listing("071-mystic-1.jpg"))[0]["status"] == "review"
    assert match(tmp_path, listing("071-mystic.jpg", "071-other-1.jpg"))[0]["status"] == "review"


def test_source_category_is_not_a_folder(tmp_path: Path) -> None:
    note(tmp_path, "Mystic", ["071 - Mystic"], "source: patreon\n")
    assert match(tmp_path, listing("071-mystic.jpg"))[0]["status"] == "matched"


def test_member_creators_use_same_normalization_as_listings(tmp_path: Path) -> None:
    note(tmp_path, "Patrol", [], kind="Sets")
    path = note(tmp_path, "Guard", ["11 - Guard"], 'set: "[[Patrol]]"\n')
    row = listing("11-guard.png", scope="set")
    path.write_text(path.read_text().replace("Test Studio", "TEST-Studio"))
    assert match(tmp_path, row)[0]["status"] == "matched"
    path.write_text(path.read_text().replace("TEST-Studio", "Another Studio"))
    assert match(tmp_path, row)[0]["status"] == "review"


def test_nested_set_short_link_must_be_unique(tmp_path: Path) -> None:
    (tmp_path / "Sets").mkdir()
    note(tmp_path, "Patrol", [], kind="Sets/Army")
    note(tmp_path, "Guard", ["11 - Guard"], 'set: "[[Patrol]]"\n')
    row = listing("11-guard.jpg", scope="set")
    assert match(tmp_path, row)[0]["notes"] == ["Sets/Army/Patrol.md"]
    note(tmp_path, "Patrol", [], kind="Sets")
    assert match(tmp_path, row)[0]["status"] == "review"
    note(tmp_path, "Guard", ["11 - Guard"], 'set: "[[Sets/Army/Patrol]]"\n')
    assert match(tmp_path, row)[0]["status"] == "matched"


def test_historical_name_still_requires_gallery_evidence(tmp_path: Path) -> None:
    p = note(
        tmp_path, "Mystic", ["Sea/071 - Ocean Mage (Large)", "Sea/072 - Ocean Mage Running (Large)"]
    )
    p.write_text(p.read_text().replace("Test Studio", "Lord of the Print"))
    row = listing("071-ocean-mage-large.jpg")
    row["creator"] = "Rescale Miniatures"
    assert match(tmp_path, row)[0]["status"] == "review"
    row["gallery"] = [*row["gallery"], "072-ocean-mage-running-large.jpg"]
    assert match(tmp_path, row)[0]["status"] == "matched"
