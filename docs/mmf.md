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

## Compare public gallery evidence

Keep a private JSON array with one row per public listing. Supply the creator,
scope and complete gallery filenames. The title is optional.

```json
[
  {
    "url": "https://www.myminifactory.com/object/3d-print-example-boat-42",
    "creator": "Example Studio",
    "scope": "model",
    "gallery": ["071-boat-large.jpg", "071-boat-large-1.jpg", "boat.jpg"]
  }
]
```

```sh
uv run stl-curator mmf-match --listings galleries.json --vault PRIVATE_VAULT
```

The command prints JSON and never writes notes or checks ownership. Review the
listing scope before using the report. An incomplete gallery can misrepresent a
larger release. The matcher relies on caller-supplied evidence.

- `matched` proposes one model or set with the same creator and exactly the same
  numbered labels as the local folder names. Case and punctuation are ignored.
  An extra trailing `-1` view counts once when the base label also appears.
  Unnumbered artwork contributes no evidence. A set without its own source uses
  the combined folders of same-creator members linked through the `set` field.
- `linked` means the ID already occurs in one note, including an individual pose.
- `review` covers ambiguous or incomplete evidence, competing listings, conflicting
  metadata and new `pose` or `shared` listings. Titles and numbers alone can
  suggest candidates. They cannot establish a match.

The owned library importer also recognizes positive object IDs in a
`mmf_pose_ids` mapping from pose names to IDs. A component's `mmf_bundle` URL
is reported separately and allows an owned bundle to receive its own note.
