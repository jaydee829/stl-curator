"""Artwork comparisons are review evidence independent of catalog identity."""

from PIL import Image

from stl_curator.duplicate_art import title_artwork


def test_all_pairs_and_missing_art() -> None:
    notes = {k: {"title": "Giant_Rats", "images": [k]} for k in "abc"}
    notes["a"]["title"] = "Giant Rats"
    notes["d"] = {"title": "Giant Rats", "kind": "set", "images": ["a"]}
    notes["e"] = {"title": "Giant Rats Pose 2", "images": ["a"]}
    art = Image.new("RGB", (16, 16), "red")
    rows = title_artwork(notes, {"a": art, "b": art.copy()})
    assert [r["status"] for r in rows] == ["same_pixels", "missing", "missing"]
    assert rows[1]["notes"] == ["a", "c"]
    assert rows[1]["images"] == ["a", None]


def test_best_pair_and_transparency() -> None:
    notes = {
        "a": {"title": "Hut", "images": ["other", "preview"]},
        "b": {"title": "Hut", "images": ["cover"]},
    }
    cover = Image.new("RGB", (48, 48), "blue")
    art = {
        "other": Image.new("RGB", (48, 48), "red"),
        "preview": cover.resize((96, 96)),
        "cover": cover,
    }
    (row,) = title_artwork(notes, art)
    assert row["images"] == ["preview", "cover"]
    assert row["status"] == "compare" and row["distance"] == 0
    art["preview"] = cover.convert("RGBA")
    art["preview"].putalpha(0)
    assert title_artwork(notes, art)[0]["distance"] > 0
