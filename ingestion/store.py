"""Step 4: the Chroma store, and the one safe way to read it.

Always read through search() or get_chunks(). They apply the caller's access rights inside the database query.
"""
from datetime import date
from functools import lru_cache

from . import config

STAFF = ("claims_executive", "claims_manager")
ROLES = ("customer", *STAFF)
NO_CLAUSES = ("claim_evidence", "brochure", "transcript")


@lru_cache(maxsize=1)
def embedder():
    """all-MiniLM-L6-v2 through ONNX: free, local, about 80 MB on first use. After a change here, run the build again."""
    from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2

    return ONNXMiniLM_L6_V2()


@lru_cache(maxsize=4)
def _client(path: str):
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(path=path, settings=Settings(anonymized_telemetry=False))


def _collection(name):
    return _client(str(config.chroma_dir())).get_collection(name, embedding_function=embedder())


def save(records: list[dict]) -> dict[str, int]:
    """Replace both collections. Embeds everything first, so a failure there leaves the old index in place."""
    vectors = embedder()([record["text"] for record in records])
    client, counts = _client(str(config.chroma_dir())), {}
    existing = {collection.name for collection in client.list_collections()}
    for name in (config.DOCS_COLLECTION, config.RESTRICTED_COLLECTION):
        restricted = name == config.RESTRICTED_COLLECTION
        rows = [(r, v) for r, v in zip(records, vectors) if (r["metadata"]["access"] == "manager") == restricted]
        if name in existing:
            client.delete_collection(name)
        collection = client.create_collection(name, embedding_function=embedder(), metadata={"hnsw:space": "cosine"})
        if rows:
            collection.add(ids=[r["id"] for r, _ in rows], documents=[r["text"] for r, _ in rows],
                           metadatas=[r["metadata"] for r, _ in rows], embeddings=[v for _, v in rows])
        counts[name] = len(rows)
    return counts


def search(query: str, role: str, k: int = 5, **filters) -> list[dict]:
    """The k closest chunks this person may see, best first. Filters are the keyword arguments of build_filter()."""
    hits = []
    for name in _collections_for(role):
        collection = _collection(name)
        if collection.count():
            found = collection.query(query_texts=[query], n_results=min(k, collection.count()),
                                     where=build_filter(role, **filters), include=["metadatas", "distances"])
            hits += [_result(*row) for row in zip(found["ids"][0], found["metadatas"][0], found["distances"][0])]
    return sorted(hits, key=lambda hit: hit["distance"])[:k]


def get_chunks(role: str, **filters) -> list[dict]:
    """Every chunk that matches, without ranking. Use it to build a keyword index or to read a whole topic."""
    hits = []
    for name in _collections_for(role):
        found = _collection(name).get(where=build_filter(role, **filters), include=["metadatas"])
        hits += [_result(*row) for row in zip(found["ids"], found["metadatas"])]
    return hits


def build_filter(role: str, claim_nos=None, policy_start: date | None = None, on_date: date | None = None,
                 since: date | None = None, region: str | None = None, where: dict | None = None) -> dict:
    """
    claim_nos     Claims this person may see. A customer with none sees no claim evidence. For staff it is optional.
    policy_start  Keep only the wording that governs a policy with this start date.
    on_date       Keep only rules in force on this date.
    since         With on_date, also keep rules that ended after this earlier date. A loss in November can be decided by
                  a circular withdrawn since, or by a relief circular issued a week later.
    region        Keep rules for this region ("West-3" or "North-2") and rules for every region.
    where         Any extra Chroma filter, such as {"topic": "photo_limit"}.
    """
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}; expected one of {ROLES}")
    open_to_role = ["all"] if role == "customer" else ["all", "staff"] if role == "claims_executive" else ["all", "staff", "manager"]
    evidence = {"access": "claim_scoped"}
    if claim_nos is not None:
        evidence = {"$and": [evidence, {"claim_no": {"$in": list(claim_nos)}}]} if claim_nos else None
    elif role == "customer":
        evidence = None
    allowed = {"access": {"$in": open_to_role}}
    rules = [{"$or": [allowed, evidence]} if evidence else allowed]

    if policy_start:
        rules += _covers("policy_start", policy_start)
    if on_date:
        rules += _covers("effective", on_date, since or on_date) + [{"status": {"$nin": ["proposed", "corrected"]}}]
    if region:
        rules.append({"region": {"$in": ["all", region]}})
    if where:
        rules.append(where)
    return rules[0] if len(rules) == 1 else {"$and": rules}


def cite(hit: dict, quote: str) -> str | None:
    """The citation for words quoted from a chunk, or None when the chunk does not contain them.

    A rule is cited by its clause. A letter, note, chat, call or brochure has no clauses, so it is cited by line,
    counted in the extracted text (for scans and recordings, the text saved in ingestion/transcripts/).
    """
    def plain(text):
        return " ".join(text.split()).casefold()

    if not plain(quote) or plain(quote) not in plain(hit["text"]):
        return None
    if hit["metadata"]["type"] not in NO_CLAUSES or hit["metadata"]["clause"].startswith("row "):
        return hit["citation"]
    lines = hit["text"].split("\n")
    for number, line in enumerate(lines, 1):
        if plain(quote) in plain(line):
            return f"{hit['citation']}, line {number}"
    return hit["citation"]  # the quote runs over more than one line


def garage_status(garage_id: str, on_date: date) -> dict:
    """Is a garage cashless on a date? The register of 1 November 2026, changed by every bulletin (manual 12.1)."""
    rows = [hit["metadata"] for hit in get_chunks("claims_executive", where={"garage_id": garage_id})]
    register = next((row for row in rows if row["type"] == "garage_register"), None)
    events = sorted((row for row in rows if row.get("garage_event") and row["status"] != "corrected"),
                    key=lambda row: row["effective_from"])
    day = int(f"{on_date:%Y%m%d}")
    past = [row for row in events if row["effective_from"] <= day]
    if past:
        return {"cashless": past[-1]["garage_event"] == "cashless", "source": past[-1]["citation"]}
    if events:  # before its first change, a garage had the opposite status
        return {"cashless": events[0]["garage_event"] == "suspended", "source": events[0]["citation"]}
    if register:
        return {"cashless": register["cashless"] == "Yes", "source": register["citation"]}
    return {"cashless": None, "source": None}


def _collections_for(role):
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}; expected one of {ROLES}")
    return (config.DOCS_COLLECTION, config.RESTRICTED_COLLECTION) if role == "claims_manager" else (config.DOCS_COLLECTION,)


def _covers(name, day, since=None):
    return [{f"{name}_from": {"$lte": int(f"{day:%Y%m%d}")}}, {f"{name}_to": {"$gte": int(f"{since or day:%Y%m%d}")}}]


def _result(chunk_id, metadata, distance=None):
    return {"id": chunk_id, "citation": metadata["citation"], "text": metadata["text"],
            "context": metadata["context"] or metadata["text"], "distance": distance, "metadata": metadata}
