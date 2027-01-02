# Work Log (Issues)

This file tracks work history and ticket references.

## Templates

### YYYY-MM-DD - TICKET-ID: Brief Description
- **Status**: Completed / In Progress / Blocked
- **Description**: 1-2 line summary
- **URL**: Link to ticket or PR
- **Notes**: Any important context

## Log

- 2026-12-21 · [#33](https://github.com/jaydee829/stl-curator/pull/33) · Review related model variants while keeping non-miniatures out of creator research.

### 2026-12-20 — Private library snapshots

- [#4](https://github.com/jaydee829/stl-curator/issues/4) — Compare signed-in All Objects captures and preserve unseen records across partial snapshots. See [library snapshots](../mmf-snapshot.md).

### 2026-08-01 - SETUP-001: Initialize Project Memory
- **Status**: Completed
- **Description**: Created docs/project_notes/ (bugs, decisions, key_facts, issues) and
  wired memory protocols into CLAUDE.md, AGENTS.md, and GEMINI.md.
- **URL**: N/A
- **Notes**: Project is pre-code; next milestone is the v1 ingest spine
  (see `STL_CURATOR_SEED.md` § "First Session Goal").

### 2026-08-01 - SETUP-002: M1 ingest spine implemented
- **Status**: Completed
- **Description**: Full ingest pipeline (scan → hash → mesh facts → grouping →
  thumbnails → vault notes → dup/error reports) implemented and wired end-to-end
  (`uv run stl-curator ingest`). Verified against real data: a 386-file Archvillain
  Games release dropped into `example_stls/` (229 STL, 122 LYS, 29 PNG, 6 JPG).
  Dry-run predictions matched the real run exactly (127 groups, 0 errors, 16
  needs-review); a second real run confirmed full idempotency (`created 0,
  updated 0`).
- **URL**: N/A
- **Notes**: Empirical observations (creator/campaign inference is inverted on
  `Creator - Release/Model/file` layouts; STL_-prefix presupported variants split
  from plain variants into separate model notes due to a fuzzy-match threshold
  miss; thumbnail harvest is folder-scoped so most thumbs ended up GL-rendered
  rather than harvested despite promo PNGs existing) are preserved in
  `docs/project_notes/m1-run-observations.md`; triaged follow-ups in
  `docs/project_notes/m1-followups.md`. Final review added a fix wave
  (human-regrouping claims, divergence-aware rebuild, path-scoped tombstones,
  POSIX-safe long_path) before merge.

### 2026-12-13 - #1, #2, #3: Item-first catalog implementation
- **Status**: Implemented on a review branch; Windows rollout tracked separately.
- **Description**: Added a bounded read-only catalog command, item and set notes,
  structured inventory, and opt-in local preview matching and staging.
- **URL**: [Grouping](https://github.com/jaydee829/stl-curator/issues/1),
  [Notes](https://github.com/jaydee829/stl-curator/issues/2),
  [Previews](https://github.com/jaydee829/stl-curator/issues/3)
- **Notes**: Synthetically tested; [Windows pilot](https://github.com/jaydee829/stl-curator/issues/4)
  determines real-library coverage and whether local embeds render in Obsidian.

### 2026-12-19 - [#6](https://github.com/jaydee829/stl-curator/issues/6) - Reviewed assemblies
- First slice adds evidence-checked assignments, grouped review notes, and recognition of repeated numbered body/base pairs. See [catalog review](../catalog-review.md).

### 2026-12-19 - [#6](https://github.com/jaydee829/stl-curator/issues/6) - Reviewed pose and configuration notes
- Added whole-item replacement, pose images, creator and catalog links, and per-piece source links to reviewed notes.

## Usage Tips

- Log completed work with a ticket/PR id, date, and link so history stays traceable.
- Keep descriptions to 1-2 lines; put longer context in the **Notes** field.
- Archive entries older than ~3 months by manual cleanup; this log is not automated.

### 2026-12-19 — Set artwork and reviewed membership

- [#6](https://github.com/jaydee829/stl-curator/issues/6) and [#4](https://github.com/jaydee829/stl-curator/issues/4) — Added reviewed set membership, explicit root artwork evidence, release sheets and one representative image per member as fallback.

### 2026-12-20 — Obsidian release enrichment

- [#4](https://github.com/jaydee829/stl-curator/issues/4) and [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added [preview-first release notes and model linking](../mmf-enrich.md) while preserving user frontmatter and set links.

### 2026-12-20 — Reviewed edition replay and offline library metadata

- [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added private capture, remount-safe replay, change detection and reconciliation against a bounded inventory. See [curation](../curation.md).
- [#4](https://github.com/jaydee829/stl-curator/issues/4) — Evaluated conservative export and pose rules and added an offline importer for owned library listings. See [evaluation](../reduction.md) and [MMF](../mmf.md).
- [#4](https://github.com/jaydee829/stl-curator/issues/4) and [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added read-only public gallery matching and scoped pose and bundle references. See [MMF](../mmf.md).
- 2026-12-20 — [#4](https://github.com/jaydee829/stl-curator/issues/4) and [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added creator-specific release inventory matching, scoped ownership and versioned evidence in [MMF](../mmf.md).
- 2026-12-20 — [#4](https://github.com/jaydee829/stl-curator/issues/4) — Added private [release evaluation](../mmf-evaluation.md) with per-creator precision and coverage.
- 2026-12-20 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added a [read-only preview planner](../preview-plan.md) to review missing model and pose images using mapped inventory paths.
- 2026-12-20 — [#4](https://github.com/jaydee829/stl-curator/issues/4) — Added [offline candidate triage](../mmf.md#triage-candidate-paths-offline) with archive evidence and ambiguous listing checks.
- 2026-12-20 — [#4](https://github.com/jaydee829/stl-curator/issues/4) — Added [Object Parts comparison](../mmf.md#compare-mmf-object-parts) with size and shared filename evidence.
- 2026-12-20 · [#6](https://github.com/jaydee829/stl-curator/issues/6) · Extended reviewed replay to full-store assignments, workshop and review pages, archive evidence and monitoring of root files and new folders.
- 2026-12-20 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added read-only [duplicate review](../duplicates.md) with private resumable scans and source attribution.

- 2026-12-20 — [#16](https://github.com/jaydee829/stl-curator/issues/16) — Explained blocked MMF links in preview and apply. Verified that unverified ownership leaves model bytes unchanged and creates no pages.
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added creator alias comparisons and review-only path evidence. See [creator aliases](../mmf.md#creator-aliases).
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added optional support-aware duplicate review for loose STL variants with matching titles and part names.
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Compare repeated titles using available artwork and flag missing previews for review.
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Compare reviewed set artwork for smaller purchases and preserve duplicate listing conflicts.
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Recover Chitubox previews and check ordered project geometry against STL files.
- 2026-12-21 · [#36](https://github.com/jaydee829/stl-curator/pull/36) · Review full-store changes, exact duplicates and MMF captures without rewriting notes. See [monitoring](../monitor.md).
- 2026-12-21 — [#28](https://github.com/jaydee829/stl-curator/pull/28) — Added project review for uniform scale, embedded source labels, artwork recovery and versioned creator suggestions.
- 2026-12-21 — [#28](https://github.com/jaydee829/stl-curator/pull/28) — Prefer identifying body and head previews for multipart models lacking an assembly.
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added replay of artwork rulings and creator suggestions from verified set and listing links.
- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Added joint-credit safeguards, reciprocal equipment evidence, complete file subset suggestions and review of baseless variants.
- 2026-12-21 · [#35](https://github.com/jaydee829/stl-curator/pull/35) · Track unresolved sculptors and reopen only on new evidence.
- 2026-12-21 · [#31](https://github.com/jaydee829/stl-curator/pull/31) · Review source metadata, guest credits and paired release poses without downloading files.
- 2026-12-21 · [#34](https://github.com/jaydee829/stl-curator/pull/34) · Review multipart assemblies and render paired views in original coordinates.
- 2026-12-21 · [#32](https://github.com/jaydee829/stl-curator/pull/32) · Prefer the subject over antlers or wings, and exclude explicit print layouts from fallback portraits.

- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Protected late edits and size overrides. Added [reviewed catalog history](../catalog-history.md) for legacy identities, splits and joins across private editions.

- 2027-01-01 — [#40](https://github.com/jaydee829/stl-curator/issues/40) — Preserve the cleanup audit report when a retained file replaces a candidate directory; conflicting descendants remain nonmatches.

- 2027-01-02 — [#43](https://github.com/jaydee829/stl-curator/issues/43) — Refresh BOM-prefixed managed notes without discarding the BOM or manual content; malformed identities remain protected.
