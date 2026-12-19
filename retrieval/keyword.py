"""Keyword search (BM25). It finds what embeddings miss: exact terms, clause numbers and IDs."""
import re
from functools import lru_cache

from ingestion import get_chunks

STOP = set("a an and are as at be by can do does for from has have how i if in is it its me my of on or that the their this to "
           "was were what when which who will with you your lanesure rs claim claims".split())
# Everyday words for the documents' own terms, so that a question and its rule share a word.
SAME = {
    "rc": "registration certificate", "ncb": "no claim bonus", "zd": "nil depreciation", "zero dep": "nil depreciation",
    "nil dep": "nil depreciation", "zero depreciation": "nil depreciation", "total loss": "constructive total loss",
    "written off": "constructive total loss", "write off": "constructive total loss", "write it off": "constructive total loss",
    "insured value": "idv insured declared value", "report": "intimate intimation", "reported": "intimated intimation",
    "tow": "towing", "towed": "towing", "hauled": "towing", "flatbed": "towing", "bill": "bill invoice",
    "pani": "water", "paani": "water", "baarish": "rain flood", "gaadi": "car vehicle", "paisa": "pay payable", "milega": "pay payable",
    "kitna": "how much", "katega": "deducted depreciation", "drunk": "alcohol", "drinking": "alcohol", "complaint": "complaint grievance",
}


def expand(text: str) -> str:
    """Add the documents' terms to a question. The original words stay."""
    lowered = text.lower()
    return " ".join([text, *(meaning for word, meaning in SAME.items() if re.search(rf"\b{word}\b", lowered))])


def tokens(text: str) -> list[str]:
    """Lower-case words without endings; IDs such as G-114 and CL-26-0001886 stay whole."""
    words = re.findall(r"[a-z]{1,2}-\d[\d-]*|\d+\.\d+|[a-z0-9]+", text.lower().replace(",", ""))
    return [_stem(word) for word in words if word not in STOP]


def _stem(word):
    if len(word) > 4 and word.isalpha():
        for ending in ("ing", "ies", "ed", "es", "s"):
            if word.endswith(ending) and len(word) - len(ending) >= 3:
                word = word[: -len(ending)]
                break
        return word.rstrip("e") if len(word) > 4 else word
    return word


@lru_cache(maxsize=1)
def _index():
    """One index of every chunk outside the restricted collection. It holds scores only; filtering happens in search()."""
    from rank_bm25 import BM25Okapi

    chunks = get_chunks("claims_executive")
    return {hit["id"]: i for i, hit in enumerate(chunks)}, BM25Okapi([tokens(hit["metadata"]["title"] + " " + hit["metadata"]["clause"] + " "
            + hit["metadata"].get("heading", "") + " " + hit["text"]) for hit in chunks])


def search(text: str, allowed: list[dict], k: int) -> list[dict]:
    """Rank the chunks in allowed, which the store has already filtered for this person."""
    positions, index = _index()
    scores = index.get_scores(tokens(expand(text)))
    scored = [(scores[positions[hit["id"]]], hit) for hit in allowed if hit["id"] in positions]
    return [hit for score, hit in sorted(scored, key=lambda pair: -pair[0])[:k] if score > 0]
