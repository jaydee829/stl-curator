# Private MyMiniFactory snapshots

Use `mmf-snapshot` to compare JSON captures made from the signed-in **Library →
All Objects** view. The command runs offline. It trusts your capture and cannot
verify the account, source page or a claim of ownership.

1. Save the result count with your capture notes. Use either the full unfiltered
   library or a single creator filter. Clear search terms and download filters.
2. Record the visible object title, creator, public object URL and download label
   from each library card. Use `true` for Downloaded and `false` for Download.
   Exclude recommendations, likes, wishlist items and cards with uncertain access.
   Never include cookies, account identifiers or direct download URLs.
3. Keep the input and output outside the public checkout. Use a separate snapshot
   series per account and scope. Specify `--creator` on every creator-filtered run.
   Omit it only for library-wide captures.

Example private input for a single creator with one result

```json
[
  {
    "title": "Boat",
    "creator": "Example Studio",
    "url": "https://www.myminifactory.com/object/3d-print-boat-42",
    "owned": true,
    "mmf_downloaded": false
  }
]
```

```sh
uv run stl-curator mmf-snapshot --capture day1.json --creator "Example Studio" --expected 1 --output first.json
uv run stl-curator mmf-snapshot --capture day2.json --creator "Example Studio" --expected 2 --previous first.json --output second.json
```

The command refuses to overwrite files. Omitting `--output` prints private JSON.
It strips URL query strings, normalizes whitespace and collapses identical rows
by object ID. Conflicting rows, empty captures, mixed creator scopes and counts
above the supplied total stop the comparison. A snapshot is marked complete
only when its distinct ID count equals the supplied total. An omitted total
or fewer distinct IDs means partial coverage. Count agreement alone cannot
detect stale or incorrectly filtered source data.

## Reading a comparison

- `listings` contains only the current observations. Use this array alone for a
  reviewed [owned library import](mmf.md). One card can represent a whole release.
- `added` contains IDs never seen in this series. The first run lists every ID.
- `changed` reports IDs whose title, creator, URL or download label changed
  since their last observation.
- `not_seen` contains previously recorded IDs absent from this capture.
  `history` keeps their last known rows for future comparisons. A returning
  ID with unchanged metadata simply moves back into `listings`.

Unseen records never trigger deletion or revocation. The website's download
history cannot establish whether files exist locally. This command never
downloads models or edits notes.
