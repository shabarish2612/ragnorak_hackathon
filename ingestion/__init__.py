"""LaneSure document ingestion. See ingestion/README.md.

    from ingestion import search
    search("How soon must a claim be reported?", role="customer", policy_start=date(2026, 8, 10))
"""
from .store import cite, garage_status, get_chunks, search


def build(strict=True, log=print):
    """Read every approved document and replace the vector store. Returns the number of chunks in each collection."""
    from .pipeline import read_documents
    from .store import save

    return save(read_documents(strict, log))


__all__ = ["build", "search", "get_chunks", "cite", "garage_status"]
