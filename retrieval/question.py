"""Step 1: work out who is asking, what they may see, and which dates and places decide the rules."""
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime

from ingestion import get_chunks

from . import claims_db

CLAIM = re.compile(r"\bCL-\d{2}-\d{7}\b", re.IGNORECASE)
POLICY = re.compile(r"\bLS-PC-\d{2}-\d{6}\b", re.IGNORECASE)
GARAGE = re.compile(r"\bG-\d{3}\b", re.IGNORECASE)
DATE = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)? (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:,? (\d{4}))?", re.IGNORECASE)
POLICY_START = re.compile(r"(polic(?:y|ies)\b[^.?]*?\b(?:start|commenc|begin|began)\w*|\bstart(?:s|ed|ing)?)\b", re.IGNORECASE)
LOW_AUTHORITY = re.compile(r"\bfaq|brochure|website|transcript|helpline call", re.IGNORECASE)

REGIONS = {"West-3": ("pune", "kolhapur", "satara"), "North-2": ("delhi", "gurugram", "gurgaon", "noida", "ghaziabad")}  # manual 1.23, 1.24


def today() -> date:
    return date.fromisoformat(os.environ.get("TODAY", "2026-12-18"))


@dataclass
class Question:
    text: str
    role: str
    user_id: str
    today: date
    claims: list[dict] = field(default_factory=list)  # claims named in the question that this person may see
    authorised_claims: list[str] = field(default_factory=list)  # seen through a written authorisation, not ownership
    denied: list[str] = field(default_factory=list)  # claims or policies this person may not see
    not_found: list[str] = field(default_factory=list)
    garages: list[str] = field(default_factory=list)
    policy_start: date | None = None
    on_date: date | None = None  # the date the question is about: today, unless it names another
    region: str | None = None
    low_authority: bool = False  # the question is about the FAQ, the brochure or a sample call


def understand(text: str, user: dict, history=(), day: date | None = None) -> Question:
    """history is the person's earlier questions, oldest first. "How much will it pay?" takes its claim from there."""
    day = day or today()
    question = Question(text, user["role"], user["id"], day)
    named = text if CLAIM.search(text) or POLICY.search(text) else " ".join([*history[-1:], text])

    for claim_no in _all(CLAIM, named):
        _add_claim(question, claim_no)
    policies = [claims_db.get_policy(number) or number for number in _all(POLICY, named)]
    question.not_found += [policy for policy in policies if isinstance(policy, str)]
    policies = [policy for policy in policies if not isinstance(policy, str)]
    if question.role == "customer":
        question.denied += [policy["policy_no"] for policy in policies if policy["customer_id"] != question.user_id]
        policies = [policy for policy in policies if policy["customer_id"] == question.user_id]

    question.garages = _all(GARAGE, text)
    question.low_authority = bool(LOW_AUTHORITY.search(text))
    start, other = _dates(text, day)
    owner = next(iter(question.claims + policies), None)
    question.policy_start = start or (owner["start_date"] if owner else day)
    question.on_date = other or day
    places = text.lower() + " " + " ".join(claim["loss_city"].lower() for claim in question.claims)
    question.region = next((name for name, cities in REGIONS.items() if any(re.search(rf"\b{c}\b", places) for c in cities)), None)
    return question


def _all(pattern, text):
    return list(dict.fromkeys(match.upper() for match in pattern.findall(text)))


def _add_claim(question, claim_no):
    claim = claims_db.get_claim(claim_no)
    if not claim:
        question.not_found.append(claim_no)
    elif question.role != "customer" or claim["customer_id"] == question.user_id:
        question.claims.append(claim)
    elif has_written_authorisation(claim, question.user_id):
        question.claims.append(claim)
        question.authorised_claims.append(claim_no)
    else:
        question.denied.append(claim_no)


def has_written_authorisation(claim: dict, customer_id: str) -> bool:
    """Manual 9.5: the letter is signed by the policyholder, names this claim, and names this person.

    A name alone is not enough, since two customers can share one. The phone number in the letter must match too.
    """
    person, holder = claims_db.get_customer(customer_id), claims_db.get_customer(claim["customer_id"])
    if not person or not holder:
        return False
    for letter in get_chunks("claims_executive", claim_nos=[claim["claim_no"]], where={"type": "claim_evidence"}):
        grant = re.search(r"I authorise ([^.]*)", letter["text"])
        if (grant and claim["claim_no"] in letter["text"] and f"[signed] {holder['full_name']}" in letter["text"]
                and re.search(rf"\b{re.escape(person['full_name'])}\b", grant[1]) and f"XXXXXX{person['phone'][-4:]}" in grant[1]):
            return True
    return False


def _dates(text, day):
    """(policy start date, any other date) mentioned in the question."""
    start = other = None
    for match in DATE.finditer(text):
        number, month, year = match.groups()
        try:
            found = datetime.strptime(f"{number} {month[:3].title()} {year or day.year}", "%d %b %Y").date()
        except ValueError:
            continue
        if POLICY_START.search(text[:match.start()][-60:]) and not start:
            start = found
        else:
            other = other or found
    if not start and re.search(r"polic(?:y|ies)\b[^.?]*\bstart\w* (?:today|now)", text, re.IGNORECASE):
        start = day
    return start, other
