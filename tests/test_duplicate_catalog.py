"""Catalog comparisons must preserve distinctions between files, notes, and releases."""

from stl_curator.duplicate_catalog import catalog_groups


def test_archive_and_loose_sets_require_every_file_and_retain_sources() -> None:
    notes = {
        "A": {"title": "Knight", "files": ["a.stl", "a2.stl"], "release_ids": [7]},
        "B": {"title": "Rider", "files": ["kit.zip!b.stl"], "release_ids": [8]},
        "C": {"title": "Knight", "files": ["a.stl", "unknown.stl"], "release_ids": [7]},
        "D": {"title": "Knight", "files": ["a.stl", "other.stl"], "release_ids": [7]},
    }
    digests = {"a.stl": "x", "a2.stl": "x", "kit.zip!b.stl": "x", "other.stl": "y"}
    result = catalog_groups(notes, digests, [])
    assert len(result) == 1
    assert result[0]["notes"] == ["A", "B"]
    assert result[0]["type"] == "identical_files"
    assert result[0]["sources"]["A"]["files"] == ["a.stl", "a2.stl"]
    assert result[0]["sources"]["B"]["release_ids"] == [8]
    assert result[0]["review_only"]


def test_base_only_and_shared_release_do_not_match() -> None:
    notes = {
        "A": {"title": "Rook", "files": ["a/base_1.stl"], "release_ids": [7]},
        "B": {"title": "Pawn", "files": ["b/Base.stl"], "release_ids": [7]},
        "C": {"title": "Pawn", "kind": "release", "mmf_ids": [7]},
    }
    assert not catalog_groups(notes, {"a/base_1.stl": "base", "b/Base.stl": "base"}, [])


def test_common_standalone_listing_is_distinct_from_shared_pose() -> None:
    notes = {
        "A": {"title": "Knight", "mmf_ids": [11]},
        "B": {"title": "Knight Alternate Name", "mmf_ids": [11], "files": ["local.stl"]},
        "C": {"title": "Knight Collection", "mmf_ids": [11, 12]},
    }
    result = catalog_groups(notes, {}, [])
    assert [(r["type"], r["notes"]) for r in result] == [("listing", ["A", "B"])]


def test_metadata_match_respects_creator_pose_and_listing_conflicts() -> None:
    notes = {
        "A": {"title": "Knight Pose 2", "creator": "Studio", "files": ["a.stl"]},
        "B": {"title": "Knight Pose 2 (Presupported)", "creator": "STUDIO", "mmf_ids": [2]},
        "C": {"title": "Knight Pose 2", "creator": "Elsewhere"},
        "D": {"title": "Knight Pose 1", "creator": "Studio"},
        "E": {"title": "Knight Pose 2", "creator": "Studio", "mmf_ids": [5]},
    }
    result = catalog_groups(notes, {}, [])
    assert [(r["type"], r["notes"]) for r in result] == [
        ("title_creator", ["A", "B"]),
        ("title_creator", ["A", "E"]),
    ]


def test_geometry_needs_complete_mesh_evidence_and_compatible_identity() -> None:
    notes = {
        "A": {"title": "Knight", "creator": "Studio", "files": ["a.stl", "shield.obj", "base.stl"]},
        "B": {"title": "Knight", "creator": "Studio", "files": ["b.stl", "shield2.obj"]},
        "C": {"title": "Knight", "creator": "Other", "files": ["b.stl", "shield2.obj"]},
        "D": {
            "title": "Knight",
            "creator": "Studio",
            "files": ["c.stl", "shield.obj", "extra.stl"],
        },
        "E": {"title": "Knight Pose 2", "creator": "Studio", "files": ["b.stl", "shield2.obj"]},
    }
    shapes = [{"paths": ["a.stl", "b.stl", "c.stl"]}]
    assert not catalog_groups(notes, {}, shapes)
    shapes.append({"paths": ["shield.obj", "shield2.obj"]})
    result = catalog_groups(notes, {}, shapes)
    assert [(r["type"], r["notes"]) for r in result] == [("geometry", ["A", "B"])]


def test_three_identical_notes_produce_one_group() -> None:
    notes = {k: {"title": "Bird", "files": [k + ".stl"]} for k in "abc"}
    results = catalog_groups(notes, {k + ".stl": "same" for k in notes}, [])
    assert [row["notes"] for row in results] == [["a", "b", "c"]]


def test_reused_mesh_without_other_geometry_is_not_a_shape_match() -> None:
    notes = {
        "a": {"title": "Bird", "files": ["a.stl", "one.lys"]},
        "b": {"title": "Bird", "files": ["b.stl", "two.lys"]},
    }
    assert not catalog_groups(notes, {"a.stl": "x", "b.stl": "x"}, [])


def test_renamed_high_detail_mesh_retains_distinct_acquisitions() -> None:
    notes = {
        "a": {"title": "First name", "files": ["one.stl"], "mmf_ids": [1]},
        "b": {"title": "Alias", "files": ["two.stl"], "mmf_ids": [2]},
    }
    paths = ["one.stl", "two.stl"]
    assert not catalog_groups(notes, {}, [{"paths": paths, "min_faces": 12}])
    result = catalog_groups(notes, {}, [{"paths": paths, "min_faces": 90000}])
    assert len(result) == 1 and result[0]["type"] == "geometry"
    assert result[0]["sources"]["a"]["mmf_ids"] == [1]
    assert result[0]["sources"]["b"]["mmf_ids"] == [2]


def test_renamed_multipart_and_fanout() -> None:
    notes = {
        str(i): {"title": f"Name {i}", "files": [f"{i}/robe.stl", f"{i}/head.stl"]}
        for i in range(10)
    }
    groups = [{"paths": [f"{i}/{part}.stl" for i in range(10)]} for part in ("robe", "head")]
    assert not catalog_groups(notes, {}, groups)
    pair = {k: notes[k] for k in ("1", "2")}
    small = [{"paths": g["paths"][1:3]} for g in groups]
    assert catalog_groups(pair, {}, small)[0]["type"] == "geometry"
    pair["1"]["files"] = ["1/robe.stl", "1/head.stl", "third.stl"]
    assert not catalog_groups(pair, {}, small)
