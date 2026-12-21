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

## Related model evidence

A note, set or listing with a populated `creators`, `collaborators` or `collaboration` field blocks a single-studio suggestion. Record both names when a release cover identifies two studios. Keep component-level credits separate.

For modular equipment tagged `bits`, supply the reviewed `related_models` links and each corresponding model's `bits` links. The planner checks that the links are reciprocal and all the linked models have compatible credits.

For file evidence, include every owned path in each note's `files` list and supply `digests` at the top level, mapping each nonempty file path to its full SHA-256 digest. A source note must contain every digest in the proposed subset, including at least one common non-base mesh. Check individual parts for reuse across kits before accepting a credit. Keep all originals.

Surface review also compares same-folder variants ending in no base, nobase, without base or baseless. Compare the actual pose and equipment against an independent creator reference. Partial geometry can support a variant attribution after visual review. It cannot establish exact equality. Repeated advertising artwork cannot establish identical package contents.

## Model families

Run `uv run stl-curator family-review file-notes.json` on the private mapping
of store-relative paths to owning note IDs. The command prints JSON and writes
nothing. For example, map `Kit/Guard.stl` and `Kit/Guard_no_base.stl` to two
different notes to see the proposed family and the source paths for each.

The planner compares different labels within one folder. It keeps pose numbers
and tree dimensions separate. Scale percentages, head and base pairs, thicker
or missing bases, printer technologies, tree sections and token angles can yield
review candidates. A note covering multiple model stems is skipped. Compare the
geometry, renders and creator evidence first. Only after confirmation, retain
the original paths, images and edits under variant headings in one model note.

The exempt list includes notes whose paths are all under Non-miniatures.
They remain searchable and eligible for family review. Source recovery skips
files in that category, as do path and version credit suggestions. The follow-up
command skips creator suggestions for notes with that category or exclusively
non-miniature files and source folders. It also honors explicit
`identification_status: exempt` and `credit_priority: low` on notes.
Existing credits and comparison decisions stay intact.
