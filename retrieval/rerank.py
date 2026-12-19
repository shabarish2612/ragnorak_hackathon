"""Reranking: a small cross-encoder reads the question and each candidate together. Local, free, about 80 MB."""
import os
import warnings
from functools import lru_cache
from pathlib import Path

MODEL = os.environ.get("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")


@lru_cache(maxsize=1)
def _model():
    try:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        return TextCrossEncoder(MODEL, cache_dir=os.environ.get("RERANK_CACHE", str(Path.home() / ".cache" / "fastembed")))
    except Exception as error:  # no network or no package: answer with the fused order rather than fail
        warnings.warn(f"The reranker is off ({type(error).__name__}: {error})")
        return None


def scores(question: str, hits: list[dict]) -> list[float] | None:
    model = _model()
    if model is None or not hits:
        return None
    texts = [f"{hit['metadata']['title']}. {hit['metadata'].get('heading', '')}. {hit['text']}" for hit in hits]
    return [float(score) for score in model.rerank(question, texts)]
