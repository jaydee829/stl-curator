# Replay a private reviewed vault

The scanner proposes item identities. The curator decides which files belong to each named model, which pieces share a section, which sets belong together and which pictures to show. Use [catalog review](catalog-review.md) for scanner decisions and this second layer for the reviewed edition. Keep vaults, bundles, raw scans and reconciliation reports private.

## Record the approved edition

Use a named vault with root Markdown notes, Models, Sets, Images and Records. Optional MMF notes from the [offline importer](mmf.md) are included. App state, Git history and unrelated folders are excluded. Keep under version control and finish edits before capture. Capture reads individual files without locking Obsidian.

1. Save the full v2 scanner inventory as `Records/Machine inventory.json`. It supplies the logical store, exact folders, relative paths, byte sizes and modification times. Keep earlier decisions as evidence.
2. Maintain `Records/Curated membership.json` with the same store ID. Give every model or project file one owner or an explicit exception. For example

```json
{
  "version": 2,
  "store_id": "studio",
  "items": [
    {"note": "Scout.md", "set": "Patrol", "files": ["Forest/Scout.stl"]}
  ],
  "unassigned": ["Forest/Unidentified.stl"]
}
```

3. Link each claimed file in its model note as `[Body](<file:///D:/Store/Forest/Scout.stl>)`. Include the matching YAML property `set: "[[Patrol]]"` and the page `Sets/Patrol.md`. For a standalone model use an empty set string in the membership file and omit the property. Numbered variants belong in headings. Put unrelated objects in separate notes. Record uncertain assignments and the evidence for corrections in a private review log under Records.
4. Place the approved artwork under Images. Prefer a verified release image, otherwise one representative per member. Keep full pose galleries on the model notes.

```sh
uv run stl-curator curation record --store-root STORE --vault REVIEWED --bundle REVISION
uv run stl-curator curation replay --store-root STORE --bundle REVISION --vault FRESH
```

A new bundle holds an asset directory addressed by content hash and a versioned decisions file. It carries reviewed Markdown as a lossless template with relative source links, section references, source evidence, membership and contextual records. This preserves prose and arbitrary YAML formatting without asking a model to write the same text again. Stable keys use the logical store and reviewed note path. Coordinate renames with membership, navigation and set backlinks before recording a new revision.

Replay resolves links on the current mount. Keep the original reviewed vault intact. Replaying the same revision into its existing output only counts differences as preserved, including deletions. No edited note gets overwritten. Record a new revision from the edited vault before rebuilding elsewhere. A different revision needs a fresh output directory. Long-running or simultaneous editing during capture can mix revisions. Use a clean versioned snapshot for a point-in-time record.

## Monitor and reconcile

```sh
uv run stl-curator curation check --store-root STORE --bundle REVISION
uv run stl-curator curation reconcile --inventory NEXT/catalog/inventory.json --bundle REVISION
```

Check reads the recorded folders and reports added, missing and changed paths. It does not crawl sibling folders. Run it on demand. No scheduled job is installed. Missing or changed recorded evidence pauses publication. Matching file length and modification time are a lightweight check, not a content hash of model files.

For new folders run a bounded catalog scan into NEXT with the same store ID. Reconcile the resulting inventory to return JSON with reviewed owners, sets, sections, exceptions and new evidence. A changed or missing in-scope claim needs review. Omitted members are marked out of scope. Existing claims survive scanner regrouping. Review new evidence, adjust the private membership and notes, then capture a new revision. Reconciliation never writes to the edited vault.
