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
Each build counts its own parts. This first operation covers unresolved meshes and slicer projects only.

A conflict, missing file, newly grouped file, changed timestamp or partial scan that omits an assigned
file pauses publication. Check `catalog/Review.md`, inspect the source evidence and retry with the
complete scan or correct the private decision. Invalid schemas or omitted decisions fail before publishing.
Use `--dry-run` for a read-only check. Keep the decisions under private version control with the vault.

