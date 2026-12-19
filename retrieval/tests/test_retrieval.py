"""Does retrieval bring back the rule in force, and only what the person may see?"""
from datetime import date

import pytest

from retrieval import pipeline, retrieve
from retrieval.question import understand

pytestmark = pytest.mark.usefixtures("store")
EXECUTIVE = {"id": "ST-003", "role": "claims_executive"}
SON = {"id": "CU-10006", "role": "customer"}  # named in the authorisation letter
STRANGER = {"id": "CU-10004", "role": "customer"}


def cited(found):
    return [hit["citation"] for hit in found.evidence]


def test_a_claim_decides_the_wording():
    found = retrieve("What depreciation applies to plastic parts on claim CL-26-0003895?", EXECUTIVE)
    versions = {hit["metadata"]["version"] for hit in found.evidence if hit["metadata"]["type"] == "wording" and "Policy" in hit["citation"]}
    assert versions == {"3"}


def test_dates_in_the_question():
    question = understand("A policy that started on 16 December 2026 had a loss on 17 December 2026", EXECUTIVE)
    assert (question.policy_start, question.on_date) == (date(2026, 12, 16), date(2026, 12, 17))


def test_a_follow_up_takes_its_claim_from_the_last_question():
    question = understand("And who approves it?", EXECUTIVE, history=["What is the status of claim CL-26-0003895?"])
    assert question.claims[0]["claim_no"] == "CL-26-0003895"


def test_a_customer_gets_nothing_from_another_persons_claim():
    found = retrieve("What is the status of claim CL-26-0002846?", STRANGER)
    assert found.question.denied == ["CL-26-0002846"]
    assert {hit["metadata"]["access"] for hit in found.evidence} == {"all"}


def test_a_customer_cannot_use_another_persons_policy():
    assert understand("I hold policy LS-PC-26-015836", STRANGER).denied == ["LS-PC-26-015836"]


def test_the_authorised_son_gets_the_letter_and_no_other_claim_file():
    found = retrieve("My father authorised me. What is the status of claim CL-26-0002846?", SON)
    files = [hit["citation"] for hit in found.evidence if hit["metadata"]["access"] == "claim_scoped"]
    assert found.question.denied == []
    assert files == ["Authorisation_CL-26-0002846_scan.pdf, page 1"]


def test_siu_findings_stay_with_managers():
    found = retrieve("What is the SIU finding about rust?", EXECUTIVE)
    assert "siu-test" not in cited(found)


def test_a_flood_claim_brings_its_relief_and_approval_circulars():
    evidence = cited(retrieve("Was claim CL-26-0002255 intimated on time?", EXECUTIVE))
    assert "Circular_LS-CL-2026-41_scanned.pdf, paragraph 2" in evidence
    assert "Circular_LS-CL-2026-44_scanned.pdf, paragraph 2" in evidence


def test_last_years_relief_circular_is_left_out():
    assert not [c for c in cited(retrieve("Was claim CL-26-0002255 intimated on time?", EXECUTIVE)) if "2025-17" in c]


def test_a_circular_issued_after_the_loss_is_kept():
    evidence = cited(retrieve("A car in Pune was flooded on 25 November 2026 and reported 20 days later. Is that late?", EXECUTIVE))
    assert "Circular_LS-CL-2026-41_scanned.pdf, paragraph 2" in evidence


def test_an_amendment_comes_with_its_section():
    evidence = cited(retrieve("A car was hauled to the workshop on a flatbed after a crash near Pune. How much is reimbursed?", EXECUTIVE))
    assert "16_Motor_Claims_Manual_2026.pdf, section 7.3" in evidence
    assert "16_Motor_Claims_Manual_2026.pdf, Annexure C, E-07" in evidence
    assert "16_Motor_Claims_Manual_2026.pdf, Annexure C, E-09" not in evidence  # only proposed


def test_a_claims_papers_lead_to_the_rule():
    evidence = cited(retrieve("Does claim CL-26-0001886 need a physical survey?", EXECUTIVE))
    assert "16_Motor_Claims_Manual_2026.pdf, section 4.7" in evidence


def test_a_recorded_complaint_brings_the_grievance_deadline():
    evidence = cited(retrieve("A customer complained about claim CL-26-0003158 on a recorded helpline call. "
                              "By what date must LaneSure resolve that complaint?", EXECUTIVE))
    assert "14_Grievance_Redressal_Policy.pdf, clause R2" in evidence[:8]  # the agent reads the first 8


def test_a_passage_about_the_table_below_brings_the_table():
    evidence = cited(retrieve("For private car policies that start on or after 1 January 2027, "
                              "what depreciation will apply to plastic parts?", EXECUTIVE))
    assert "20_Rate_Card_Addendum_RC-2027-01.pdf, Schedule A" in evidence[:8]


def test_todays_policy_does_not_get_the_2027_table():
    evidence = cited(retrieve("A private car policy starts today. What depreciation applies to a plastic bumper?", EXECUTIVE))
    assert not [c for c in evidence if "RC-2027" in c]


def test_garage_notice_for_a_past_date():
    found = retrieve("Could a customer get cashless repair at garage G-185 on 20 August 2026?", EXECUTIVE)
    assert found.pinned[0]["citation"] == "bulletin_2026-08-03.md, item 1"


def test_an_unreadable_fax_is_reported():
    found = retrieve("What did the surveyor's fax say about claim CL-26-0001255?", EXECUTIVE)
    assert found.pinned[0]["metadata"]["status"] == "unreadable"


def test_the_faq_appears_only_when_asked_about():
    assert not [c for c in cited(retrieve("How soon must I report an accident?", SON)) if "FAQ" in c]
    assert [c for c in cited(retrieve("The FAQ says my bonus drops by one slab. Is that right?", SON)) if "FAQ" in c]


def test_search_still_works_without_the_reranker(monkeypatch):
    monkeypatch.setattr(pipeline.rerank, "scores", lambda question, hits: None)
    assert len(retrieve("Does Nil Depreciation cover tyres?", EXECUTIVE).hits) == 5
