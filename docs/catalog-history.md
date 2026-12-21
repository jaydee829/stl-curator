# Link an earlier catalog to its successors

Keep the old vault as a private, versioned archive. Register it in Obsidian under a unique folder name. Keep both vaults on the same volume and preserve their relative locations. The command reads the archived catalog and writes only a new history page in the current vault.

1. Generate a fresh v2 catalog in a separate vault covering all the old items. Apply the complete reviewed decisions, including the desired set memberships. Use distinct new decision keys for split or joined models. Verify the new index and set pages. Keep the previous edition intact.
2. Compare both `catalog/inventory.json` files. Record each previous item ID and its successor ID in a private JSON file. Include unchanged items. Use one row per distinct pair, repeating the source for a split or the destination for a join. Use the actual set IDs or JSON null for standalone items. For example, a split into two members of one set could look like this.

```json
{
  "schema_version": 1,
  "store_id": "studio",
  "aliases": [
    {"from": "cart", "from_set": null, "to": "front", "to_set": "market"},
    {"from": "cart", "from_set": null, "to": "back", "to_set": "market"}
  ]
}
```

3. Run `uv run stl-curator catalog-history --prior ARCHIVE --vault CURRENT --aliases aliases.json`. A v1 archive lacks a logical store ID, so verify its origin yourself before approving the mapping. Both formats use store-relative POSIX paths. The command compares each earlier assigned file by path, byte size and nanosecond modification time across the inventories. It checks item identities, set membership and the complete list of aliases. New items are allowed. Missing files, changed evidence or conflicting assignments require review. This is an inventory comparison. Use monitoring separately to check live files.
4. Open `catalog/History.md` in the new vault. Follow the left-hand Obsidian links to inspect prior annotations and references. The links on the right lead to current notes. Resolve each flagged split or join manually before copying any prose or changing backlinks. The command never transfers text. Keep the alias file and both vaults together.
5. Repeat the same full catalog command to link history from the current index. Repeat the history check after rebuilding. An identical page stays untouched. A different history needs a new edition. Keep using the complete decision file for bounded scans so omitted reviewed members pause publication. Use reconciliation for partial inspections.
