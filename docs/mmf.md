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

## Match models to release inventories

Keep release evidence private. For each listing, copy only the creator's inventory
lines into `entries` as an array or newline-separated string. Supply the scope of
ownership from the library. Use `false` for public listings without verified access.
Include competing releases in the same batch so the matcher can detect reprints.

```json
[
  {
    "title": "Coastal Adventures",
    "creator": "Example Studio",
    "url": "https://www.myminifactory.com/object/3d-print-coastal-adventures-101",
    "owned": true,
    "profile": "numbered",
    "entries": ["007 - Sea Witch (Large)", "008 - Sea Witch Casting (Large)"]
  }
]
```

```sh
uv run stl-curator mmf-releases --vault PRIVATE_VAULT --releases releases.json
```

Choose the profile per creator and release. The default `numbered` profile compares
the integer prefix and all words in the folder label. The `legacy` profile accepts
unnumbered inventory lines and requires the same explicit parenthesized size and
name on both sides. Both check the creator, ignore case and punctuation, and
require a unique entry for every source folder in one release.

Models can share the same reviewed folder. Distinct folders claiming one entry,
partial coverage, duplicate labels, reprints and conflicting release IDs need
review. The matcher checks `source_folder` and `source_folders` and can also recover
folder assignments from the paired private records `Records/Curated membership.json`
and `Records/Source folders.json`. Keep those records current with the model notes.
Run the command on a consistent vault snapshot.

Save the JSON report alongside each private edition for replay. It includes the
input releases, relative note paths, evidence, reasons, rule version and confidence.
Membership is separate from gallery or product identity. A verified release can
confer ownership through that release only. It says nothing about an individual
purchase or current file availability. Neither command writes to the vault.

### Pose-count bundles

Use `profile` set to `poses` for a roster such as `Guard - 2 poses - 50mm base`.
A separate `Guard - bust` is ambiguous and requires review. Match a single folder
by name and exact positive integer `pose_count` only when the model already links
to a unique same-creator set note with the bundle's primary MMF ID. Keep base
diameters as source evidence. They do not establish scale or creature size.

## Triage candidate paths offline

Feed the full library and a subset of proposed candidate paths to the Python API.
Use integer listing IDs and POSIX paths relative to the same store. Archive keys
must come from a successful inventory. The helper reads no files.

```python
from stl_curator.mmf_triage import triage_candidates

report = triage_candidates(
    {1: {"title": "Gate", "creator": "Example Studio"}},
    {1: ["Terrain/City.zip"]},
    ["Other/Fence.stl"],
    {"Terrain/City.zip": ["Gate/left.stl"]},
)
assert report[1]["archive_members"] == {"Terrain/City.zip": ["Gate/left.stl"]}
```

Review `loose` matches first, then `archive` (every candidate is an indexed archive),
then `other`. A loose file or its parent directory takes priority over archive evidence.
Inspect `collisions` across all listings and `cross_creator` before recording a decision.
Normalized archive stems appear in `archive_titles`. Member folder names and file stems
appear independently in `archive_members`. Numeric set qualifiers and series names
following a support marker may flag collisions without qualifying for exact evidence.

For a complete, bounded LEGAL.txt notice, `legal_credit(text, creators)` recognizes
the explicit “models & encounters are copyrighted works” attribution against all
known creator names. It normalizes final Co. and Company, rejects multiple such
claims or ambiguous creator matches, and declines notices over 65,536 characters.
Limit decompression before decoding and skip truncated notices. Credits and
name matches alone establish neither a listing ID nor ownership.

## Compare MMF Object Parts

Use the published part filenames from the relevant listings together in one
batch so the report can detect shared names and repeated manifests.

```python
from stl_curator.mmf_parts import compare_parts

hits = compare_parts(
    {1: {"Sentry 2 Sup.stl": 1024}, 2: {"Sentry 1.stl": None}},
    {"Figures/Sentry_2_Sup (Repaired).STL": 1024},
    {"Figures/Guard.zip": {"Models/Sentry_1.stl": None}},
)
assert hits[1][0]["size"] == "equal"
assert hits[2][0]["member"] == "Models/Sentry_1.stl"
```

Use exact uncompressed byte counts or `None` for rounded, missing or compressed
sizes. A size conflict is retained for inspection. The comparator keeps pose
numbers, file extensions and support labels distinct. It compares basenames,
folds case, interword hyphens and space or underscore runs, and ignores a trailing ` (Repaired)`
before or after the extension. Pass each archive separately from its members.

Each hit records the published part, store path and optional member path.
`shared_with` lists other supplied IDs with this normalized filename.
`repeated` flags identical normalized filename manifests, independent of sizes.
`base` flags explicit base words such as “Army Base” or “Base2”.
Review shared parts, repeated manifests and conflicting sizes before linking.
Missing manifests limit conflict detection. Even matching names and sizes
do not establish ownership or prove byte identity.

For whole KB, MB or GB labels, use `display_consistent(byte_count, displayed)`
from the same module. This checks nearest binary units with half values rounded
up and returns `None` for unsupported formats. Compare an archive size only
with the published size for that archive. Rounded labels cannot prove an exact
size or rule out a different export of the same model.

## Creator aliases

Whole creator fields compare AG with Artisan Guild, AvG with Archvillain Games, and LotP or Lord of the Print with Rescale Miniatures. This comparison leaves original credits and ownership records intact. Gallery, release and duplicate matching still require their usual evidence.

For private review scripts, pass store-relative paths to the Python function stl_curator.creators.creator_signals. It groups matching paths by creator. Review any conflicting signals and collaboration labels before adding a credit. A shared title, a familiar export program or a publicly available model cannot establish which file you have.

## Compare set artwork

Use `stl_curator.mmf_triage.review_set_receipt` before escalating a receipt with a smaller set count. Pass the full library and empty labels for an initial screen. For `compare_artwork`, inspect both images and assign the same label only to visually matching models. Count each assembled model once. Exclude scale figures, supports and separate parts.

For example, two huts in a package and the same two huts plus a tower in a listing yield `subset` with the tower listed as additional. Record the purchase separately from local coverage. Verify the archive contents before marking anything missing. Preserve `review` for duplicate listings or unsupported comparisons. This helper compares reviewer annotations and does not inspect pixels or change ownership.
