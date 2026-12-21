# Duplicate review

Run this command against a trusted local store and its separate Markdown vault.

```shell
uv run stl-curator duplicates --store-root /data/models --vault /data/vault --cache /work/models.jsonl --output /work/audit-01 --workers 2
```

Use a new output directory for each review. Keep the dedicated cache outside both inputs. Use a different cache for each logical store, even if filenames look alike. Cache hits use relative paths, file sizes and modification times. Use `--refresh` after restoring backups or preserving file timestamps across edits. Use one writer per cache. Run against a stable snapshot. Two workers can improve throughput on some SSDs. The default is one to limit memory use.

The audit reads notes in Models, MMF, Sets, catalog/items and catalog/sets. Native catalog manifests supply file assignments. For external catalogs pass `--owners` with a JSON object mapping each store-relative file path to its vault-relative note path. For example, `{"Animals/Fox.stl": "Models/Fox"}`. Include all assigned files. A note can have many paths. Archive listings may include an `archives` list of store-relative ZIP paths. Archive members have keys of the form `archive.zip!folder/file.stl`.

## Review the evidence

- **Exact content.** SHA-256 groups include renamed files, ZIP members and loose copies. Empty files are flagged separately. Distinct print packages can overlap. Keep shared bases, supports and assembly dependencies available at every required location.
- **Geometry.** The scanner integrates triangle surface area, positional covariance and distributions of surface normals. It compares normalized eigenvalues within 0.2% relative tolerance plus an absolute tolerance of 0.00001. This can find translations, rotations, uniform scaling and some retessellations or small repairs. Mirrored shapes and unrelated surfaces may have matching measurements. Major repairs, supports or different cuts may mask similarities. The scale ratio is inferred from surface areas.
- **Catalog.** Compare distinct complete file hash sets, standalone MMF identities, non-base shape sets and normalized titles with creator corroboration. Review each candidate using its source paths, IDs and release context. Matching an entire bundle ID alone does not identify an individual sculpt. The input mapping determines the completeness of each file set.

Open `Review.md` for a summary. `duplicates.json` includes all candidate groups, scan errors and missing catalog paths. Both reports and the cache contain private collection data. Keep them out of source control. The command never deletes, moves, rewrites or consolidates the original models or notes.

## Coverage

The scanner skips symlinks and reparse points. It streams binary STLs and handles text STL and OBJ up to 224 MiB through trimesh. Use one worker for large text meshes. Geometry errors preserve exact hashes when possible. The CLI hashes 3MF and slicer projects as files. It reads printable ZIP members directly without extracting files, with binary STL geometry and size limits of 4 GiB per member and 32 GiB total per ZIP. Nested archives, encrypted members and macOS metadata are excluded from member comparison. RAR and 7z containers get whole-file hashes and an explicit member coverage diagnostic. A separate trusted reader can supply equivalent member records to the Python reporting functions.

## Compare supported and unsupported STLs

Add `--support-aware` to the duplicates command to compare loose binary STL files across repeated model titles. The extra pass pairs matching part names after common support markers are removed. It skips bases, archives and links. Each pair is aligned without scaling or reflection. A shared part or a matching surface is a lead for review. Examine the extra geometry before deciding whether it represents supports, a base or an alternate sculpt.

- **Contained** means every triangle of the smaller mesh has a distinct corresponding triangle in the larger one within 0.0001 mm per coordinate. The files may have equal face counts.
- **Partial** means at least 80% of the smaller mesh matched in a full check.
- **Sampled** means at least 80% of a deterministic 10,000-triangle sample matched. This applies above 500,000 faces in the smaller mesh and cannot establish full containment.
- **Inconclusive** includes fewer than 100 faces, insufficient alignment evidence and lower overlap. Remeshing or repetitive features can defeat alignment.
- **Unavailable** includes unreadable files, nonbinary STLs and files over 3.2 million faces.

The pass reopens eligible files on each run, one pair at a time. See `support_geometry` in `duplicates.json` for the note and file pairs. The zero-based reference index selects the file checked against the other one. Preserve both variants and record confirmed identities separately.

## Compare repeated titles visually

For a separate offline review, call `stl_curator.duplicate_art.title_artwork(notes, images)`. Pass a mapping of note IDs to title, kind and an images list. Supply the corresponding open Pillow images keyed by image ID. Omit unavailable previews. The helper never follows URLs or reads paths from notes.

The helper compares all note pairs with matching normalized titles across creators, including metadata-only listings. It prefers identical decoded pixels, then the lowest mean absolute RGB difference on white 64 × 64 thumbnails. A lower distance helps choose pictures for side-by-side review. It is not a probability. Shared backgrounds, promotional sheets and camera changes can mislead. Inspect distinctive sculpt features and verify model hashes, geometry or listing IDs before linking records. Missing artwork stays unresolved.
