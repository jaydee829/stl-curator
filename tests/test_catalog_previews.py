from pathlib import Path
from urllib.parse import urlparse
from urllib.request import url2pathname

from PIL import Image

from stl_curator.catalog_previews import PreviewCandidate, select_previews, stage_preview


def test_only_exact_item_and_pose_matches_are_eligible():
    item = PreviewCandidate("Mixed/Scout portrait.png", "item", "scout", caption="Front")
    running = PreviewCandidate("Mixed/Scout running.png", "pose", "scout", "run")
    guide = PreviewCandidate("Mixed/Scout assembly.pdf", "guide", "scout")
    candidates = [
        item,
        running,
        guide,
        PreviewCandidate("Mixed/Cover.jpg", "set", "scout"),
        PreviewCandidate("Mixed/Scout standing.jpg", "unknown", "scout", "stand"),
        PreviewCandidate("Mixed/Ranger standing.jpg", "pose", "ranger", "stand"),
        PreviewCandidate("Mixed/Wrong extension.txt", "pose", "scout", "stand"),
    ]

    selection = select_previews("scout", ["run", "stand"], candidates)

    assert selection.item == item
    assert selection.poses == {"run": running, "stand": None}
    assert selection.guides == (guide,)


def test_multiple_paths_for_one_pose_do_not_pick_by_order():
    a = PreviewCandidate("Run A.png", "pose", "scout", "run")
    b = PreviewCandidate("Run B.png", "pose", "scout", "run")

    assert select_previews("scout", ["run"], [a, b]).poses["run"] is None
    assert select_previews("scout", ["run"], [b, a]).poses["run"] is None
    assert select_previews("scout", ["run"], [a, a]).poses["run"] == a


def test_same_path_with_conflicting_evidence_is_not_embedded():
    candidates = [
        PreviewCandidate("Photo.png", "pose", "scout", "run"),
        PreviewCandidate("Photo.png", "item", "scout"),
        PreviewCandidate("Other.png", "pose", "scout", "run"),
        PreviewCandidate("Other.png", "guide", "scout"),
    ]

    result = select_previews("scout", ["run"], candidates)

    assert result.item is None
    assert result.poses == {"run": None}


def _roots(tmp_path):
    source = tmp_path / "Promo Art"
    vault = tmp_path / "Private Vault"
    cache = tmp_path / "My thumbs (#1)"
    note = vault / "models" / "test.md"
    source.mkdir()
    note.parent.mkdir(parents=True)
    return source, vault, cache, note


def test_stages_small_webp_with_resolving_file_uri_and_preserves_source(tmp_path):
    source, vault, cache, note = _roots(tmp_path)
    photo = source / "Test sculpt (front).png"
    Image.new("RGB", (900, 450), "blue").save(photo)
    original = photo.read_bytes()
    candidate = PreviewCandidate(photo.name, "item", "scout", caption="Front")

    result = stage_preview(
        candidate, source_root=source, cache_root=cache, vault_root=vault, note_path=note
    )

    assert result.reason is None
    assert result.caption == "Front"
    assert result.embed and result.link
    uri = result.embed.split("](", 1)[1][:-1]
    assert result.uri == uri
    assert "%20" in uri and "%23" in uri and "%28" in uri
    assert result.link == f"[Open preview]({uri})"
    target = Path(url2pathname(urlparse(uri).path))
    assert target.is_relative_to(cache)
    with Image.open(target) as thumb:
        assert (thumb.format, thumb.size) == ("WEBP", (512, 256))
    assert photo.read_bytes() == original
    assert (
        stage_preview(
            candidate, source_root=source, cache_root=cache, vault_root=vault, note_path=note
        )
        == result
    )
    assert list(cache.rglob("*.webp")) == [target]
    assert not list(vault.rglob("*.webp"))


def test_missing_or_ineligible_preview_never_creates_an_embed(tmp_path):
    source, vault, cache, note = _roots(tmp_path)
    fake_image = source / "Actually archive.png"
    fake_image.write_bytes(b"PK\x03\x04not an image")
    for candidate in [
        None,
        PreviewCandidate("missing.png", "item", "scout"),
        PreviewCandidate("Guide.png", "guide", "scout"),
        PreviewCandidate(fake_image.name, "item", "scout"),
        PreviewCandidate("../other.png", "item", "scout"),
        PreviewCandidate("C:/other.png", "item", "scout"),
    ]:
        result = stage_preview(
            candidate, source_root=source, cache_root=cache, vault_root=vault, note_path=note
        )
        assert result.reason
        assert result.embed is None and result.link is None

    assert not cache.exists()


def test_staging_refuses_source_escape_and_in_vault_cache(tmp_path):
    source, vault, cache, note = _roots(tmp_path)
    art = tmp_path / "outside.png"
    Image.new("RGB", (8, 8)).save(art)
    link = source / "symlink.png"
    try:
        link.symlink_to(art)
    except OSError:
        # Non-developer Windows sessions may lack symlink privileges.
        link = None
    if link is not None:
        result = stage_preview(
            PreviewCandidate(link.name, "item", "scout"),
            source_root=source,
            cache_root=cache,
            vault_root=vault,
            note_path=note,
        )
        assert result.embed is None and "outside" in result.reason

    photo = source / "inside.png"
    Image.new("RGB", (8, 8)).save(photo)
    result = stage_preview(
        PreviewCandidate(photo.name, "item", "scout"),
        source_root=source,
        cache_root=vault / "thumbs",
        vault_root=vault,
        note_path=note,
    )
    assert result.embed is None and "outside" in result.reason
    assert not (vault / "thumbs").exists()


def test_large_source_is_rejected_before_decode(tmp_path):
    source, vault, cache, note = _roots(tmp_path)
    photo = source / "Very Large.png"
    with photo.open("wb") as stream:
        stream.truncate(16 * 1024 * 1024 + 1)

    result = stage_preview(
        PreviewCandidate(photo.name, "item", "scout"),
        source_root=source,
        cache_root=cache,
        vault_root=vault,
        note_path=note,
    )

    assert result.embed is None
    assert result.reason and "byte limit" in result.reason
    assert not cache.exists()


def test_reserved_windows_names_are_not_preview_evidence():
    photo = PreviewCandidate("NUL.png", "item", "scout")
    assert select_previews("scout", [], [photo]).item is None
