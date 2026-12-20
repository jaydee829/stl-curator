# Add owned releases to Obsidian

Start with the same private JSON array used by `mmf-releases`. Include all
candidate releases from a creator, including known reissues. A partial list can
hide ambiguous membership. Only supply `owned: true` for releases confirmed in
your library.

```json
[
  {
    "creator": "Example Studio",
    "title": "Star Patrol Set",
    "url": "https://www.myminifactory.com/object/3d-print-star-patrol-42",
    "owned": true,
    "entries": ["101 - Pilot (Medium)", "102 - Scout (Large)"]
  }
]
```

For optional group artwork, supply a JSON object such as
`{"42":"Images/Star Patrol.webp"}`. Use an existing image in the vault. Keep
the path relative and use forward slashes. Review that the image depicts the
whole release. Omit `--artwork` if you have no reviewed image.

```sh
uv run stl-curator mmf-enrich --vault PRIVATE_VAULT --releases releases.json --artwork covers.json
uv run stl-curator mmf-enrich --vault PRIVATE_VAULT --releases releases.json --artwork covers.json --apply
```

The default command previews changes. Inspect the proposed links, keep a vault
checkpoint and pause concurrent edits before applying. Each run recomputes
membership from the input inventories and current notes. Review messages skip
the affected changes while allowing independent changes. The operation is
repeatable and writes one file at a time. If interrupted, inspect the vault
and preview again before resuming.

- New owned release pages go under `MMF/Releases/` with the group image if
  supplied, linked models and the creator inventory. Inventory rows may include
  individual poses. You can use [the library importer](mmf.md) separately for
  standalone listings. Import releases here first to reserve their identities.
- Existing owned release pages with a unique matching primary ID and creator are
  reused at their current paths. Existing pages are never regenerated. A review
  message highlights differences, including new backlinks or cover selections,
  so you can update those pages manually.
- For the `poses` profile, an owned listing can correspond directly to a curated
  set. The model's existing `set` link must resolve uniquely to the same
  creator's set page with the listing's primary ID. A matching model receives
  a release link to that page. The set page and its artwork remain untouched.
  Missing, ambiguous or explicitly unowned sets require review.
- An unambiguous model receives a `release` wikilink, `mmf_release_id`,
  `ownership: owned` and `ownership_source: release`. An existing set, individual
  product or pose link stays intact. Partial or conflicting ownership and
  release fields are left for review. Removing all four properties makes a note
  eligible again. Keep at least one field to retain a manual decision.
- The command makes no local file availability claims. It never fetches URLs,
  downloads models or assigns individual entitlements to every inventory row.
