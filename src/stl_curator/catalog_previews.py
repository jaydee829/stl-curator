"""Conservative promo art selection and local staging for catalog notes.

This is deliberately independent of the legacy group-wide thumbnail heuristic.
Callers must provide explicit item and pose evidence; the filename and folder
alone do not tell us what an image depicts.
"""

from __future__ import annotations

import hashlib
import io
import re
import tempfile
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Literal

from PIL import Image, ImageOps

_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP")
_GUIDE_EXTENSIONS = _IMAGE_EXTENSIONS | {".pdf", ".md", ".txt"}
_CACHE_NAME = "catalog-previews"
_MAX_SOURCE_BYTES = 16 * 1024 * 1024
_MAX_SOURCE_PIXELS = 16_000_000
_MAX_THUMB_BYTES = 256 * 1024
_MAX_CACHE_ENTRIES = 1024
_THUMB_SIDE = 512
_RESERVED_DEVICE = re.compile(r"(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", re.IGNORECASE)
_KIND = Literal["item", "pose", "guide", "set", "unknown"]


@dataclass(frozen=True)
class PreviewCandidate:
    """Explicit evidence for a path relative to the extracted source root."""

    path: str
    kind: _KIND
    item_id: str | None = None
    pose_id: str | None = None
    caption: str | None = None
    set_id: str | None = None


@dataclass(frozen=True)
class PreviewSelection:
    """None in an item/pose slot means the available evidence was inconclusive."""

    item: PreviewCandidate | None
    poses: dict[str, PreviewCandidate | None]
    guides: tuple[PreviewCandidate, ...]


@dataclass(frozen=True)
class StagedPreview:
    uri: str | None = None
    embed: str | None = None
    link: str | None = None
    caption: str | None = None
    set_id: str | None = None
    reason: str | None = None


def _relative_art_path(value: str) -> PurePosixPath | None:
    # Inventory paths may use Windows separators even in a non-Windows pilot.
    path = PurePosixPath(value.replace("\\", "/"))
    if (
        not path.parts
        or path.is_absolute()
        or PureWindowsPath(value).drive
        or any(
            part.endswith((".", " "))
            or re.search(r'[<>:"|?*]', part)
            or _RESERVED_DEVICE.fullmatch(part.split(".", 1)[0].rstrip())
            for part in path.parts
        )
        or any(ord(c) < 32 for c in value)
    ):
        return None
    return path


def _is_image_preview(candidate: PreviewCandidate, path: PurePosixPath) -> bool:
    return (
        bool(candidate.item_id)
        and (
            (candidate.kind == "item" and candidate.pose_id is None)
            or (candidate.kind == "pose" and bool(candidate.pose_id))
        )
        and path.suffix.lower() in _IMAGE_EXTENSIONS
    )


def select_previews(
    item_id: str, pose_ids: Iterable[str], candidates: Iterable[PreviewCandidate]
) -> PreviewSelection:
    """Select one exact match for each independent slot, with guides kept separate.

    Exact duplicate evidence is harmless. If evidence assigns one path to
    multiple roles, or names multiple paths for a slot, leave that slot empty.
    """
    by_path: dict[str, set[tuple[PreviewCandidate, PurePosixPath]]] = defaultdict(set)
    for candidate in candidates:
        if path := _relative_art_path(candidate.path):
            by_path[path.as_posix().casefold()].add((candidate, path))

    choices: dict[str | None, list[PreviewCandidate]] = defaultdict(list)
    uncertain: set[str | None] = set()
    guides = []
    for entries in by_path.values():
        for candidate, path in entries:
            if not item_id or candidate.item_id != item_id:
                continue
            if candidate.kind == "guide" and path.suffix.lower() in _GUIDE_EXTENSIONS:
                if len(entries) == 1:
                    guides.append(candidate)
            elif _is_image_preview(candidate, path):
                if len(entries) == 1:
                    choices[candidate.pose_id].append(candidate)
                else:
                    uncertain.add(candidate.pose_id)

    def unique(pose_id: str | None) -> PreviewCandidate | None:
        matches = choices[pose_id]
        return matches[0] if len(matches) == 1 and pose_id not in uncertain else None

    return PreviewSelection(
        unique(None),
        {pose_id: unique(pose_id) for pose_id in pose_ids if pose_id},
        tuple(sorted(guides, key=lambda guide: guide.path)),
    )


