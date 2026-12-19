"""Finds the evidence for an answer. See retrieval/README.md.

    from retrieval import retrieve
    found = retrieve("Was claim CL-26-0002255 intimated on time?", {"id": "ST-003", "role": "claims_executive"})
"""
from .pipeline import Retrieved, retrieve

__all__ = ["retrieve", "Retrieved"]
