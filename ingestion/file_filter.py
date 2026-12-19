"""Step 1: decide which files may enter the pipeline, before any of them is opened."""
from fnmatch import fnmatchcase
from pathlib import Path

import yaml

DEFAULTS = {"decision": "ingest", "status": "in_force", "access": "all", "region": "all", "parser": "text"}


def load_manifest(path) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["documents"]


def select_files(docs_dir, manifest_path, strict=True) -> dict[str, list]:
    """Sort every file into ingest, stub, exclude or unknown. With strict, an unknown file stops the build."""
    docs_dir = Path(docs_dir)
    entries = load_manifest(manifest_path)
    selected = {"ingest": [], "stub": [], "exclude": [], "unknown": []}

    for path in sorted(docs_dir.rglob("*")):
        if not path.is_file() or path.name == ".DS_Store":
            continue
        name = path.relative_to(docs_dir).as_posix()
        matches = [entry for entry in entries if fnmatchcase(name, entry["path"])]
        if len(matches) > 1:
            raise ValueError(f"{name} matches {len(matches)} manifest entries; it must match one")
        if not matches:
            if strict:
                raise ValueError(f"{name} is not in {Path(manifest_path).name}. Classify it there first.")
            selected["unknown"].append((path, {}))
            continue
        meta = {**DEFAULTS, **matches[0], "source_path": name, "source_file": path.name}
        selected[meta["decision"]].append((path, meta))
    return selected
