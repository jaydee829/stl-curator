"""Compare creator-supplied release inventories to local model folders."""

import json
import re
from pathlib import Path, PurePosixPath
from typing import Annotated

import typer
from yaml import YAMLError

from stl_curator.catalog_command import _ordinary_chain
from stl_curator.mmf import ListingIndex, _object_id, listing_index
from stl_curator.mmf_match import _creator, _folders, _tokens

_NUMBER = re.compile(r"([0-9]{1,12})\s*[-–—]\s*(.+)")
_POSE = re.compile(
    r"-?\s*(.+?)\s+[-–—]\s+(?:([1-9]\d*)\s+poses?\s*[-–—]\s*\d+\s*mm\s+base|bust)", re.IGNORECASE
)
_SIZE = re.compile(r"\((tiny|small|medium|large|huge|gargantuan|colossal)\)$", re.IGNORECASE)


def _parts(label: str) -> tuple[int | None, tuple[str, ...]]:
    m = _NUMBER.fullmatch(label)
    if m:
        return int(m[1]), _tokens(m[2])
    return None, _tokens(label)


def _release(row: dict) -> dict:
    if not isinstance(row, dict) or not (identity := _object_id(row.get("url"))):
        raise ValueError("Expected an MMF release URL.")
    profile = row.get("profile", "numbered")
    entries = row.get("entries")
    if isinstance(entries, str):
        entries = [s.strip() for s in entries.splitlines() if s.strip()]
    if (
        profile not in ("numbered", "legacy", "poses")
        or not isinstance(row.get("owned"), bool)
        or not _creator(row)
        or not isinstance(row.get("title"), str)
        or not row["title"].strip()
        or not isinstance(entries, list)
        or not entries
    ):
        raise ValueError(f"Invalid release metadata for {identity}")
    lines = []
    for line in entries:
        if not isinstance(line, str) or len(line.splitlines()) != 1:
            raise ValueError("Expected one label per release entry")
        line = line.strip()
        number, name = _parts(line)
        if profile == "poses":
            if not _POSE.fullmatch(line):
                raise ValueError(f"Expected model, pose count and base or bust for {identity}")
        elif not name or (number is None) != (profile == "legacy"):
            raise ValueError(f"Check entries and profile for {identity}")
        lines.append(line)
    return {
        "mmf_id": identity,
        "url": row["url"].partition("?")[0],
        "title": row["title"].strip(),
        "creator": row["creator"],
        "owned": row["owned"],
        "entries": lines,
        "profile": profile,
    }


def _relative(value: object) -> bool:
    return (
        isinstance(value, str)
        and bool(value)
        and "\\" not in value
        and ":" not in value
        and all(p not in ("", ".", "..") for p in value.split("/"))
    )


def _reviewed(vault: Path) -> dict[str, set[str]]:
    membership = vault / "Records/Curated membership.json"
    source = vault / "Records/Source folders.json"
    for p in [membership, source]:
        _ordinary_chain(p)
    if not membership.exists() or not source.exists():
        return {}
    folders = json.loads(source.read_text(encoding="utf-8-sig"))
    data = json.loads(membership.read_text(encoding="utf-8-sig"))
    if (
        not isinstance(folders, list)
        or not all(map(_relative, folders))
        or not isinstance(data, dict)
        or not isinstance(data.get("items"), list)
    ):
        raise ValueError("Invalid reviewed folder records")
    roots = set(folders)
    result: dict[str, set[str]] = {}
    for item in data["items"]:
        if (
            not isinstance(item, dict)
            or not _relative(item.get("note"))
            or not isinstance(item.get("files"), list)
        ):
            raise ValueError("Invalid reviewed membership")
        note = "Models/" + item["note"]
        if note in result:
            raise ValueError("Duplicate reviewed note")
        result[note] = set()
        for file in item["files"]:
            if not _relative(file):
                raise ValueError("Expected store-relative membership paths")
            parents = {p.as_posix() for p in PurePosixPath(file).parents} & roots
            if len(parents) != 1:
                result[note] = set()
                break
            result[note].update(parents)
    return result


def _set_path(vault: Path, index: ListingIndex, note: dict, identity: int) -> str | None:
    refs = index.references.get(identity, [])
    if len(refs) != 1:
        return None
    path = refs[0]
    meta = index.notes[path]
    rel = path.relative_to(vault).as_posix()
    primary = meta.get("mmf_id") or _object_id(meta.get("mmf"))
    if (
        meta.get("kind") != "set"
        or not rel.startswith(("Sets/", "catalog/sets/"))
        or str(primary) != str(identity)
        or _creator(meta) != _creator(note)
        or meta.get("owned", True) is not True
    ):
        return None
    link = note.get("set")
    if link == f"[[{rel.removesuffix('.md')}]]":
        return rel
    if link == f"[[{path.stem}]]":
        matches = [p for p in vault.rglob("*.md") if p.name.casefold() == path.name.casefold()]
        if matches == [path]:
            return rel
    return None


