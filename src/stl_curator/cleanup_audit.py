"""Report private cleanup evidence without modifying checkouts, refs or pilot files."""

import argparse
import hashlib
import json
import os
import stat
import subprocess
from pathlib import Path

from .catalog_command import _ordinary_chain


def branch_evidence(refs: dict[str, str], merged: list[dict]) -> dict[str, int]:
    """Match exact merged heads, including squash merges, against a local snapshot."""
    return {
        row["headRefName"]: row["number"]
        for row in merged
        if row["mergedAt"]
        and row["isCrossRepository"] is False
        and row["baseRefName"] == "main"
        and row["headRefName"] != "main"
        and refs.get(row["headRefName"]) == row["headRefOid"]
        and row["headRefOid"]
    }


def _digest(path: Path) -> bytes:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").digest()


def compare_copy(copy: Path, retained: Path) -> dict:
    """Check candidate files against independent retained files at the same paths."""
    for folder in (copy, retained):
        _ordinary_chain(folder.absolute())
        if not folder.is_dir():
            raise ValueError(f"Expected a folder: {folder}")
    copy, retained = copy.resolve(), retained.resolve()
    if copy.is_relative_to(retained) or retained.is_relative_to(copy):
        raise ValueError("Select separate, non-overlapping folders.")
    missing, different, blocked = [], [], []
    matched = 0
    pending = [copy]
    while pending:
        for path in pending.pop().iterdir():
            name = path.relative_to(copy).as_posix()
            target = retained / name
            info = path.lstat()
            if (
                path.name.casefold() == ".git"
                or stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & 0x400
            ):
                blocked.append(name)
            elif stat.S_ISDIR(info.st_mode):
                pending.append(path)
            elif not stat.S_ISREG(info.st_mode):
                blocked.append(name)
            else:
                try:
                    _ordinary_chain(target)
                except (ValueError, NotADirectoryError):
                    blocked.append(name)
                    continue
                if not target.is_file():
                    missing.append(name)
                elif path.samefile(target):
                    blocked.append(name)
                elif info.st_size != target.stat().st_size or _digest(path) != _digest(target):
                    different.append(name)
                else:
                    matched += 1
    return {
        "matched": matched,
        "different": sorted(different),
        "missing": sorted(missing),
        "blocked": sorted(blocked),
    }


def repository_report(repo: Path, merged: list[dict]) -> dict:
    """List checked-out refs, ignored data and exact PR head matches for human review."""

    def git(root: Path, *args: str) -> str:
        return os.fsdecode(
            subprocess.check_output(["git", "--no-optional-locks", "-C", str(root), *args])
        )

    trees = []
    for record in git(repo, "worktree", "list", "--porcelain", "-z").split("\0\0"):
        if not record:
            continue
        fields = dict(field.partition(" ")[::2] for field in record.split("\0"))
        row: dict = fields
        root = Path(fields["worktree"])
        if root.is_dir() and (root / ".git").exists() and "bare" not in row:
            row["status"] = git(
                root, "status", "--porcelain", "--ignored", "--untracked-files=normal"
            ).splitlines()
        else:
            row["unavailable"] = True
        trees.append(row)
    report = {
        "worktrees": trees,
        "stashes": git(repo, "stash", "list", "--format=%gd").splitlines(),
    }
    for label, prefix in (("local", "refs/heads/"), ("tracking", "refs/remotes/origin/")):
        rows = git(repo, "for-each-ref", "--format=%(refname) %(objectname)", prefix)
        refs = dict(line.removeprefix(prefix).split(" ", 1) for line in rows.splitlines())
        matches = branch_evidence(refs, merged)
        report[label] = [
            {"branch": key, "tip": tip, "merged_pr": matches.get(key)} for key, tip in refs.items()
        ]
    return report


def main() -> None:
    """Print a private JSON report for one clone or a pair of folders."""
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--git", nargs=2, type=Path, metavar=("CLONE", "MERGED_JSON"))
    mode.add_argument("--compare", nargs=2, type=Path, metavar=("COPY", "RETAINED"))
    args = parser.parse_args()
    if args.git:
        repo, data = args.git
        result = repository_report(repo, json.loads(data.read_bytes()))
    else:
        result = compare_copy(*args.compare)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
