"""Capture explicitly owned MMF library rows for non-destructive comparisons."""

import json
from pathlib import Path
from typing import Annotated

import typer

from stl_curator.catalog_command import _ordinary_chain
from stl_curator.mmf import _object_id


def _read(path: Path) -> object:
    _ordinary_chain(path.absolute())
    return json.loads(path.read_text(encoding="utf-8-sig"))


def _name(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Provide nonempty creator names and listing titles.")
    return " ".join(value.split())


def _rows(raw: object, creator: str | None) -> dict[int, dict]:
    if not isinstance(raw, list):
        raise TypeError("Expected an array of library rows.")
    result: dict[int, dict] = {}
    for n, row in enumerate(raw, 1):
        if (
            not isinstance(row, dict)
            or row.get("owned") is not True
            or not isinstance(row.get("mmf_downloaded"), bool)
        ):
            raise ValueError(f"Row {n} needs explicit ownership and boolean download history.")
        url = row.get("url")
        if not isinstance(url, str) or not (key := _object_id(url)):
            raise ValueError(f"Invalid MMF object link in row {n}.")
        author = _name(row.get("creator"))
        if creator is not None and author != creator:
            raise ValueError(f"Row {n} belongs to a different creator.")
        clean = {
            "url": url.partition("?")[0],
            "title": _name(row.get("title")),
            "creator": author,
            "owned": True,
            "mmf_downloaded": row["mmf_downloaded"],
        }
        if result.setdefault(key, clean) != clean:
            raise ValueError(f"Conflicting metadata for object {key}.")
    return result


def snapshot(
    capture: Path,
    creator: str | None = None,
    expected: int | None = None,
    previous: Path | None = None,
) -> dict:
    """Compare observed IDs with the last known records for a single scope."""
    scope = _name(creator) if creator is not None else None
    current = _rows(_read(capture), scope)
    if not current or (expected is not None and len(current) > expected):
        raise ValueError("Expected a nonempty capture within the reported library count.")
    known: dict[int, dict] = {}
    if previous is not None:
        old = _read(previous)
        if (
            not isinstance(old, dict)
            or old.get("schema") != "mmf-snapshot-v1"
            or "creator" not in old
            or old["creator"] != scope
        ):
            raise ValueError("Use a prior snapshot with the same creator scope.")
        known = _rows(old.get("listings"), scope)
        history = _rows(old.get("history"), scope)
        if not known or known.keys() & history.keys():
            raise ValueError("Invalid prior snapshot membership.")
        known.update(history)
    # Unobserved IDs stay outside the current import even after a complete capture.
    absent = sorted(known.keys() - current.keys())
    return {
        "schema": "mmf-snapshot-v1",
        "creator": scope,
        "expected": expected,
        "complete": expected == len(current),
        "listings": [current[k] for k in sorted(current)],
        "history": [known[k] for k in absent],
        "added": sorted(current.keys() - known.keys()),
        "changed": sorted(k for k in current.keys() & known.keys() if current[k] != known[k]),
        "not_seen": absent,
    }


def register(app: typer.Typer) -> None:
    """Register the offline library snapshot command."""

    @app.command("mmf-snapshot")
    def mmf_snapshot(
        capture: Annotated[
            Path, typer.Option(help="Private JSON from the signed-in All Objects view.")
        ],
        creator: Annotated[
            str | None, typer.Option(help="Exact creator for a filtered capture.")
        ] = None,
        expected: Annotated[
            int | None, typer.Option(min=1, help="Result count shown for this scope.")
        ] = None,
        previous: Annotated[Path | None, typer.Option()] = None,
        output: Annotated[
            Path | None, typer.Option(help="New snapshot file. Defaults to stdout.")
        ] = None,
    ) -> None:
        """Compare owned listings without changing any notes or inferring local files."""
        try:
            data = json.dumps(snapshot(capture, creator, expected, previous), indent=2)
            if output is None:
                typer.echo(data)
            else:
                _ordinary_chain(output.absolute())
                with output.open("x", encoding="utf-8") as stream:
                    stream.write(data + "\n")
        except (TypeError, ValueError, OSError) as exc:
            raise typer.BadParameter(str(exc)) from exc