def _compare(folder: str, releases: list[dict], pose_count: object) -> tuple[int | None, str, str]:
    """A conflicting number, repeated entry or reissue must be reviewed."""
    label = PurePosixPath(folder).name
    number, name = _parts(label)
    candidates = []
    for release in releases:
        for line in release["entries"]:
            if release["profile"] == "poses":
                m = _POSE.fullmatch(line)
                if m and _tokens(m[1]) == name:
                    exact = bool(m[2] and type(pose_count) is int and str(pose_count) == m[2])
                    candidates.append((release["mmf_id"], line, exact))
                continue
            n, key = _parts(line)
            if n is not None:
                if number != n and name != key:
                    continue
                exact = number == n and name == key
            else:
                if name != key:
                    continue
                exact = bool(_SIZE.search(label) and _SIZE.search(line) and len(name) > 1)
            candidates.append((release["mmf_id"], line, exact))
    if len(candidates) != 1:
        return None, "", "Multiple possible entries" if candidates else "No matching entry"
    identity, line, exact = candidates[0]
    if not exact:
        return None, line, "Conflicting number, name or missing size"
    return identity, line, ""


def match_releases(vault: Path, rows: list[dict]) -> dict:
    """Report release membership and scoped ownership without changing the vault."""
    if not vault.is_dir() or not isinstance(rows, list) or not rows:
        raise ValueError("Expected a vault and a nonempty array of releases")
    vault = vault.absolute()
    releases = [_release(row) for row in rows]
    by_id = {r["mmf_id"]: r for r in releases}
    if len(by_id) != len(rows):
        raise ValueError("Duplicate release ID")
    index = listing_index(vault)
    reviewed = _reviewed(vault)
    decisions: list[dict] = []
    claims: dict[tuple[int, str], set[str]] = {}
    for path, note in sorted(index.notes.items()):
        rel = path.relative_to(vault).as_posix()
        if not rel.startswith(("Models/", "catalog/items/")):
            continue
        group = [r for r in releases if _creator(r) == _creator(note)]
        explicit = set(_folders(note))
        folders = reviewed.get(rel, explicit)
        error = ""
        if not folders or (explicit and folders != explicit) or not all(map(_relative, folders)):
            error = "Missing or inconsistent folder evidence"
        many = note.get("source_folders", [])
        if (
            not isinstance(many, list)
            or not all(map(_relative, many))
            or ("source_folder" in note and not _relative(note["source_folder"]))
        ):
            error = "Malformed source folders"
        evidence = []
        ids = set()
        for f in sorted(folders):
            identity, line, reason = _compare(f, group, note.get("pose_count"))
            if line:
                evidence.append(line)
            if identity:
                ids.add(identity)
                claims.setdefault((identity, line), set()).add(f)
            error = error or reason
        if len(ids) != 1 or len(set(evidence)) != len(evidence):
            error = error or "Ambiguous folder coverage"
        chosen = next(iter(ids)) if not error else None
        if chosen and "mmf_release_id" in note and str(note["mmf_release_id"]) != str(chosen):
            error = "Keep existing release ID"
            chosen = None
        set_path = None
        if chosen and by_id[chosen]["profile"] == "poses":
            set_path = _set_path(vault, index, note, chosen)
            if not set_path or len(folders) != 1:
                error = "Pose list needs one folder and an unambiguous matching set"
                chosen = None
                set_path = None
        owned = bool(chosen and by_id[chosen]["owned"])
        decisions.append(
            {
                "note": rel,
                "set_path": set_path,
                "creator": note.get("creator") if _creator(note) else "",
                "status": "matched" if chosen else "review",
                "mmf_release_id": chosen,
                "ownership": "owned" if owned else "unverified",
                "ownership_source": "release" if owned else None,
                "evidence": evidence,
                "source_folders": sorted(folders),
                "reason": error or "Creator and complete release membership agree",
                "rule_version": 1,
                "confidence": "high" if chosen else "review",
            }
        )
    for d in decisions:
        identity = d["mmf_release_id"]
        if identity and any(len(claims[identity, s]) > 1 for s in d["evidence"]):
            d.update(
                status="review",
                set_path=None,
                mmf_release_id=None,
                ownership="unverified",
                ownership_source=None,
                confidence="review",
                reason="Distinct folders claim the same entry",
            )
    return {"releases": releases, "decisions": decisions}


def register(app: typer.Typer) -> None:
    """Register the offline membership command."""

    @app.command("mmf-releases")
    def mmf_releases(
        vault: Annotated[Path, typer.Option()], releases: Annotated[Path, typer.Option()]
    ) -> None:
        """Compare reviewed model folders to release inventories and print JSON."""
        try:
            _ordinary_chain(releases.absolute())
            rows = json.loads(releases.read_text(encoding="utf-8-sig"))
            typer.echo(json.dumps(match_releases(vault, rows), indent=2))
        except (ValueError, OSError, YAMLError) as exc:
            raise typer.BadParameter(str(exc)) from exc
