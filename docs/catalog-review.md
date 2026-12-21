# Reviewing unresolved catalog files

Run `uv run stl-curator catalog --store-root STORE --source Studio --vault VAULT`
with an explicit folder under your logical store. Open **Start Here → Browse the catalog → Review by folder**.
The report groups unresolved files by location and reason. The linked inventory records each file's path,
size and modification time. Only the inventory contains the complete evidence.

For a confirmed assembly, create a private JSON file outside the public checkout, source store and
generated catalog. Here is a synthetic example. Copy the exact POSIX paths and integer evidence
from `review[].files` without rounding nanosecond timestamps.

```json
{
  "schema_version": 1,
  "store_id": "3d-printing",
  "items": [{
    "key": "studio-arch",
    "title": "Garden arch",
    "path": "Studio/Kit",
    "reason": "The assembly guide identifies two panels.",
    "builds": [{
      "name": "Two panels",
      "parts": [
        {"name": "Left", "files": [
          {"path": "Studio/Kit/Left.stl", "size": 37, "mtime_ns": 1500000000000000000},
          {"path": "Studio/Kit/Left_supported.lys", "size": 43, "mtime_ns": 1500000000000000000, "support": "supported"}
        ]},
        {"name": "Right", "files": [
          {"path": "Studio/Kit/Right.stl", "size": 21, "mtime_ns": 1500000000000000000}
        ]}
      ]
    }]
  }]
}
```

Repeat the same command with `--decisions PATH` on every run. Keep a stable, unique key for each item.
It identifies the edited note even if you rename the title. Use one part per physical piece and list its
exports together. Omit support unless known. Each file can appear once across the complete decision file.
Each build counts its own parts. Set `complete` to false on a partial build to omit its total.

A conflict, missing file, newly grouped file, changed timestamp or partial scan that omits an assigned
file pauses publication. Check `catalog/Review.md`, inspect the source evidence and retry with the
complete scan or correct the private decision. Invalid schemas or omitted decisions fail before publishing.
Use `--dry-run` for a read-only check. Keep the decisions under private version control with the vault.


## Combining numbered models into poses

When the source evidence confirms several records belong together, add `replace_items` to the
reviewed item with the exact automatic IDs from the inventory. Include every model and project
from those records in the same item. An incomplete replacement pauses publication. Existing
notes remain on disk and the review report links previous item notes for annotation recovery.

For example, a reviewed item can have `"creator": "Example Studio"`,
`"tags": ["scout", "size/medium"]` and an optional `mmf_url` pointing to a confirmed
HTTPS MyMiniFactory page. Assign `"pose": "Running"` to a build with its body and base.
Add a `preview` object with the exact image path, size and mtime_ns evidence to that build
or to the item for a cover. Use `--preview-cache` to stage the matched images.
Source links refresh when the drive changes. Leave annotations outside the generated block.

## Naming item notes

The catalog command gives each new item a readable, Windows-safe filename and adds a number
when a name is already taken. Pose and build headings share that item note. To rename the note
in Obsidian, keep it directly in `catalog/items` and retain the `id` and `kind` properties.
Regeneration follows the ID, updates navigation and records the current relative note path in
the manifest. Existing filenames, including older ID-based names, are retained. Duplicate IDs
pause the write so you can reconcile the copies.

## Set artwork

Use `--preview-cache` to enable pictures. For automatically grouped sets the catalog
uses a single recognizable group presentation sheet among the set’s own image files.
If the selection is ambiguous or staging fails, each linked member gets its cover or
first available pose. Members without images still have links. Keep complete galleries
on the individual notes.

For reviewed models, run `uv run stl-curator set-art --store-root STORE` to list
group presentation candidates directly under the store root. This reads metadata
without descending into other folders. Check the release title and lineup visually.
An abbreviation can refer to multiple releases. Copy the confirmed record as
`preview` into a top-level `sets` array in the private decision file, for example

```json
{
  "sets": [
    {
      "key": "forest-patrol",
      "title": "Forest Patrol",
      "members": ["scouts", "archers"],
      "preview": {"path": "FP.GroupPres.jpg", "size": 12345, "mtime_ns": 1234567890}
    }
  ]
}
```

Use the keys from the reviewed items. Each item can belong to one set. Omit
`preview` for the member gallery. Keep prior set keys on reruns. Missing or changed
root evidence pauses publication until reviewed. The full-size link needs the
store mounted and refreshes on regeneration.

## Preserve manual changes

A manually added size takes precedence when a size first becomes available from the scanner. Multiple manual sizes pause generation and identify the note to review. Other tags remain multivalued.

Use one catalog writer at a time. Version the vault and pause Obsidian sync during generation. The index and inventory are generated outputs. Keep annotations in item, set or review notes. Publication is per note, so an interrupted batch can include earlier successful updates.

The writer checks the bytes it planned against, moves the old Markdown file to a unique folder under `catalog/recovery` with a `.bak` extension, then publishes only if the note path is free. The backup retains writes through an open file handle. If another save wins the path, compare the note and the backup before retrying. For interruption after displacement, restore the appropriate backup to the original note path before retrying. Keep these private files until you verify the result. Backups are never pruned automatically. On POSIX the filesystem must support hard links.

For earlier inventories and reviewed splits or joins follow [catalog history](catalog-history.md).
