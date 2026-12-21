from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from stl_curator import curation, mmf, mmf_match, mmf_releases
from stl_curator.assembly import assembly_preview
from stl_curator.bits import bits
from stl_curator.catalog_history import catalog_history
from stl_curator.config import load_config
from stl_curator.duplicate_command import register as register_duplicates
from stl_curator.family_review import family_review
from stl_curator.mmf_enrich import register as register_mmf_enrich
from stl_curator.mmf_snapshot import register as register_snapshot
from stl_curator.monitor import monitor
from stl_curator.pipeline import ingest as run_ingest
from stl_curator.pipeline import rebuild_cache as rebuild_cache_fn
from stl_curator.preview_plan import register as register_preview_plan
from stl_curator.project_review import project_review
from stl_curator.review_followup import review_followup

from .attribution import attribution_review

app = typer.Typer(help="STL library curator")
app.command()(assembly_preview)
app.command()(bits)
app.command()(catalog_history)
app.command()(family_review)
curation.register(app)
mmf.register(app)
register_mmf_enrich(app)
mmf_match.register(app)
mmf_releases.register(app)
register_snapshot(app)
app.command()(monitor)
register_duplicates(app)
register_preview_plan(app)
app.command()(project_review)
app.command()(review_followup)
app.command()(attribution_review)


@app.callback()
def _main() -> None:
    """STL library curator.

    An empty callback keeps `ingest` registered as an explicit subcommand
    instead of Typer collapsing the single command into the app root
    (which would otherwise swallow "ingest" as the positional `root` value).
    """


@app.command()
def ingest(
    root: Path | None = typer.Argument(None, help="Store root (default: config)"),  # noqa: B008
    config: Path = typer.Option(Path("config.toml"), "--config"),  # noqa: B008
    dry_run: bool = typer.Option(False, "--dry-run"),
) -> None:
    cfg = load_config(config, store_root=root)
    s = run_ingest(cfg, dry_run=dry_run)
    for k, v in vars(s).items():
        typer.echo(f"{k:18} {v}")


@app.command("rebuild-cache")
def rebuild(config: Path = typer.Option(Path("config.toml"), "--config")) -> None:  # noqa: B008
    cfg = load_config(config)
    n = rebuild_cache_fn(cfg)
    typer.echo(f"restored {n} groups from vault")


@app.command("set-art")
def set_art(store_root: Annotated[Path, typer.Option("--store-root")]) -> None:
    """List root-level group presentation image evidence for private set decisions."""
    import json

    from stl_curator.catalog_art import root_candidates

    typer.echo(json.dumps(root_candidates(store_root), indent=2))


@app.command("catalog")
def catalog(
    store_root: Annotated[Path, typer.Option("--store-root", help="Read-only model store")],
    source: Annotated[
        list[Path],
        typer.Option("--source", help="Explicit folder under the store; repeat as needed"),
    ],
    vault: Annotated[Path, typer.Option("--vault", help="Separate destination vault")],
    preview_cache: Annotated[
        Path | None, typer.Option("--preview-cache", help="Optional external thumbnail cache")
    ] = None,
    dry_run: bool = typer.Option(False, "--dry-run", help="Report without writing files"),
    decisions: Annotated[
        Path | None, typer.Option("--decisions", help="Private reviewed assignments (JSON)")
    ] = None,
    store_id: Annotated[
        str | None,
        typer.Option(
            "--store-id",
            envvar="STL_CURATOR_STORE_ID",
            help="Persistent logical store name (new vault default: 3d-printing)",
        ),
    ] = None,
) -> None:
    """Catalog only explicitly selected folders; don't invoke legacy ingest."""
    from stl_curator.catalog_command import run_catalog

    try:
        summary = run_catalog(
            store_root,
            source,
            vault,
            preview_cache,
            dry_run=dry_run,
            store_id=store_id,
            decisions=decisions,
        )
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    for key, value in summary.items():
        typer.echo(f"{key:20} {value}")


@app.command()
def source_recovery(local: Path, references: Path) -> None:
    """Print review leads from local and reference metadata JSON files."""
    import json

    from stl_curator.source_recovery import recover

    try:
        files = json.loads(local.read_text(encoding="utf-8-sig"))
        sources = json.loads(references.read_text(encoding="utf-8-sig"))
        if not isinstance(files, dict) or not all(isinstance(row, dict) for row in files.values()):
            raise ValueError("Expected a mapping of notes to file sizes")
        if not isinstance(sources, list) or not all(isinstance(row, dict) for row in sources):
            raise ValueError("Expected a list of reference records")
        typer.echo(json.dumps(recover(files, sources), indent=2))
    except (ValueError, OSError) as exc:
        raise typer.BadParameter(str(exc)) from exc


if __name__ == "__main__":
    app()
