# Fallback preview planning

Use a reviewed map of source files to model notes. The planner reads that map, the inventory and only the mapped Markdown notes. It prints JSON to standard output. It never opens a mesh or slicer project, renders an image or writes to the vault.

```shell
uv run stl-curator preview-plan --vault /data/vault --owners file-notes.json --inventory inventory.jsonl
```

The owner map is a JSON object, for example `{"Figures/Ranger.lys":"Models/Ranger","Figures/Ranger.stl":"Models/Ranger"}`. Each inventory line is a JSON object such as `{"path":"Figures/Ranger.stl","size":80235}` with a size in bytes. Paths are relative to the printed model store and vault respectively. Use the same spelling in both inputs. The Markdown extension on a note key is optional. Only mapped items and models are eligible. A missing kind defaults to item. Use a stable vault snapshot.

- `suggestions` contains at most one source per image-less model. Prefer a title followed by a single whole, assembled or complete marker over a part project or a qualified variant. For example, prefer Knight_Complete.stl over Knight_Rider.lys and Knight_Complete_Armor.stl. Prefer the exact model name and complete variants over parts. For multipart models with no assembly preview, favor a named body or torso, then a head, over limbs and standalone bases. A model labeled with or without a base remains a model variant. Lychee and Chitubox projects must share a meaningful word with the title. For STL candidates, prefer non-accessories over standalone bases and connectors, then explicit whole, assembled or complete filenames, unsupported files and larger sizes. Empty files and macOS sidecars are skipped. The exact filename identifies the suggestion. Check its contents before choosing artwork. A project may lack a usable preview and a selected mesh may depict only one part.
- `missing_pose_previews` lists pose headings without an embedded image, even if other parts of the note have artwork. This looks for headings beginning with Pose and direct subheadings under Poses. It skips common reference headings such as Pose and base pairing.
- `unresolved` lists image-less notes without a qualifying candidate.

The planner recognizes ordinary inline Markdown images, HTML image tags and Obsidian image embeds in the note body. It does not verify image targets or parse every Markdown extension. Keep the report private because it includes paths and model names.

## Chitubox review

A `chitubox` suggestion identifies a project worth checking. Inspect the actual image before using it. A project thumbnail may show only the raft or supports.

Open a local project in binary mode and pass the stream at byte zero to `stl_curator.chitubox_preview.read_preview` to get a Pillow image. The reader accepts a 400 × 300 embedded preview in the supported run-length layout. For a single-model file, rewind and use `read_model` to obtain the stored triangles without supports or plate transforms. The latter requires a terminal float32 triangle block of at most two million faces. Both readers raise `ValueError` on unsupported layouts.

Use `ordered_match(project_triangles, stl_triangles)` when the source names agree. For ordered meshes of at least 100 triangles it checks every vertex after rigid alignment within 0.0001 mm per coordinate. A negative result can reflect reordering or scaling. Keep the source STL and every slicer project separately, even for matching geometry.

## Review projects against their source files

```shell
uv run stl-curator project-review --store-root /data/models --owners file-notes.json --credits creator-credits.json
```

This optional pass reads the mapped files and prints a private JSON report. It leaves the vault, source files and ownership map untouched. The separate `preview-plan` command still reads metadata only.

- Prefer the stored source mesh for an unobstructed view. Fall back to inspecting the thumbnail for projects without a readable single model. An unreadable project is unavailable. Missing artwork leaves identity open.
- Use the embedded STL label only to select a unique mapped file in the same folder. Compare case, underscores and spaces consistently. Ignore labels containing paths. Ambiguous or missing candidates remain unresolved.
- Check all ordered triangle vertices after rigid alignment. If that fails, test a single positive uniform scale, reporting project size divided by STL size. For example, 0.5 means half scale. Reflections, shape changes and reordered vertices cannot establish a match through this rule. Preserve separate print configurations. Binary STLs are limited to 3.2 million faces and text STLs to 32 MiB.
- Supply optional reviewed credits in the form `{"confirmed":{"Models/Guard v4":{"creator":"HeroForge"}}}`. The report canonicalizes HeroForge to Hero Forge. Suggest credits only for explicitly versioned filenames with the same base name and parent folder, such as Guard v4 and Guard v5 1. Conflicting credits or creator signals block a suggestion. Keep each version and its own geometry separate. A project extension or matching filename alone cannot establish a creator.

For missing MMF artwork, `stl_curator.duplicate_art.mmf_artwork_retry` can suggest a direct asset URL for a double-encoded space in a recognized image path. The helper does no fetching. Retain the original link and verify the picture. Shared artwork and support-obscured thumbnails require independent evidence.
For numbered multipart exports the planner recognizes full unsplit meshes, including the spelling Unsplited. It treats a standalone support label as evidence of a supported export when comparing otherwise equivalent meshes.
