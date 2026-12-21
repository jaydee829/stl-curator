# Creator research after initial curation

A missing sculptor is a valid catalog state. Keep a descriptive title, model and
source links, useful tags and a preview even when authorship is unresolved.

Run `uv run stl-curator attribution-review notes.json evidence.json`.
The first file maps model note keys to their existing frontmatter. The second
maps the same keys to lists of new evidence. For example

```json
{"Scout":[{"source":"campaign:42/update:7","sculptor":"AG","campaign_creator":"Publisher"}]}
```

Use stable source identifiers such as `mmf:123` or `index:123`. Put declined
identifiers in the note's `rejected_sources` list. An unqualified number cannot
distinguish providers. A distributor, publisher or campaign creator alone
does not establish the sculptor. Use a separate record per competing claim.

The report proposes status and tags without writing to the vault. Review the
`review` section, then keep the report privately and supply it with
`--previous report.json` on the next run. Only advance this checkpoint after
processing the queue. Corrected evidence for the same source reopens review.
Never commit personal exports, notes or reports.
