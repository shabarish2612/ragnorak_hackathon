"""The retrieval pipeline: understand -> filter -> vectors + keywords -> fuse -> rerank -> follow the rules."""
from dataclasses import dataclass, field

from ingestion import get_chunks
from ingestion import search as vector_search

from . import follow, keyword, rerank
from .question import Question, understand

CANDIDATES = 30  # how many chunks each search returns, and how many the reranker reads
STAGES = ("vector", "keyword", "hybrid", "rerank", "full")


@dataclass
class Retrieved:
    question: Question
    pinned: list[dict] = field(default_factory=list)  # apply because of facts: the claim's files, its circulars, garage notices
    hits: list[dict] = field(default_factory=list)  # the k best search results, best first
    linked: list[dict] = field(default_factory=list)  # amendments, definitions and circulars the hits point to

    @property
    def evidence(self) -> list[dict]:
        """Everything to give the answer writer."""
        return self.pinned + self.hits + self.linked


def retrieve(text: str, user: dict, k: int = 5, history=(), day=None, stage: str = "full") -> Retrieved:
    """user is {"id": ..., "role": ...}, as in POST /ask. stage switches later steps off, to measure what each adds."""
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage!r}; expected one of {STAGES}")
    question = understand(text, user, history, day)
    filters = _filters(question)
    ranked = []
    if stage != "keyword":
        ranked.append(vector_search(keyword.expand(text) if stage != "vector" else text, question.role, CANDIDATES, **filters))
    allowed = get_chunks(question.role, **filters)
    if stage != "vector":
        ranked.append(keyword.search(text, allowed, CANDIDATES))
    hits = fuse(ranked)

    if stage in ("rerank", "full"):
        hits = _rerank(text, hits[:CANDIDATES])
    if stage != "full":
        return Retrieved(question, hits=hits[:k])

    pinned = follow.pinned(question)
    hits = _without(hits, pinned)[:k]
    pointed = follow.pointed(text, pinned + hits, allowed)
    from_file = _rules_for_the_file(text, pinned, _without(allowed, pinned + hits + pointed))
    linked = follow.linked(pointed + from_file + pinned + hits, allowed)
    return Retrieved(question, pinned, hits, pointed + from_file + linked)


def _rules_for_the_file(text, pinned, allowed, limit=2):
    """Search again with what the claim's own papers say. A chat's "11:40 pm" leads to the rule on night-time losses."""
    papers = [hit for hit in pinned if hit["metadata"]["type"] == "claim_evidence" and hit["metadata"]["status"] != "unreadable"]
    if not papers:
        return []
    query = f"{text} " + " ".join(hit["text"] for hit in papers)
    rules = [hit for hit in allowed if hit["metadata"]["type"] != "claim_evidence"]
    hits = _rerank(query, keyword.search(query, rules, 10))
    return [{**hit, "why": "matches what the claim's file says"} for hit in hits[:limit]]


def _filters(question) -> dict:
    claim_nos = [claim["claim_no"] for claim in question.claims if claim["claim_no"] not in question.authorised_claims]
    where = None if question.low_authority else {"authority": {"$ne": 5}}
    return {"claim_nos": claim_nos, "policy_start": question.policy_start, "on_date": max(question.on_date, question.today),
            "since": min(question.on_date, question.today), "region": question.region, "where": where}


def fuse(rankings: list[list[dict]], constant: int = 60) -> list[dict]:
    """Reciprocal rank fusion: a chunk that ranks well in either search rises, whatever its raw score."""
    points, hits = {}, {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, 1):
            points[hit["id"]] = points.get(hit["id"], 0) + 1 / (constant + rank)
            hits.setdefault(hit["id"], hit)
    return [{**hits[name], "score": points[name]} for name in sorted(points, key=points.get, reverse=True)]


def _rerank(text, hits):
    scores = rerank.scores(keyword.expand(text), hits)
    if scores is None:
        return hits
    return [{**hit, "score": score} for score, hit in sorted(zip(scores, hits), key=lambda pair: -pair[0])]


def _without(hits, others):
    names = {hit["id"] for hit in others}
    return [hit for hit in hits if hit["id"] not in names]
