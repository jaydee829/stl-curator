# Retire a development workspace

Run the audit from a trusted stl-curator checkout. Reports contain local paths, branch names and potentially private filenames. Keep them outside the repository and the folders under review. The commands below are for PowerShell 7 with Git, GitHub CLI and uv.

## Inventory each clone

Point `$clone` at the checkout to inspect and `$private` at an existing private report folder. Check the remote before collecting PRs. Repeat for independent clones.

```powershell
git -C $clone remote get-url origin
git -C $clone fetch origin
gh pr list --repo jaydee829/stl-curator --state merged --limit 500 --json number,headRefName,headRefOid,baseRefName,mergedAt,isCrossRepository | Set-Content "$private/merged.json" -Encoding utf8
uv run python -m stl_curator.cleanup_audit --git $clone "$private/merged.json" | Set-Content "$private/workspace.json" -Encoding utf8
git -C $clone ls-remote --heads origin
```

Check each exit status. Discard incomplete reports. The audit only reads local Git data and the supplied snapshot. Tracking refs can be stale. An exact name and tip match to a same-repository PR merged into main identifies candidates even after a squash merge. Missing evidence, a changed tip or an older PR outside the snapshot needs separate review. Compare remote tips again immediately before retirement. Protect active PRs, main, default and protected branches, and any branch used by another checkout.

1. Keep the primary checkout, local configuration, ignored assets and stashes. Inspect all status lines including ignored directories marked `!!`. Investigate locked, unavailable, detached and untracked worktrees. Check background jobs and editors for paths still in use.
2. Back up commits and refs with a private Git bundle and verify the bundle. Save working files and ignored private material separately. Verify that the primary checkout can fast-forward to main before switching away from a retired branch.
3. After reviewing the exact paths, remove clean linked checkouts individually with `git worktree remove` from the primary checkout. Never force removal. Run `git worktree prune --dry-run` to inspect missing registrations. Independent clones require their own audit.
4. Use `git branch -d` on individually checked local branches. If Git refuses a squash merge, retain the branch for explicit review. For remote retirement, confirm the branch is unused and require a lease on the reviewed SHA. Never mass-delete by name pattern. Recheck worktrees, refs and remote heads afterward.

## Compare pilot copies

```powershell
uv run python -m stl_curator.cleanup_audit --compare $candidate $retained | Set-Content "$private/pilot.json" -Encoding utf8
```

Use separate, stationary, trusted directories. Each candidate file needs an independent file with the same relative path and identical bytes. Hidden files count. Missing paths refer to the retained side. Differences, Git metadata, links and blocked paths require review. The report measures file content only. It cannot establish that a directory is unused or preserve timestamps, permissions, alternate streams or empty directories.

Keep source models, authoritative vaults, review logs, history targets, original artwork, decision bundles and monitoring baselines. Check Obsidian registrations, bookmarks, scripts, image paths and mobile links. Archive uncertain pilots and staging work privately before retiring them. Verify the archive and replay a copy into a fresh location. Check links, feedback and a read-only monitoring pass before releasing any old location. The audit never moves or deletes files.
