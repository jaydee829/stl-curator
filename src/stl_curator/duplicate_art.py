"""Compare reviewer-supplied artwork across repeated catalog titles."""

import re
from collections import defaultdict
from collections.abc import Mapping
from hashlib import sha256
from itertools import combinations, product

from PIL import Image, ImageChops, ImageOps, ImageStat

from .mmf_triage import _key


def _preview(image: Image.Image) -> tuple[bytes, Image.Image]:
    rgba = ImageOps.exif_transpose(image).convert("RGBA")
    digest = sha256(str(rgba.size).encode() + rgba.tobytes()).digest()
    # Compare visible color on a shared background without stretching the subject.
    small = ImageOps.pad(rgba, (64, 64), color=(0, 0, 0, 0))
    background = Image.new("RGBA", small.size, "white")
    background.alpha_composite(small)
    return digest, background.convert("RGB")


def title_artwork(notes: Mapping[str, dict], images: Mapping[str, Image.Image]) -> list[dict]:
    """Select artwork pairs for inspection, keeping every repeated-title candidate.

    Args:
        notes: Note IDs mapped to title, optional kind and a list of image IDs.
        images: Decodable stills by opaque ID. Omit unavailable images.

    Returns:
        One row per pair, with note IDs, selected image IDs, status and mean
        absolute thumbnail channel difference (0 to 255). Even identical pixels
        can reflect shared promotional art. No result assigns model identity.
    """
    groups = defaultdict(list)
    for k, note in sorted(notes.items()):
        title = _key(note.get("title") or "")
        if title and note.get("kind") not in {"index", "set", "release", "bundle"}:
            groups[title].append(k)

    rows = []
    for keys in groups.values():
        if len(keys) < 2:
            continue
        available = {
            k: sorted({i for i in notes[k].get("images", []) if i in images}) for k in keys
        }
        previews = {i: _preview(images[i]) for i in set().union(*available.values())}
        for left, right in combinations(keys, 2):
            a, b = available[left], available[right]
            pair = [left, right]
            if not a or not b:
                rows.append(
                    {
                        "notes": pair,
                        "images": [a[0] if a else None, b[0] if b else None],
                        "status": "missing",
                        "distance": None,
                    }
                )
                continue
            scores = []
            for x, y in product(a, b):
                dx, px = previews[x]
                dy, py = previews[y]
                diff = ImageStat.Stat(ImageChops.difference(px, py))
                scores.append((dx != dy, sum(diff.mean) / 3, x, y))
            different, distance, x, y = min(scores)
            rows.append(
                {
                    "notes": pair,
                    "images": [x, y],
                    "status": "compare" if different else "same_pixels",
                    "distance": distance,
                }
            )
    return rows


def mmf_artwork_retry(url: str) -> str | None:
    """Suggest a direct MMF artwork URL after a double-encoded space failed.

    No network access. Retain the original URL and verify the returned image.
    """
    if url.startswith("https://images2.myminifactory.com/") and url.endswith("@webp"):
        url = url[:-5].partition("/plain/")[2]
    if "%2520" not in url or not re.fullmatch(
        r"https://assets\.myminifactory\.com/object-images/[A-Za-z0-9_-]+/images/(?:[A-Za-z0-9_.()-]|%2520|%20)+\.(?:png|jpe?g|webp)",
        url,
        re.IGNORECASE | re.ASCII,
    ):
        return None
    return url.replace("%2520", "%20")
