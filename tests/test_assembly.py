"""Assembly suggestions must not rearrange parts or mistake variants for companions."""

from pathlib import Path

import pytest
import trimesh
from typer.testing import CliRunner

from stl_curator.assembly import assemblies
from stl_curator.cli import app


def block(folder: Path, name: str, x: int, z: int = 0) -> None:
    mesh = trimesh.creation.box()
    mesh.apply_translation((x, 0, z))
    mesh.export(folder / f"{name}.stl")


def test_separate_wings_and_ignore_duplicate_exports(tmp_path: Path) -> None:
    for name, x in [
        ("body", 0),
        ("head1", 1),
        ("no-base-body", 0),
        ("body_no_base", 0),
        ("body_nobase_32mm", 0),
        ("body_baseless", 0),
        ("body_without_base", 0),
        ("body_supported", 0),
        ("wing-open-full-left", -1),
        ("wing-open-full", 2),
        ("wing-open-1", 0),
        ("left-wing-op-2", 0),
        ("left-closed2", -1),
        ("wing-closed1", 2),
        ("dragon print plate", 0),
    ]:
        block(tmp_path, name, x)
    plans = assemblies(tmp_path)
    assert {name: {p.stem for p in paths} for name, paths in plans.items()} == {
        "open": {"body", "head1", "wing-open-full", "wing-open-full-left"},
        "closed": {"body", "head1", "left-closed2", "wing-closed1"},
    }


@pytest.mark.parametrize("offset", [0, 5])
def test_stacked_or_distant_parts_rejected(tmp_path: Path, offset: int) -> None:
    block(tmp_path, "body", 0)
    block(tmp_path, "head", offset)
    assert assemblies(tmp_path) == {}


def test_unrelated_or_whole_exports_block_automatic_combination(tmp_path: Path) -> None:
    block(tmp_path, "body", 0)
    block(tmp_path, "whole", 1)
    assert assemblies(tmp_path) == {}


def test_cli_plan_and_no_overwrite(tmp_path: Path) -> None:
    folder = tmp_path / "Subject"
    folder.mkdir()
    block(folder, "body", 0)
    block(folder, "tail", 1)
    args = ["assembly-preview", str(folder)]
    result = CliRunner().invoke(app, args)
    assert result.exit_code == 0 and "tail.stl" in result.stdout
    assert str(folder) not in result.stdout
    result = CliRunner().invoke(app, [*args, "--output", str(folder)])
    assert result.exit_code != 0
    assert len(list(folder.iterdir())) == 2
