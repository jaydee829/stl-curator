# Item-first catalog: implementation plan

- #1 Inventory: read explicitly selected folders without opening model/archive contents. Distinguish sets, items, choices, and parts. Stable root-scoped IDs and an explicit review queue; test ambiguous names and files reached by aliases.
- #2 Notes: take structured records, emit concise item and set notes and machine-readable manifests under a distinct namespace. Preserve user prose, corrections, and tags. Do not mutate legacy notes or cache inputs.
- #3 Images: select only evidenced item/pose matches. Stage bounded thumbnails outside the vault and leave a link fallback; test matching, ambiguity, path validation, and file limits.
- Integration: add an explicit catalog subcommand with a dry run, an adapter, a compact entry note, and a review manifest. Reject output under the store or through aliases. No Git upload of user records.
- #4 Windows: after tests and independent review, use a few explicit source folders in a separate local vault. Verify a rerun, note counts and links, and safe handling of ambiguity. Inspect actual UI only if controls permit; share the real sample notes privately.
