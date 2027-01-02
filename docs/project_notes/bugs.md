# Bug Log

This file tracks project bugs, their root causes, solutions, and prevention strategies.

## Templates

### YYYY-MM-DD - Brief Bug Description
- **Issue**: What went wrong (the observable symptom)
- **Root Cause**: Why it happened (the underlying cause, not the symptom)
- **Solution**: How it was fixed (specific change, file, or approach)
- **Prevention**: How to avoid it in the future

## Log

### 2026-12-13 - Portable catalog IDs and interrupted note creation
- The bounded catalog used the selected absolute directory to seed IDs. Changing the mount
  or selecting a parent could disconnect an edited note from the index. ADR-003 defines
  portable IDs and records each selected scope in the inventory.
- An interruption between initial note and manifest writes could strand a generated note.
  The writer now establishes the ownership manifest first. During updates it saves both
  note fingerprints and the previous generated baseline until the note and manifest agree.
  Synthetic tests cover retry and preservation of an unrelated note. [PR #5](https://github.com/jaydee829/stl-curator/pull/5)

<!--
Add new entries below in reverse-chronological order (newest first).

Example:

### 2026-01-15 - Connection Refused from Database
- **Issue**: App could not reach Postgres; `psql: connection refused` on startup.
- **Root Cause**: Container reached the DB on `localhost` instead of the compose service host.
- **Solution**: Point `DATABASE_URL` at the `db` service host inside the container network.
- **Prevention**: Document container vs. host DB hosts in key_facts.md; assert connectivity in a startup health check.
-->

## Usage Tips

- Log bugs that are **recurring or instructive**, not every trivial typo.
- Keep each field to 1-3 lines. Link to the PR or commit that fixed it when useful.
- Search this file before debugging a familiar-feeling error
  (`Grep(pattern="connection refused", path="docs/project_notes/bugs.md", -i=true)`).
- Always lead with a date so entries stay temporally ordered.
- Likely candidates for this project: pyrender/EGL setup on Windows, pathological
  Kickstarter zip filenames, frontmatter merge edge cases.

### 2026-12-19 — Individual images used as release artwork

- Group sheets can live at the store root outside the selected model folders. Check root candidates separately and verify the lineup before assigning a sheet. Keep ambiguous matches out of the set cover.

### 2026-12-20 — Duplicate library notes for individual poses

- The importer missed IDs in `mmf_pose_ids`. Index those alongside primary IDs and keep shared bundle URLs separate. Regression tests cover both cases.

### 2026-12-20 — Misleading review message after a release match

- [#16](https://github.com/jaydee829/stl-curator/issues/16) — Enrichment repeated a successful match when ownership or a target page blocked the link. Report each guard separately and test the model-specific reason.
- 2026-12-21 — A multipart comparison showed a supported base. Rank the assembly, body and head before isolated accessories and test full models labeled with or without a base.

- 2026-12-21 — [#6](https://github.com/jaydee829/stl-curator/issues/6) — Preserve late item, set and review edits with exclusive publication and recoverable originals. Prefer manual sizes over new inference.

### 2027-01-01 — Pilot comparison with a retained file in place of an ancestor directory

- [#40](https://github.com/jaydee829/stl-curator/issues/40) — Treat a retained ancestor type conflict as nonmatching evidence instead of aborting the audit on `NotADirectoryError`. A temporary-folder regression checks the report continues and bytes stay unchanged.

### 2027-01-02 — BOM-prefixed managed notes skip regeneration

- [#43](https://github.com/jaydee829/stl-curator/issues/43) — Ignore the UTF-8 BOM when parsing frontmatter but preserve it on publication. Regressions check note/manifest consistency, manual annotations, unchanged reruns, and LF/CRLF preservation.
