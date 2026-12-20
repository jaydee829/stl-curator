# Private MyMiniFactory library notes

Prepare a UTF-8 CSV or JSON array from records you have verified. Save it outside the
public code checkout. This command uses a curated list, so it needs no credentials,
network access or downloads.

```csv
title,creator,mmf,owned
Example Boat,Example Studio,https://www.myminifactory.com/object/3d-print-example-boat-42,true
```

JSON uses the same fields and boolean `owned` values. The creator is optional.
`url` is accepted in place of `mmf`. Use an HTTPS object link ending in a numeric ID.
Query strings are discarded. Mark wishlist items and unverified holdings `false` to
exclude them. Missing or ambiguous ownership on a row stops the import. A bundle
is a single listing. The importer never expands it into individual entitlements.

```sh
uv run stl-curator mmf-import --library owned.csv --vault PRIVATE_VAULT --dry-run
uv run stl-curator mmf-import --library owned.csv --vault PRIVATE_VAULT
```

Review the reported references and similar names before writing. The first owned
row per object ID wins. Exact IDs in `mmf_id` or `mmf` in notes anywhere under
`Models/`, `Sets/`, `catalog/items/`, `catalog/sets/` or `MMF/` suppress new notes. A reference may be a
bundle link on a single component. It does not establish local completeness.
Similar titles trigger a warning only and are never automatically merged.

New notes go in `MMF/` with the tag `#status/local-unverified`. This status means
the imported object ID was unmatched at import time. Unlinked local models may
exist. Keep the ID when renaming notes within these folders. Repeating the command
preserves edits and reports every existing match, including both paths when a
later download is catalogued separately. Reconcile those notes manually.
Imports never update or remove an existing note.
