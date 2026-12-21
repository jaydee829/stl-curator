"""Project identity checks use real relative paths and synthetic meshes."""

import json
import struct
from pathlib import Path

import numpy as np
import pytest
from typer.testing import CliRunner

from stl_curator.cli import app
from stl_curator.duplicate_geometry import _STL


def _project(tri: np.ndarray, name: bytes = b"Captain.stl") -> bytes:
    head = bytearray(726)
    struct.pack_into("<4I", head, 0, 0xAB231243, 1, 446, 412)
    struct.pack_into("<4I", head, 412, 400, 300, 444, 2)
    head[446 : 446 + len(name)] = name
    struct.pack_into("<2I", head, 718, len(head), tri.nbytes)
    return bytes(head) + tri.tobytes()


def _stl(mesh: np.ndarray) -> bytes:
    faces = np.zeros(len(mesh), dtype=_STL)
    faces["xyz"] = mesh
    return bytes(80) + struct.pack("<I", len(mesh)) + faces.tobytes()


def test_project_review_uses_embedded_name_and_preserves_scale(tmp_path: Path) -> None:
    store = tmp_path / "store"
    store.mkdir()
    tri = np.random.default_rng(0).normal(size=(200, 3, 3)).astype("<f4")
    (store / "Captain.stl").write_bytes(_stl(tri))
    (store / "Captain_med.chitubox").write_bytes(_project(tri * 0.5 + 2))
    (store / "Other.chitubox").write_bytes(_project(tri))
    (store / "Captain.chitubox").write_bytes(_project(tri * np.array([-1, 1, 1], dtype="<f4")))
    (store / "Broken.chitubox").write_bytes(b"bad")
    (store / "Unrelated.chitubox").write_bytes(_project(tri, b"../Captain.stl"))
    owners = tmp_path / "owners.json"
    owners.write_text(json.dumps({p.name: p.stem for p in store.iterdir()}))
    result = CliRunner().invoke(
        app, ["project-review", "--store-root", str(store), "--owners", str(owners)]
    )
    assert result.exit_code == 0, result.output
    rows = {r["project"]: r for r in json.loads(result.stdout)["projects"]}
    assert rows["Captain_med.chitubox"]["scale"] == pytest.approx(0.5)
    assert rows["Captain_med.chitubox"]["status"] == "scaled"
    assert rows["Other.chitubox"]["status"] == "same"
    assert rows["Captain.chitubox"]["status"] == "inconclusive"
    assert rows["Broken.chitubox"]["status"] == "unavailable"
    assert rows["Unrelated.chitubox"]["status"] == "unresolved"
    assert (store / "Captain.stl").read_bytes() == _stl(tri)


def test_reviewed_versions_do_not_override_creators_or_cross_folders() -> None:
    from stl_curator.creators import canonical_creator, version_credits

    owners = {
        "A/Knight_v4.chitubox": "a",
        "A/Knight v5 1.stl": "b",
        "A/Knight_v6_supported.stl": "c",
        "B/Knight_v6.stl": "d",
        "A/Knight Pose 2.stl": "e",
    }
    assert canonical_creator("HeroForge") == "Hero Forge"
    assert canonical_creator("HeroForge / Other") == "HeroForge / Other"
    assert version_credits(owners, {"a": "HeroForge"}) == [
        {"creator": "Hero Forge", "confirmed": ["a"], "suggest": ["b", "c"]}
    ]
    assert not version_credits(owners, {"a": "HeroForge", "c": "Other"})
    assert not version_credits(owners, {})


def test_project_fallback_and_ambiguous_names(tmp_path: Path) -> None:
    from stl_curator.project_review import review_projects

    tri = np.random.default_rng(29).normal(size=(100, 3, 3)).astype("<f4")
    for name in ["Sea_Knight.stl", "Sea Knight.stl"]:
        (tmp_path / name).write_bytes(_stl(tri))
    (tmp_path / "Knight.chitubox").write_bytes(_project(tri, b"Sea Knight.stl"))
    head = bytearray(444)
    data = struct.pack("<HH", 0x20, 0x3000 + 3999) * 30
    struct.pack_into("<4I", head, 0, 0xAB231243, 2, 444 + len(data), 412)
    struct.pack_into("<4I", head, 412, 400, 300, 444, len(data))
    (tmp_path / "Group.chitubox").write_bytes(head + data)
    group, knight = review_projects(tmp_path, {p.name: p.stem for p in tmp_path.iterdir()})
    assert group["preview"] == "thumbnail" and group["status"] == "unresolved"
    assert len(knight["candidates"]) == 2 and knight["status"] == "unresolved"


def test_mmf_retry_only_fixes_double_encoded_spaces() -> None:
    from stl_curator.duplicate_art import mmf_artwork_retry

    plain = "https://assets.myminifactory.com/object-images/abc/images/Red%2520Knight.jpg"
    assert mmf_artwork_retry(
        "https://images2.myminifactory.com/insecure/plain/" + plain + "@webp"
    ) == plain.replace("%2520", "%20")
    assert mmf_artwork_retry(plain.replace("%2520", "%252F")) is None
    assert mmf_artwork_retry(plain + "?signature=abc") is None
    assert mmf_artwork_retry(plain.replace(".com/", ".com.example/")) is None


def test_text_stl_and_confirmed_credits(tmp_path: Path) -> None:
    import trimesh

    store = tmp_path / "assets"
    store.mkdir()
    tri = np.random.default_rng(1).normal(size=(120, 3, 3)).astype("<f4")
    mesh = trimesh.Trimesh(tri.reshape(-1, 3), np.arange(360).reshape(-1, 3), process=False)
    text = mesh.export(file_type="stl_ascii")
    assert isinstance(text, str)
    (store / "Guard v5 1.stl").write_text(text, encoding="ascii")
    (store / "Guard_v5_1.chitubox").write_bytes(_project(tri, b"Guard v5 1.stl"))
    (store / "Guard_v4.stl").write_bytes(_stl(tri))
    owners = tmp_path / "owners.json"
    owners.write_text(
        json.dumps({p.name: "v4" if "v4" in p.name else "v5" for p in store.iterdir()})
    )
    credits = tmp_path / "credits.json"
    credits.write_text(json.dumps({"confirmed": {"v4": {"creator": "HeroForge"}}}))
    result = CliRunner().invoke(
        app,
        [
            "project-review",
            "--store-root",
            str(store),
            "--owners",
            str(owners),
            "--credits",
            str(credits),
        ],
    )
    assert result.exit_code == 0, result.output
    report = json.loads(result.stdout)
    assert report["projects"][0]["status"] == "same"
    assert report["version_credits"] == [
        {"creator": "Hero Forge", "confirmed": ["v4"], "suggest": ["v5"]}
    ]
