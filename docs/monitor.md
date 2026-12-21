# Maintaining a reviewed catalog

Run this read-only check after adding files or capturing the MMF library. It
compares against a private full-store curation bundle and optionally a private
[MMF snapshot](mmf-snapshot.md). It never downloads content, rewrites notes,
promotes an attribution, deletes a missing item or advances a baseline.

```shell
uv run stl-curator monitor --store-root /data/models --bundle /private/baseline
```

Use a stable mount of the same logical store. The mount point may change.
Use a bundle created by `curation record-full`. A pilot bundle is insufficient.
The report is private JSON on stdout. Keep it outside the store, vault and
public checkout. Do not redirect it over an existing file.

To include a new library capture, provide both the raw array of current owned
rows and the last reviewed snapshot. Pass the same creator filter if applicable.

```shell
uv run stl-curator monitor --store-root /data/models --bundle /private/baseline --capture /private/current.json --previous /private/last-snapshot.json --expected 500
```

## Triage

- Check `local.missing` and `local.changed` against `affected_notes` before
  considering a reassignment. A move can appear as a missing path and a new
  path. Check the mount if many files disappear at once.
- Review `local.added` and `duplicates` together. Duplicate groups include only
  exact matches involving a new or changed file. Check `existing_notes` for
  prior owners. Shared parts and bases can be valid in several packages.
  Keep utilities searchable and skip creator research for non-miniatures.
- `mmf` is null without a capture. Otherwise `mmf.review` contains newly
  observed or changed owned rows. Check the creator, package and local
  evidence separately. A download flag alone cannot prove file ownership.
  `not_seen` includes historical IDs absent from this capture, even in a
  partial result. Never interpret absence as a removal.
- Keep unrelated decisions and edits intact. After reviewing changes, update
  the private inventory, assignments, exceptions and affected notes together.
  Record a **new** full bundle and verify replay into a fresh destination.
  Save a new `mmf-snapshot` with `--previous` to retain history. Advance each
  baseline only after checking it. The monitor report is not a snapshot.

## Limits

Each run walks the ordinary files and compares relative paths, sizes and
nanosecond modification times. Links and reparse points are skipped. Hashing
uses SHA-256 only for nonempty files whose size matches another current file
and occurs among new or changed files. Archives are compared as whole files.
Changes preserving both size and timestamp can go undetected. Use the
[duplicate audit](duplicates.md) with `--refresh` after restores, or for
archive members, geometry and catalog-level comparisons.
