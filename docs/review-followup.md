# Review follow-up

Run `uv run stl-curator review-followup snapshot.json` to print pending comparisons and suggested creators. Keep the snapshot and output private. The command writes nothing.

```json
{
  "pairs": [{"notes":["A","B"], "images":["image1","image2"]}],
  "decisions": [{"notes":["A","B"], "images":["image1","image2"], "decision":"distinct", "reason":"Different poses and equipment"}],
  "notes": {"A":{"set":"[[Sets/Guards]]"}, "B":{}},
  "sets": {"Sets/Guards":{"mmf_release_ids":[12]}},
  "listings": {"12":{"creator":"Example Studio"}}
}
```

Use the pairs from the repeated-title report. Keep one decision per reviewed pair and image combination. Use stable note IDs and immutable image identifiers or content hashes, with null for an unavailable image. A matched or distinct decision hides only that combination. A pending decision keeps it visible. If underlying files change without a new image ID, invalidate the affected decisions before replay. Retain evidence and original files.

Supply reviewed membership metadata only. Each note or set can have a creator, a verified mmf_id and a list of mmf_release_ids. The set field points to an exact set ID. Use the listing metadata keyed by decimal ID. Exclude guesses, collaborative sets with mixed credits and unverified assignments. The command skips existing credits, unresolved references and conflicts. Review the evidence before recording a suggestion. A creator credit alone never establishes a download, a complete release or identical geometry.
