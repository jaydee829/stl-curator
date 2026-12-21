"""Portable private curation records for the named Models and Sets vault layout."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path, PurePosixPath
from typing import Annotated
from urllib.parse import unquote

import frontmatter
import typer

from stl_curator.catalog_art import root_image
from stl_curator.catalog_command import _ordinary_chain
from stl_curator.catalog_inventory import _id, _scan
from stl_curator.catalog_notes import _check_relative_path
from stl_curator.catalog_previews import _relative_art_path
from stl_curator.duplicate_scan import _walk

_MEMBERS = "Records/Curated membership.json"
_MACHINE = "Records/Machine inventory.json"
_RECEIPT = "Records/Replay receipt.json"
_MEDIA = {".jpeg", ".jpg", ".png", ".webp"}
_MARKER = "{{store_uri}}/"
MODEL_SUFFIXES = {".stl", ".lys", ".obj", ".chitubox", ".ctb", ".3mf"}


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _child(parent: Path, name: str) -> Path:
    _check_relative_path(name)
    if _relative_art_path(name) is None or any(
        part.startswith(".") for part in PurePosixPath(name).parts
    ):
        raise ValueError(f"Unsafe catalog path {name}")
    p = parent / name
    _ordinary_chain(p.absolute())
    return p


def _separate(*paths: Path) -> None:
    for i, p in enumerate(paths):
        _ordinary_chain(p.absolute())
        for other in paths[:i]:
            if p.resolve().is_relative_to(other.resolve()) or other.resolve().is_relative_to(
                p.resolve()
            ):
                raise ValueError("Use separate store, vault and bundle directories.")


def _files(root: Path, full: bool = False) -> list[Path]:
    files = []
    folders = ["Models", "Sets", "Records", "MMF", "Images"]
    if full:
        folders.extend(["Browse", "Review", "Workshop"])
    for name in folders:
        folder = _child(root, name)
        if folder.exists():
            pending = [folder]
            while pending:
                for path in pending.pop().iterdir():
                    _ordinary_chain(path.absolute())
                    if path.is_dir():
                        pending.append(path)
                    elif path.is_file():
                        files.append(path)
    files.extend(root.glob("*.md"))
    return sorted(files)


def _evidence(obj: object) -> dict[str, list[int]]:
    found = {}
    if isinstance(obj, dict):
        if {"path", "size", "mtime_ns"} <= obj.keys():
            found[obj["path"]] = [obj["size"], obj["mtime_ns"]]
        for value in obj.values():
            found.update(_evidence(value))
    if isinstance(obj, list):
        for value in obj:
            found.update(_evidence(value))
    return found


def _scan_scope(root: Path, folders: list[str]) -> dict[str, list[int]]:
    current = {}
    for name in folders:
        folder = _child(root, name)
        files, errors = _scan(root, folder, "monitor")
        if errors:
            raise ValueError(f"Incomplete scan of {name}: {errors[0]['reason']}")
        current.update(_evidence(files))
    return current


_FULL = "Records/Full store/"


def _inventory(text: str) -> dict[str, list[int]]:
    result = {}
    for line in text.splitlines():
        row = json.loads(line)
        key = row["path"]
        _check_relative_path(key)
        if (
            key in result
            or type(row["size"]) is not int
            or type(row["mtime_ns"]) is not int
            or row["size"] < 0
        ):
            raise ValueError(f"Invalid inventory evidence for {key}")
        result[key] = [row["size"], row["mtime_ns"]]
    if not result:
        raise ValueError("Empty full inventory")
    return result


def _unique(pairs: list[tuple[str, str]]) -> dict[str, str]:
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"Duplicate file assignment {k}")
        result[k] = v
    return result


def _full_members(data: dict) -> dict:
    notes = data["notes"]
    owners = json.loads(notes[_FULL + "file-notes.json"]["text"], object_pairs_hook=_unique)
    exceptions = json.loads(notes[_FULL + "exceptions.json"]["text"])
    if not isinstance(owners, dict) or not isinstance(exceptions, list):
        raise TypeError("Expected file assignments and an exception list")
    by_note: dict[str, list[str]] = {}
    for path, note in owners.items():
        if not isinstance(note, str) or not note.startswith(
            ("Models/", "MMF/", "Review/", "Workshop/", "Browse/")
        ):
            raise ValueError(f"Invalid note assignment for {path}")
        by_note.setdefault(note + ".md", []).append(path)
    return {
        "items": [{"note": n, "set": "", "files": paths} for n, paths in by_note.items()],
        "unassigned": exceptions,
    }


def _compare(root: Path, data: dict) -> dict[str, list[str]]:
    old = data["evidence"]
    if data["schema_version"] == 2:
        new = {}
        for key, path in _walk(root):
            st = path.stat()
            new[key] = [st.st_size, st.st_mtime_ns]
    else:
        new = _scan_scope(root, data["folders"])
    # Only directly claimed set images may extend the scan beyond its folders.
    machine = json.loads(data["notes"][_MACHINE]["text"])
    for group in machine.get("sets", []) if data["schema_version"] == 1 else []:
        for asset in group.get("sidecars", []):
            if asset.get("preview_role") == "set" and (image := root_image(root, asset["path"])):
                new.update(_evidence(image))
    return {
        "added": sorted(new.keys() - old.keys()),
        "missing": sorted(old.keys() - new.keys()),
        "changed": sorted(k for k in old.keys() & new.keys() if old[k] != new[k]),
    }


def _validate(data: dict) -> None:
    full = data.get("schema_version") == 2
    if data.get("schema_version") not in (1, 2) or not data.get("store_id"):
        raise ValueError("Expected a version 1 or 2 curation bundle with a store ID.")
    records = data["notes"]
    members = json.loads(records[_MEMBERS]["text"])
    machine = json.loads(records[_MACHINE]["text"])
    if (
        members["version"] != 2
        or machine["schema_version"] != 2
        or members["store_id"] != machine["store_id"]
        or members["store_id"] != data["store_id"]
    ):
        raise ValueError("Expected matching version 2 membership and inventory for this store.")
    if full:
        if (
            data["folders"]
            or _inventory(records[_FULL + "inventory.jsonl"]["text"]) != data["evidence"]
        ):
            raise ValueError("Full inventory differs from recorded evidence")
        members = _full_members(data)
    elif (
        _evidence(machine) != data["evidence"]
        or sorted({f for row in machine["sources"] for f in row["scan_folders"]}) != data["folders"]
    ):
        raise ValueError("Evidence or scope differs from the recorded scan.")
    for name, note in records.items():
        if not name.endswith(".md"):
            continue
        images = re.findall(r"!\[\[([^\]|]+)", note["text"])
        images.extend(re.findall(r"!\[[^\]]*\]\(<?\.\./Images/([^>)]+)", note["text"]))
        for image in images:
            target = unquote(image.rstrip("\\")).partition("#")[0]
            if PurePosixPath(target).suffix.lower() not in _MEDIA:
                continue
            if "/" in target:
                found = target in data["assets"] or "Images/" + target in data["assets"]
            else:
                found = sum(PurePosixPath(p).name == target for p in data["assets"]) == 1
            if not found:
                raise ValueError(f"Missing image or ambiguous reference {image} in {name}")
    claimed = set()
    seen = set()
    for item in members["items"]:
        name = ("" if full else "Models/") + item["note"]
        if name not in records or name.casefold() in seen or not item["files"]:
            raise ValueError(f"Missing or duplicate reviewed model assignment {name}")
        seen.add(name.casefold())
        note = records[name]
        group = item["set"]
        if group and f"Sets/{group}.md" not in records:
            raise ValueError(f"Missing reviewed set {group}")
        if not full and frontmatter.loads(note["text"]).get("set", "") != (
            f"[[{group}]]" if group else ""
        ):
            raise ValueError(f"Review set membership for {name}")
        links = {
            unquote(link)
            for link in re.findall(r"<" + re.escape(_MARKER) + r"([^>]+)>", note["text"])
        }
        for file in item["files"]:
            if file.casefold() in claimed or file not in data["evidence"] or file not in links:
                raise ValueError(f"Conflicting or unverified assignment {file} in {name}")
            claimed.add(file.casefold())
    if not full and seen != {n.casefold() for n in records if n.startswith("Models/")}:
        raise ValueError("Review model notes not included in membership.")
    for file in members["unassigned"]:
        if file.casefold() in claimed or file not in data["evidence"]:
            raise ValueError(f"Invalid exception {file}")
        claimed.add(file.casefold())
    for file in data["evidence"]:
        if (
            full or PurePosixPath(file).suffix.lower() in MODEL_SUFFIXES
        ) and file.casefold() not in claimed:
            raise ValueError(f"Review unclaimed file {file} for assignment")


def _load(bundle: Path) -> dict:
    data = json.loads(_child(bundle, "decisions.json").read_bytes())
    _validate(data)
    return data


def changes(root: Path, bundle: Path) -> dict[str, list[str]]:
    """Report source differences within the recorded scan boundaries."""
    _separate(root, bundle)
    return _compare(root.resolve(), _load(bundle))


def reconcile(bundle: Path, inventory: dict) -> dict:
    """Project reviewed owners onto a fresh inventory without trusting newly inferred groups."""
    data = _load(bundle)
    if inventory["schema_version"] != 2 or inventory["store_id"] != data["store_id"]:
        raise ValueError("Expected a matching logical store and version 2 scan.")
    scopes = [PurePosixPath(p) for row in inventory["sources"] for p in row["scan_folders"]]
    now = _evidence(inventory)
    prior = data["evidence"]
    records = data["notes"]
    members = json.loads(records[_MEMBERS]["text"])
    full = data["schema_version"] == 2
    if full:
        members = _full_members(data)
    sets = {
        n.removeprefix("Sets/").removesuffix(".md"): {"id": row["id"], "note": n, "members": []}
        for n, row in records.items()
        if n.startswith("Sets/") and n.endswith(".md")
    }
    items = []
    for member in members["items"]:
        path = ("" if full else "Models/") + member["note"]
        note = records[path]
        if full:
            ref = frontmatter.loads(note["text"]).get("set")
            if isinstance(ref, str) and ref.startswith("[[") and ref.endswith("]]"):
                member["set"] = ref[2:-2].split("|")[0].removeprefix("Sets/")
            group = sets.get(member["set"])
        else:
            group = sets[member["set"]] if member["set"] else None
        if group:
            group["members"].append(note["id"])
        outside = []
        conflicts = []
        for file in member["files"]:
            if not any(PurePosixPath(file).is_relative_to(p) for p in scopes):
                outside.append(file)
            elif now.get(file) != prior[file]:
                conflicts.append(file)
        items.append(
            {
                "id": note["id"],
                "note": path,
                "files": member["files"],
                "sections": note["sections"],
                "set_id": group["id"] if group else None,
                "conflicts": conflicts,
                "omitted": outside,
                "state": "review" if conflicts else "out_of_scope" if outside else "confirmed",
            }
        )
    return {
        "schema_version": 1,
        "store_id": data["store_id"],
        "items": items,
        "sets": list(sets.values()),
        "new": sorted(now.keys() - prior.keys()),
        "unassigned": members["unassigned"],
    }


def record(root: Path, vault: Path, bundle: Path, *, full: bool = False) -> dict:
    """Capture reviewed membership, sections, media and annotations into a new private bundle."""
    _separate(root, vault, bundle)
    if bundle.exists():
        raise ValueError("Record each revision into a new bundle directory.")
    root = root.resolve()
    machine = json.loads(_child(vault, _MACHINE).read_bytes())
    store = machine["store_id"]
    folders = sorted({f for row in machine["sources"] for f in row["scan_folders"]})
    evidence = _evidence(machine)
    notes: dict[str, dict] = {}
    assets = {}
    prefix = root.as_uri().rstrip("/") + "/"
    for path in _files(vault, full):
        name = path.relative_to(vault).as_posix()
        _child(vault, name)
        if name == _RECEIPT:
            continue
        if name.startswith("Images/"):
            if path.suffix.lower() not in _MEDIA:
                raise ValueError(f"Unsupported media {name}")
            assets[name] = _digest(path.read_bytes())
            continue
        if path.suffix not in {".md", ".json"} and not (full and path.suffix == ".jsonl"):
            raise ValueError(f"Unsupported record {name}")
        text = path.read_bytes().decode("utf-8")
        if _MARKER in text:
            raise ValueError("Reserved store marker in note.")
        if name.startswith("Records/manifests/"):

            def local_image(match: re.Match) -> str:
                file = "Images/" + unquote(match[1].split("/")[-1])
                if file not in assets:
                    raise ValueError(f"Missing legacy preview {file}")
                return '"' + file + '"'

            text = re.sub(r'"(file:///[^"]+)"', local_image, text)
        if full:
            text = text.replace("<" + prefix.rstrip("/") + ">", "<" + _MARKER + ">")
        text = text.replace("<" + prefix, "<" + _MARKER)
        if "file:///" in text:
            raise ValueError(f"Review unrecognized absolute file links in {name}")
        sections = []
        for section in re.split(r"(?m)(?=^#{1,6} )", text):
            files = [
                unquote(link)
                for link in re.findall(r"<" + re.escape(_MARKER) + r"([^>]+)>", section)
            ]
            if files:
                sections.append({"heading": section.splitlines()[0].strip("# "), "links": files})
        notes[name] = {"id": _id("curated", store, name), "text": text, "sections": sections}
    data: dict = {
        "schema_version": 1,
        "store_id": store,
        "folders": folders,
        "evidence": evidence,
        "notes": notes,
        "assets": assets,
    }
    if full:
        data.update(
            schema_version=2,
            folders=[],
            evidence=_inventory(notes[_FULL + "inventory.jsonl"]["text"]),
        )
    _validate(data)
    diff = _compare(root, data)
    if diff["missing"] or diff["changed"] or (full and diff["added"]):
        raise ValueError(f"Stale evidence: {diff}")
    bundle.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=bundle.parent) as temp:
        stage = Path(temp) / "bundle"
        (stage / "assets").mkdir(parents=True)
        for name, digest in assets.items():
            raw = _child(vault, name).read_bytes()
            if _digest(raw) != digest:
                raise ValueError(f"Artwork changed during capture: {name}")
            (stage / "assets" / digest).write_bytes(raw)
        (stage / "decisions.json").write_text(
            json.dumps(data, indent=2, ensure_ascii=False), encoding="utf8"
        )
        stage.rename(bundle)
    return {
        "notes": len(notes),
        "assets": len(assets),
        "folders": len({PurePosixPath(k).parent for k in data["evidence"]})
        if full
        else len(folders),
        "added": len(diff["added"]),
    }


def replay(root: Path, bundle: Path, vault: Path) -> dict:
    """Publish into a fresh vault or audit a prior replay without overwriting edits."""
    _separate(root, bundle, vault)
    data = _load(bundle)
    root = root.resolve()
    diff = _compare(root, data)
    if diff["missing"] or diff["changed"]:
        raise ValueError(f"Source evidence missing or changed: {diff}")
    prefix = root.as_uri().rstrip("/") + "/"
    token = _digest(json.dumps(data, sort_keys=True).encode())
    existing = vault.exists()
    if existing:
        receipt = _child(vault, _RECEIPT)
        if not receipt.is_file() or json.loads(receipt.read_bytes()).get("revision") != token:
            raise ValueError("Use a fresh destination for a different revision or unmanaged vault.")
    preserved = 0
    paths = set()

    def emit(base: Path, name: str, content: bytes) -> None:
        nonlocal preserved
        if name.casefold() in paths or name.casefold() == _RECEIPT.casefold():
            raise ValueError(f"Conflicting output {name}")
        paths.add(name.casefold())
        path = _child(base, name)
        if existing:
            if not path.is_file() or path.read_bytes() != content:
                preserved += 1
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(content)

    vault.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=vault.parent) as temp:
        base = vault if existing else Path(temp) / "vault"
        for name, digest in data["assets"].items():
            if (
                not name.startswith("Images/")
                or Path(name).suffix.lower() not in _MEDIA
                or not re.fullmatch("[0-9a-f]{64}", digest)
            ):
                raise ValueError("Invalid asset entry.")
            raw = _child(bundle, "assets/" + digest).read_bytes()
            if _digest(raw) != digest:
                raise ValueError(f"Corrupt image {name}")
            emit(base, name, raw)
        for name, note in data["notes"].items():
            if Path(name).suffix not in {".md", ".json"} and not (
                data["schema_version"] == 2 and Path(name).suffix == ".jsonl"
            ):
                raise ValueError("Invalid note entry.")
            emit(base, name, note["text"].replace(_MARKER, prefix).encode())
        if not existing:
            (base / _RECEIPT).write_text(
                json.dumps({"revision": token, "store_id": data["store_id"]}), encoding="utf8"
            )
            base.rename(vault)
    return {"files": len(paths), "preserved": preserved, "added": len(diff["added"])}


def register(app: typer.Typer) -> None:
    """Register the private curation workflow."""

    @app.command("curation")
    def run(
        action: str,
        bundle: Annotated[Path, typer.Option()],
        store_root: Annotated[Path | None, typer.Option()] = None,
        vault: Annotated[Path | None, typer.Option()] = None,
        inventory: Annotated[Path | None, typer.Option()] = None,
    ) -> None:
        """Record, replay, check for changes or reconcile against a new inventory."""
        try:
            if action == "reconcile" and inventory:
                result = reconcile(bundle, json.loads(inventory.read_bytes()))
            elif not store_root:
                raise ValueError("Provide --store-root or use reconcile with --inventory.")
            elif action == "check":
                result = changes(store_root, bundle)
            elif action in ("record", "record-full", "replay") and vault:
                result = (
                    record(store_root, vault, bundle, full=action == "record-full")
                    if action != "replay"
                    else replay(store_root, bundle, vault)
                )
            else:
                raise ValueError("Use record, record-full or replay with --vault, or check.")
        except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
            raise typer.BadParameter(str(exc)) from exc
        typer.echo(json.dumps(result, indent=2))
