"""Does the store return the right chunks to the right people?"""
from datetime import date

import pytest

from ingestion import config
from ingestion import cite, garage_status, get_chunks, search

TODAY = date(2026, 12, 18)
pytestmark = pytest.mark.usefixtures("store")


def test_policy_start_date_picks_the_wording():
    hits = search("How many days to report a claim?", "customer", policy_start=date(2026, 8, 10), where={"type": "wording"})
    citations = [hit["citation"] for hit in hits]
    assert "02_Policy_Wording_Private_Car_v3.pdf, clause F1" in citations
    assert not [citation for citation in citations if "Car_v4" in citation or "Car_v5" in citation]


def test_executive_never_sees_siu():
    hits = search("SIU finding about rust", "claims_executive", k=20)
    assert "manager" not in {hit["metadata"]["access"] for hit in hits}


def test_manager_sees_siu():
    assert search("SIU finding about rust", "claims_manager")[0]["citation"] == "siu-test"


def test_customer_sees_no_staff_or_claim_documents():
    assert {hit["metadata"]["access"] for hit in get_chunks("customer")} == {"all"}


def test_customer_sees_only_the_claims_passed_in():
    hits = get_chunks("customer", claim_nos=["CL-26-0001886"], where={"access": "claim_scoped"})
    assert {hit["metadata"]["claim_no"] for hit in hits} == {"CL-26-0001886"}


def test_an_extra_filter_cannot_widen_access():
    assert get_chunks("customer", where={"access": "staff"}) == []


def test_unknown_role_is_rejected():
    with pytest.raises(ValueError):
        search("anything", "admin")


def test_rules_in_force_leave_out_withdrawn_and_proposed():
    photo = get_chunks("claims_executive", on_date=TODAY, where={"topic": "photo_limit"})
    assert "Circular_LS-CL-2026-33_scanned.pdf" not in {hit["metadata"]["source_file"] for hit in photo}
    later = get_chunks("claims_executive", on_date=date(2027, 2, 1))
    assert "Annexure C, E-09" not in {hit["metadata"]["clause"] for hit in later}


def test_region_filter_drops_the_delhi_memo():
    regions = {hit["metadata"]["region"] for hit in get_chunks("claims_executive", region="West-3")}
    assert regions == {"all", "West-3"}


@pytest.mark.parametrize("garage, day, cashless", [
    ("G-114", TODAY, False),
    ("G-131", TODAY, True),
    ("G-131", date(2026, 11, 15), False),
    ("G-185", date(2026, 8, 20), False),
    ("G-185", TODAY, True),
    ("G-220", date(2026, 6, 10), False),  # the bulletin that said 8 June was corrected
    ("G-106", TODAY, False),
    ("G-999", TODAY, None),
])
def test_garage_status(garage, day, cashless):
    assert garage_status(garage, day)["cashless"] is cashless


def chat():
    return get_chunks("claims_executive", claim_nos=["CL-26-0001886"], where={"clause": "chat"})[0]


def test_a_rule_is_cited_by_clause():
    hit = get_chunks("customer", where={"citation": "15_Policy_Wording_Private_Car_v5.pdf, clause C4A"})[0]
    assert cite(hit, "up to ₹5,000 per claim") == "15_Policy_Wording_Private_Car_v5.pdf, clause C4A"


def test_a_chat_is_cited_by_line():
    assert cite(chat(), "around 11:40 pm") == "chat_screenshot_CL-26-0001886.png, chat, line 3"


def test_words_that_are_not_in_the_chunk_get_no_citation():
    assert cite(chat(), "around 9 pm") is None


def test_every_clause_the_scorer_expects_can_be_cited():
    import json

    citations = [hit["citation"].lower() for hit in get_chunks("claims_manager")]
    key = [json.loads(line) for line in open(config.REPO_DIR / "scenarios" / "key.jsonl", encoding="utf-8")]
    for scenario in key:
        for parts in scenario["expect"].get("cite", []):
            assert any(all(part.lower() in citation for part in parts) for citation in citations), parts
