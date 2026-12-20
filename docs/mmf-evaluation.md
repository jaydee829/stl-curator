# Evaluate release membership

Keep both inputs and all results in private storage. Prepare labels independently
of the matcher. Use the exact relative note path, creator and numeric release ID.

```json
[
  {"note":"Models/Mage.md","creator":"Test Studio","mmf_release_id":42},
  {"note":"Models/Other.md","creator":"Test Studio","mmf_release_id":null}
]
```

Use null only for a reviewed note with no valid release in this candidate set.
Omit uncertain notes. Split a benchmark into separate runs if the same note
could legitimately have several release IDs.

```sh
uv run python -m stl_curator.mmf_evaluate --report release-report.json --truth reviewed.json
```

The report comes from `mmf-releases`. Each exact, case-sensitive note path
appears once per input. Overall and per-creator totals count the union.

- **Correct** and **false matches** count automatic matches against reviewed labels.
- **Deferred** counts reviewed notes queued for manual review, including confirmed negatives.
- **Missing predictions** counts reviewed notes absent from the report.
- **Unknown truth** counts report rows without a label. Their creator comes from the
  report or defaults to `(unattributed)`. Reviewed rows use the reviewed creator.
- **Precision** divides correct matches by all scored automatic matches.
- **Coverage** divides scored automatic matches by all reviewed notes, including
  missing predictions and confirmed negatives. Unknown truth affects neither ratio.

Ratios range from zero to one and are null for empty denominators. Compare runs
on the same labels and candidate set. These metrics assess release membership
only. They do not validate ownership or local file availability.
