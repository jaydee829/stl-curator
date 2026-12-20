"""Offline owned library synchronization."""

import json
from pathlib import Path

import frontmatter
import pytest
import typer
from typer.testing import CliRunner

from stl_curator.mmf import register

app = typer.Typer(callback=lambda: None)
register(app)
url = "https://www.myminifactory.com/object/3d-print-ship-42"


def _invoke(tmp_path: Path, *flags: str, success: bool = True) -> str:
    source = next(tmp_path.glob("library.*"))
    result = CliRunner().invoke(
        app, ["mmf-import", "--library", str(source), "--vault", str(tmp_path / "vault"), *flags]
    )
    assert (result.exit_code == 0) == success, (result.output, result.exception)
    return result.output


def test_private_library_repeat_and_rename(tmp_path: Path) -> None:
    library = tmp_path / "library.csv"
    library.write_text(
        f"title,creator,url,owned\n../../Fleet [[link]],Designer,{url}?campaign=1,true\n"
        f"Ship,Designer,{url},true\nWishlist,Other,{url}1,false\n",
        encoding="utf-8-sig",
    )
    vault = tmp_path / "vault"
    assert "Would create 1" in _invoke(tmp_path, "--dry-run")
    assert not vault.exists()
    assert "Created 1" in _invoke(tmp_path)
    (note,) = (vault / "MMF").glob("*.md")
    post = frontmatter.load(str(note))
    assert post["mmf_id"] == 42 and post["status"] == "local-unverified"
    assert post["creator"] == "Designer" and post["mmf"] == url
    assert "[[link]]" not in post.content
    renamed = note.rename(note.with_name("My ship.md"))
    edited = renamed.read_bytes() + b"\nMy changes"
    renamed.write_bytes(edited)
    library.write_text(f"title,url,owned\nNew title,{url.replace('ship', 'new')},true\n")
    assert "Created 0" in _invoke(tmp_path)
    assert list(renamed.parent.iterdir()) == [renamed] and renamed.read_bytes() == edited


def test_local_and_bundle_links_are_not_download_evidence(tmp_path: Path) -> None:
    models = tmp_path / "vault" / "Models"
    models.mkdir(parents=True)
    original = f"---\nmmf: {url.replace('ship', 'bundle')}\n---\n# One component\n"
    note = models / "Component.md"
    note.write_text(original)
    (models / "Other.md").write_text("---\nmmf_id: 43\n---\n")
    (tmp_path / "library.json").write_text(
        json.dumps(
            [
                {"title": "Bundle", "mmf": url, "owned": True},
                {"title": "Other", "mmf": url[:-1] + "3", "owned": True},
                {"title": "Component", "mmf": url[:-1] + "4", "owned": True},
            ]
        )
    )
    output = _invoke(tmp_path)
    assert "Created 1" in output and "Component.md" in output and "Other.md" in output
    (stub,) = (models.parent / "MMF").glob("*.md")
    assert frontmatter.load(str(stub))["mmf_id"] == 44
    assert note.read_text() == original


@pytest.mark.parametrize(
    "invalid",
    [
        {"mmf": url.replace(".com/", ".com.evil/"), "owned": True},
        {"mmf": "https://myminifactory.com/users/designer-42", "owned": True},
        {"mmf": url + "#](file:///a)", "owned": True},
        {"mmf": url + "1"},
        {"mmf": url + "1", "owned": "nope"},
    ],
)
def test_preflight_before_any_write(tmp_path: Path, invalid: dict) -> None:
    (tmp_path / "library.json").write_text(
        json.dumps(
            [
                {"title": "Ship", "mmf": url, "owned": True},
                {"title": "Bad", **invalid},
            ]
        )
    )
    _invoke(tmp_path, success=False)
    assert not (tmp_path / "vault").exists()


def test_reject_linked_destination(tmp_path: Path) -> None:
    (tmp_path / "library.json").write_text(
        json.dumps([{"title": "Ship", "mmf": url, "owned": True}])
    )
    vault = tmp_path / "vault"
    vault.mkdir()
    destination = tmp_path / "source"
    destination.mkdir()
    try:
        (vault / "MMF").symlink_to(destination, target_is_directory=True)
    except OSError:
        pytest.skip("Cannot create symlink on this platform")
    _invoke(tmp_path, success=False)
    assert not list(destination.iterdir())
