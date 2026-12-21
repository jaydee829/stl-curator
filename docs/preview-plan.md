# Fallback preview planning

Use a reviewed map of source files to model notes. The planner reads that map, the inventory and only the mapped Markdown notes. It prints JSON to standard output. It never opens a mesh or slicer project, renders an image or writes to the vault.

```shell
uv run stl-curator preview-plan --vault /data/vault --owners file-notes.json --inventory inventory.jsonl
```

The owner map is a JSON object, for example `{"Figures/Ranger.lys":"Models/Ranger","Figures/Ranger.stl":"Models/Ranger"}`. Each inventory line is a JSON object such as `{"path":"Figures/Ranger.stl","size":80235}` with a size in bytes. Paths are relative to the printed model store and vault respectively. Use the same spelling in both inputs. The Markdown extension on a note key is optional. Only mapped items and models are eligible. A missing kind defaults to item. Use a stable vault snapshot.

- `suggestions` contains at most one source per image-less model. First consider Lychee and Chitubox files sharing a meaningful word with the title. For STL candidates, prefer non-accessories over standalone bases and connectors, then explicit whole, assembled or complete filenames, unsupported files and larger sizes. Empty files and macOS sidecars are skipped. The exact filename identifies the suggestion. Check its contents before choosing artwork. A project may lack a usable preview and a selected mesh may depict only one part.
- `missing_pose_previews` lists pose headings without an embedded image, even if other parts of the note have artwork. This looks for headings beginning with Pose and direct subheadings under Poses. It skips common reference headings such as Pose and base pairing.
- `unresolved` lists image-less notes without a qualifying candidate.

The planner recognizes ordinary inline Markdown images, HTML image tags and Obsidian image embeds in the note body. It does not verify image targets or parse every Markdown extension. Keep the report private because it includes paths and model names.

## Chitubox review

A `chitubox` suggestion identifies a project worth checking. Inspect the actual image before using it. A project thumbnail may show only the raft or supports.

Open a local project in binary mode and pass the stream at byte zero to `stl_curator.chitubox_preview.read_preview` to get a Pillow image. The reader accepts a 400 × 300 embedded preview in the supported run-length layout. For a single-model file, rewind and use `read_model` to obtain the stored triangles without supports or plate transforms. The latter requires a terminal float32 triangle block of at most two million faces. Both readers raise `ValueError` on unsupported layouts.

Use `ordered_match(project_triangles, stl_triangles)` when the source names agree. For ordered meshes of at least 100 triangles it checks every vertex after rigid alignment within 0.0001 mm per coordinate. A negative result can reflect reordering or scaling. Keep the source STL and every slicer project separately, even for matching geometry.
