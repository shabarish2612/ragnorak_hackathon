"""Paths and settings. Each one can be overridden with an environment variable."""
import os
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = PACKAGE_DIR.parent

MANIFEST_PATH = PACKAGE_DIR / "manifest.yaml"
TRANSCRIPTS_DIR = PACKAGE_DIR / "transcripts"

DOCS_COLLECTION = "lanesure_docs"
RESTRICTED_COLLECTION = "lanesure_restricted"  # SIU files: claims managers only


def docs_dir() -> Path:
    return Path(os.environ.get("DATA_DIR", REPO_DIR / "data")) / "documents"


def chroma_dir() -> Path:
    return Path(os.environ.get("CHROMA_DIR", REPO_DIR / ".chroma"))
