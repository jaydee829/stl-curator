"""Private cleanup evidence must distinguish merged tips and unique pilot data."""

from pathlib import Path

import pytest

from stl_curator.cleanup_audit import branch_evidence, compare_copy


def test_only_exact_same_repository_merged_tips_match() -> None:
    row = {
        "number": 12,
        "headRefName": "fix/old",
        "headRefOid": "a" * 40,
        "mergedAt": "2026-01-01",
        "baseRefName": "main",
        "isCrossRepository": False,
    }
    refs = {"fix/old": "a" * 40, "main": "a" * 40, "other": "a" * 40}
    assert branch_evidence(refs, [row]) == {"fix/old": 12}
    for change in (
        {"headRefOid": "b" * 40},
        {"mergedAt": None},
        {"baseRefName": "draft"},
        {"isCrossRepository": True},
        {"headRefName": "main"},
    ):
        assert branch_evidence(refs, [row | change]) == {}


def test_pilot_only_counts_matching_bytes_at_same_path(tmp_path: Path) -> None:
    original, copy = tmp_path / "vault", tmp_path / "pilot"
    for folder in (original, copy):
        folder.mkdir()
        (folder / "Model.md").write_text("same")
        (folder / "Edit.md").write_text("left")
    (copy / "Edit.md").write_text("edit")
    (copy / ".hidden").write_text("unique")
    assert compare_copy(copy, original) == {
        "matched": 1,
        "different": ["Edit.md"],
        "missing": [".hidden"],
        "blocked": [],
    }
    (copy / ".git").mkdir()
    assert compare_copy(copy, original)["blocked"] == [".git"]
    with pytest.raises(ValueError):
        compare_copy(copy, copy / ".git")


def test_linked_archive_is_not_independent_evidence(tmp_path: Path) -> None:
    copy, original = tmp_path / "copy", tmp_path / "archive"
    copy.mkdir()
    original.mkdir()
    (copy / "Note.md").write_text("feedback")
    (original / "Note.md").hardlink_to(copy / "Note.md")
    assert compare_copy(copy, original)["blocked"] == ["Note.md"]


def test_git_report_includes_ignored_private_files(tmp_path: Path) -> None:
    import subprocess

    from stl_curator.cleanup_audit import repository_report

    repo = tmp_path / "private checkout"
    subprocess.run(["git", "init", "-b", "main", str(repo)], check=True)
    (repo / ".gitignore").write_text("vault/\n")
    (repo / "vault").mkdir()
    (repo / "vault/Feedback.md").write_text("keep")
    report = repository_report(repo, [])
    (tree,) = report["worktrees"]
    assert tree["branch"] == "refs/heads/main"
    assert "!! vault/" in tree["status"]
    assert "?? .gitignore" in tree["status"]
    assert not report["stashes"]


def test_retained_file_ancestor_does_not_abort_pilot_comparison(tmp_path: Path) -> None:
    copy, retained = tmp_path / "copy", tmp_path / "retained"
    copy.mkdir()
    retained.mkdir()
    (copy / "Model.md").write_bytes(b"same")
    (retained / "Model.md").write_bytes(b"same")
    (copy / "nested").mkdir()
    feedback = copy / "nested" / "Feedback.md"
    feedback.write_bytes(b"unique feedback")
    parent = retained / "nested"
    parent.write_bytes(b"not a directory")

    report = compare_copy(copy, retained)

    assert report["matched"] == 1
    assert not report["different"]
    assert sorted(report["missing"] + report["blocked"]) == ["nested/Feedback.md"]
    assert feedback.read_bytes() == b"unique feedback"
    assert parent.read_bytes() == b"not a directory"
    assert (copy / "Model.md").read_bytes() == (retained / "Model.md").read_bytes() == b"same"