def _thumbnail(art_path: Path) -> bytes:
    if not art_path.is_file():
        raise ValueError("Preview source is missing or not a regular file.")
    with art_path.open("rb") as stream:
        source = stream.read(_MAX_SOURCE_BYTES + 1)
    if len(source) > _MAX_SOURCE_BYTES:
        raise ValueError("Preview source exceeds the byte limit.")

    output = io.BytesIO()
    with Image.open(io.BytesIO(source), formats=_IMAGE_FORMATS) as image:
        if image.width * image.height > _MAX_SOURCE_PIXELS:
            raise ValueError("Preview source exceeds the pixel limit.")
        if getattr(image, "n_frames", 1) != 1:
            raise ValueError("Animated preview sources are unsupported.")
        oriented = ImageOps.exif_transpose(image)
        oriented.thumbnail((_THUMB_SIDE, _THUMB_SIDE), Image.Resampling.LANCZOS)
        mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
        oriented.convert(mode).save(output, "WEBP", quality=80)

    thumbnail = output.getvalue()
    if len(thumbnail) > _MAX_THUMB_BYTES:
        raise ValueError("Preview thumbnail exceeds the byte limit.")
    return thumbnail


def _stage_asset(directory: Path, thumbnail: bytes) -> Path:
    name = f"{hashlib.sha256(thumbnail).hexdigest()}.webp"
    target = directory / name
    if target.resolve() != target:
        raise ValueError("Preview cache target must not be a symlink.")
    directory.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if not target.is_file():
            raise ValueError("Preview cache target is not a regular file.")
        with target.open("rb") as stream:
            if stream.read(_MAX_THUMB_BYTES + 1) == thumbnail:
                return target
        raise ValueError("Existing thumbnail differs from its content-addressed name.")
    # Bound growth without enumerating the source library or evicting any files.
    if (
        sum(1 for entry in directory.iterdir() if re.fullmatch(r"[a-f0-9]{64}\.webp", entry.name))
        >= _MAX_CACHE_ENTRIES
    ):
        raise ValueError("Preview cache is full.")
    # Close the temporary before renaming (Windows can't rename an open tempfile).
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            temp = Path(stream.name)
            stream.write(thumbnail)
        temp.replace(target)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    return target


def stage_preview(
    candidate: PreviewCandidate | None,
    *,
    source_root: Path,
    cache_root: Path,
    vault_root: Path,
    note_path: Path,
) -> StagedPreview:
    """Stage a selected preview for a local vault; don't move or modify originals.

    Use a dedicated, ignored cache outside the source and vault trees, such as
    the repository's ignored `thumbs/`. The caller should serialize staging
    for a strict aggregate cap. External file URIs are host-local; whether an
    Obsidian client renders one inline depends on that client's local settings.
    """
    if candidate is None:
        return StagedPreview(reason="No unambiguous preview.")
    path = _relative_art_path(candidate.path)
    set_image = (
        candidate.kind == "set"
        and candidate.set_id
        and candidate.item_id is None
        and candidate.pose_id is None
        and path
        and path.suffix.lower() in _IMAGE_EXTENSIONS
    )
    if path is None or not (set_image or _is_image_preview(candidate, path)):
        return StagedPreview(reason="Preview is not an eligible local item, pose or set image.")

    try:
        if any(
            root.drive.startswith("\\\\")
            for root in (source_root, vault_root, cache_root, note_path)
        ):
            raise ValueError("Preview staging requires local paths.")
        source = source_root.resolve(strict=True)
        vault = vault_root.resolve(strict=True)
        cache = cache_root.resolve() / _CACHE_NAME
        if not note_path.resolve().is_relative_to(vault):
            raise ValueError("Note is outside the vault.")
        if cache.resolve() != cache or cache.is_relative_to(vault) or cache.is_relative_to(source):
            raise ValueError("Preview cache must be outside the vault and source.")
        art_path = (source / path).resolve(strict=True)
        if not art_path.is_relative_to(source):
            raise ValueError("Preview source is outside its approved source directory.")
        target = _stage_asset(cache, _thumbnail(art_path))
        uri = target.as_uri()
    except ValueError as error:
        return StagedPreview(reason=str(error))
    except (OSError, RuntimeError, SyntaxError, Image.DecompressionBombError):
        return StagedPreview(reason="Preview could not be read or staged.")

    return StagedPreview(
        uri=uri,
        embed=f"![Preview]({uri})",
        link=f"[Open preview]({uri})",
        caption=candidate.caption,
    )
