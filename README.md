# STL Curator

Build a searchable Markdown catalog of 3D models, poses, assembly options and release membership.

Use Python 3.11 or newer and run `uv sync --locked`. Run `uv run stl-curator --help` for available commands. Keep generated catalogs and account data private.

- [Monitor a reviewed catalog](docs/monitor.md) for new files, changed evidence, exact copies and MMF acquisitions.
- [Duplicate review](docs/duplicates.md) covers read-only file, geometry and catalog comparisons.
- [MyMiniFactory](docs/mmf.md) explains library reconciliation.
- [Project design](STL_CURATOR_SEED.md) describes the original architecture.
- [Preview planning](docs/preview-plan.md) suggests fallback artwork sources and lists missing pose images.

## Review interchangeable hands and weapons

Run `uv run stl-curator bits "Records/Full store/file-notes.json"` from a project environment with the path to a private full-store file map. The command prints JSON grouped by accessory note, model note and shared part. Keep this output private. It contains source paths.

- Review the original relative paths, including pose, scale, grip and handedness. Folder names include Bits, Standalone, Hands, Weapons and Interchangeable Hands or Weapons. A note that also contains bodies outside these folders stays a model.
- Verify each relationship with the release, kit contents or assembly guide. Treat standalone parts as alternatives that may need resizing. Matching filenames alone cannot establish fit or creator.
- Keep supplied combinations with their pose. Add reciprocal links between reviewed model and accessory notes, retaining one owner per file. Record the evidence with the vault for replay. Leave generic packs available in the bits index without guessing a body.

Add `--context` to rank suggestions by shared release folder, named range or character, then matching equipment. Add `--inventory inventory.jsonl` to include nearby artwork and instructions from relative `path` entries. This implies `--context`.

A folder needs supporting evidence such as a release marker, matching range, modular guide or another model with matching equipment. Detached packs can still be found by name. The report gives one row per candidate pair. The two example paths locate the notes. They do not describe a verified pairing. The parts field retains the exact normalized name matches. Inspect the references before approving links. Keep a set-only association if the evidence supports membership but leaves compatibility uncertain.
- [Review follow-up](docs/review-followup.md) replays repeated-title rulings and checks creator evidence from verified set memberships.


### Assembly previews

Use `uv run stl-curator assembly-preview "path/to/one/Unsupported"` on a **single
model's flat parts folder**. This prints a review proposal using relative STL
names. Pass `--output fresh-directory` outside the source folder to render front
and rear WebPs per candidate with pyrender. Use `--up y` for Y-up exports
(default Z). Rendering needs a working OpenGL context. Choose a new destination
if an interrupted render leaves partial output.

The planner requires one body or torso and a connected graph of bounding boxes
(with a 1% tolerance relative to the smaller part). It skips labeled supports,
plates and duplicate no-base exports, rejects nearly coincident part centers
and keeps open and closed wings separate. A full left/right wing pair takes
precedence over split exports. Unrecognized STLs or a whole export block the
suggestion. An empty object means there was no suggestion.

Only use a folder of matching parts in a common coordinate frame. Bounding
boxes cannot prove that joints fit or distinguish every unrelated piece,
unlabeled layout or pose variant. Review the file list and views together.
The renderer keeps original relative positions. It never writes to the vault.

### Recovering missing creator credits

Run `uv run stl-curator source-recovery local.json references.json` on private exports.
The local object maps note names to relative file paths and byte counts, for example
`{"Archer":{"Elves/Elven Archer.stl":12345}}`. Supply a list such as
`[{"name":"Elven Archer.stl","bytes":12345,"creator":"Publisher","guest":"Sculptor"}]`.
Omit guest unless the delivery explicitly credits a guest maker.

The command prints leads and never contacts providers or writes notes. It requires
the same case-insensitive basename and positive byte count, filters common parts,
and retains conflicting credits. Paired Adventuring and Storytelling files within
one model can point to different releases. Compare each pose to the release artwork
and roster before linking. File size, dates and subscriptions alone cannot establish
authorship. Record confirmed evidence privately and replay it with the vault.

## Workspace maintenance

Use the [cleanup audit](docs/cleanup.md) to check worktrees, merged branch tips and private pilot copies before retiring a development workspace.
