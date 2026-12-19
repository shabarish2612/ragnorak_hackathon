"""Follow the rules from what was found to what is in force: amendments, definitions, circular chains and dates."""
import re
from datetime import date

from ingestion import garage_status, get_chunks

from . import keyword

MANUAL = "16_Motor_Claims_Manual_2026.pdf"
# Documents that other passages send the reader to by name, with no clause number to follow.
NAMED = {
    r"grievance (?:redressal )?policy": "14_Grievance_Redressal_Policy.pdf",
    r"labour rate card": "26_Labour_Rate_Card_2026.xlsx",
}
TABLE_BELOW = re.compile(r"\btable below\b|\bthe table is reproduced\b", re.IGNORECASE)


def pointed(text: str, hits: list[dict], allowed: list[dict], limit: int = 2) -> list[dict]:
    """Chunks that the hits point to in words: "the table below", or another document by its name.

    A named document can be long, so only its clauses closest to the question are added.
    """
    found, seen = [], {hit["id"] for hit in hits}

    def add(chunks, reason):
        for chunk in chunks:
            if chunk["id"] not in seen:
                seen.add(chunk["id"])
                found.append({**chunk, "why": reason})

    for hit in hits:
        source = hit["metadata"]["source_file"]
        if TABLE_BELOW.search(hit["text"]):
            add([c for c in allowed if c["metadata"]["source_file"] == source and c["metadata"]["clause"].startswith("Schedule")
                 and not hit["metadata"]["clause"].startswith("Schedule")], f"the table that {hit['citation']} refers to")
        for name, file in NAMED.items():
            if file != source and re.search(name, hit["text"], re.IGNORECASE):
                chunks = [c for c in allowed if c["metadata"]["source_file"] == file]
                add(keyword.search(text, chunks, limit), f"named by {hit['citation']}")
    return found


def linked(hits: list[dict], allowed: list[dict], limit: int = 6) -> list[dict]:
    """Chunks that the hits point to: the sections they cite, circulars on the same topic, and every amendment.

    The limit covers citations and topics. Amendments are always added, because without them a rule can be wrong.
    """
    by_place = {}
    for chunk in allowed:
        by_place.setdefault((chunk["metadata"]["source_file"], chunk["metadata"]["clause"].lower()), chunk)
    found, seen = [], {hit["id"] for hit in hits}

    def add(chunk, reason, most=limit):
        if chunk and chunk["id"] not in seen and len(found) < most:
            seen.add(chunk["id"])
            found.append({**chunk, "why": reason})

    for hit in hits:
        for reference in filter(None, hit["metadata"]["references"].split(", ")):
            for place in _places(reference, hit["metadata"]["source_file"], allowed):
                add(by_place.get(place), f"cited by {hit['citation']}")
    for hit in hits:
        if hit["metadata"]["type"] == "circular" and hit["metadata"].get("topic"):
            for chunk in allowed:
                if chunk["metadata"].get("topic") == hit["metadata"]["topic"] and chunk["metadata"]["type"] == "circular":
                    add(chunk, f"same topic as {hit['citation']}")
    for hit in hits + found:
        source = hit["metadata"]["source_file"]
        for number in filter(None, hit["metadata"].get("amended_by", "").split(", ")):
            add(by_place.get((source, f"annexure c, {number.lower()}")), f"amends {hit['citation']}", most=100)
        if hit["metadata"].get("amends"):
            add(by_place.get((source, f"section {hit['metadata']['amends']}")), f"amended by {hit['citation']}", most=100)
    return found


def _places(reference, source, allowed):
    """Where a reference such as "clause C4A", "SOP section 5" or "see 1.14" can point."""
    number = reference.split()[-1]
    if reference.startswith("LS/CL/"):
        name = reference.replace("/", "-")
        return [(c["metadata"]["source_file"], c["metadata"]["clause"].lower()) for c in allowed if name in c["metadata"]["source_file"]]
    if reference.startswith("SOP"):
        return [("04_Claims_Desk_SOP.docx", f"section {number}")]
    if re.match(r"\d+\.\d+$", number):
        return [(MANUAL, f"section {number}")]
    wordings = {c["metadata"]["source_file"] for c in allowed if c["metadata"]["type"] == "wording"}
    if reference.startswith("Schedule"):
        return [(name, reference.lower()) for name in sorted(wordings)]
    if re.match(r"[A-Z]\d+[A-Z]?$", number):
        return [(source, f"clause {number.lower()}")] + [(name, f"clause {number.lower()}") for name in sorted(wordings)]
    return [(source, reference.lower())]


def pinned(question) -> list[dict]:
    """Chunks that apply because of facts, not wording: the claim's own files, its relief circulars, and garage notices."""
    found = []
    for claim in question.claims:
        files = get_chunks("claims_executive", claim_nos=[claim["claim_no"]], where={"access": "claim_scoped"})
        if claim["claim_no"] in question.authorised_claims:  # manual 9.5: the status and the amount, and nothing else
            files = [hit for hit in files if "I authorise" in hit["text"]]
        found += [{**hit, "why": f"on the file of {claim['claim_no']}"} for hit in files if hit["metadata"].get("claim_no") == claim["claim_no"]]
        if question.role == "claims_manager":
            siu = get_chunks("claims_manager", where={"type": "siu"})
            found += [{**hit, "why": f"SIU summary of {claim['claim_no']}"} for hit in siu if hit["metadata"].get("claim_no") == claim["claim_no"]]
        found += _circulars_for(claim, question)
    for garage in question.garages:
        source = garage_status(garage, question.on_date)["source"]
        if source:
            hit = get_chunks("claims_executive", where={"citation": source})[0]
            found.append({**hit, "why": f"decides whether {garage} is cashless on {question.on_date}"})
    return found


def _circulars_for(claim, question):
    """Flood claims: every relief or approval circular whose cities and dates cover this claim."""
    if not claim["cause"].startswith("flood"):
        return []
    hits = []
    for hit in get_chunks(question.role, where={"topic": {"$in": ["flood_relief", "approval_limit"]}}):
        meta = hit["metadata"]
        if (claim["loss_city"] in meta["cities"].split(", ") and _inside(claim["loss_date"], meta, "loss")
                and _inside(claim["intimation_date"], meta, "intimated")):
            hits.append({**hit, "why": f"covers the place and dates of {claim['claim_no']}"})
    return hits


def _inside(day: date, meta, name):
    number = int(f"{day:%Y%m%d}")
    return meta[f"{name}_from"] <= number <= meta[f"{name}_to"]
