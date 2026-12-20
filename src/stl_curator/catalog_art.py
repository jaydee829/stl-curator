"""Scoped set artwork discovery and evidence validation."""

import re
import stat
from pathlib import Path

from stl_curator.catalog_inventory import _linked
from stl_curator.catalog_previews import _IMAGE_EXTENSIONS, _relative_art_path

_GROUP = re.compile(
    r"(?:^|[ ._-])group[ ._-]?pres(?:entation)?(?:[ ._-]?nam(?:ing|es))?"
    r"(?:vertical(?:webready)?)?(?:$|[ ._-])",
    re.IGNORECASE,
)
_GUIDE = re.compile(r"manual|guide|instruction|assembly", re.IGNORECASE)


def group_art(name: str) -> bool:
    """Recognize group presentation sheets, excluding guides and individual images."""
    path = Path(name)
    return bool(
        path.suffix.lower() in _IMAGE_EXTENSIONS
        and _GROUP.search(path.stem)
        and not _GUIDE.search(path.stem)
    )


def root_image(root: Path, name: str) -> dict | None:
    """Read metadata only for a single ordinary image directly in the store root."""
    path = _relative_art_path(name)
    if not path or path.name != name or path.suffix.lower() not in _IMAGE_EXTENSIONS:
        return None
    try:
        info = (root / name).lstat()
    except OSError:
        return None
    if not stat.S_ISREG(info.st_mode) or _linked(info):
        return None
    return {"path": name, "size": info.st_size, "mtime_ns": info.st_mtime_ns, "kind": "image"}


def root_candidates(root: Path) -> list[dict]:
    """List potential release art for review without scanning model directories."""
    return [
        image
        for p in sorted(root.iterdir())
        if group_art(p.name) and (image := root_image(root, p.name))
    ]
