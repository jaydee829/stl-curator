# AGENTS.md

Instructions for AI coding agents working in this repository. The project design
lives in `STL_CURATOR_SEED.md`; Claude-specific guidance is in `CLAUDE.md`.

## Project Memory System

This project maintains institutional knowledge in `docs/project_notes/` for consistency across sessions.

### Memory Files

- **bugs.md** - Bug log with dates, solutions, and prevention notes
- **decisions.md** - Architectural Decision Records (ADRs) with context and trade-offs
- **key_facts.md** - Project configuration, conventions, important URLs (never secrets)
- **issues.md** - Work log with ticket IDs, descriptions, and URLs

### Memory-Aware Protocols

**Before proposing architectural changes:**
- Check `docs/project_notes/decisions.md` for existing decisions
- The founding design decisions are recorded as ADR-000 (anchored to `STL_CURATOR_SEED.md`) and require a superseding ADR to change
- If a proposal conflicts with an existing ADR, acknowledge the existing decision and explain why a change is warranted

**When encountering errors or bugs:**
- Search `docs/project_notes/bugs.md` for similar issues
- Apply known solutions if found
- Document new bugs and solutions when resolved

**When looking up project configuration:**
- Check `docs/project_notes/key_facts.md` for configuration, conventions, and URLs
- Prefer documented facts over assumptions

**When completing work on tickets:**
- Log completed work in `docs/project_notes/issues.md`
- Include ticket ID, date, brief description, and URL

**When user requests memory updates:**
- Update the appropriate memory file (bugs, decisions, key_facts, or issues)
- Follow the established format and style (bullet lists, dates, concise entries)

### Style Guidelines for Memory Files

- **Prefer bullet lists over tables** for simplicity and ease of editing
- **Keep entries concise** (1-3 lines for descriptions)
- **Always include dates** for temporal context
- **Include URLs** for tickets, documentation, monitoring dashboards
- **Manual cleanup** of old entries is expected (not automated)

## Pull request review

- Before reporting work complete or requesting a merge, verify CI and read the automated review for the current head commit. Check review summaries, inline threads, PR conversation, bot reactions and check annotations.
- If no review has arrived, request the configured automated review and follow up. A green build or an empty thread list alone does not confirm review.
- Evaluate findings, fix valid issues, rerun relevant checks and confirm review of the updated commit. Explain any outstanding findings or unavailable review and keep the PR pending.
