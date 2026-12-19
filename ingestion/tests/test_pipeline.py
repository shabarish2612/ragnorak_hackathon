"""Do the files come out right? Each test checks one behaviour."""
import re

import pymupdf
import pytest

from ingestion import config
from ingestion.file_filter import select_files
from ingestion.masking import mask
from ingestion.parsers import SkipFile, parse


def find(records, source, clause):
    return next(r["metadata"] for r in records if source in r["metadata"]["source_file"] and r["metadata"]["clause"] == clause)


def test_every_file_is_classified():
    selected = select_files(config.docs_dir(), config.MANIFEST_PATH)
    assert {name: len(files) for name, files in selected.items()} == {"ingest": 95, "stub": 2, "exclude": 10, "unknown": 0}


def test_an_unknown_file_stops_the_build(tmp_path):
    (tmp_path / "surprise.pdf").write_text("x")
    with pytest.raises(ValueError, match="surprise.pdf"):
        select_files(tmp_path, config.MANIFEST_PATH)


def test_an_unknown_file_can_be_skipped_instead(tmp_path):
    (tmp_path / "surprise.pdf").write_text("x")
    assert len(select_files(tmp_path, config.MANIFEST_PATH, strict=False)["unknown"]) == 1


def test_excluded_files_never_reach_the_index(records):
    paths = " ".join(r["metadata"]["source_path"] for r in records)
    for excluded in ("_archive", "21_Other_Insurers", "24_IT", "25_Claims", "30_Facilities", "2025-31", "2026-38"):
        assert excluded not in paths


def test_planted_citation_is_absent(records):
    assert not [r["id"] for r in records if "MC-2026/09" in r["text"]]


def test_chunk_ids_are_unique(records):
    assert len({r["id"] for r in records}) == len(records)


def test_every_wording_clause_has_its_own_chunk(records):
    for version in ("v3", "v4", "v5"):
        clauses = {r["metadata"]["clause"] for r in records if f"Car_{version}" in r["metadata"]["source_file"]}
        assert {"clause A2", "clause C4A", "clause C8", "clause F1", "clause G2", "Schedule A", "Schedule B", "Schedule C"} <= clauses


def test_schedule_c_continues_on_the_next_page(records):
    assert "5 or more | 50%" in find(records, "Car_v4", "Schedule C")["text"]


def test_plastic_rate_by_version(records):
    assert "plastic parts | 50%" in find(records, "Car_v3", "Schedule A")["text"]
    assert "plastic parts | 40%" in find(records, "Car_v5", "Schedule A")["text"]


def test_addendum_rates_come_from_the_image(records):
    assert re.search(r"plastic parts \| 35%", find(records, "RC-2027-01", "Schedule A")["text"])


def test_circular_44_uses_the_signed_page(records):
    text = find(records, "2026-44", "paragraph 2")["text"]
    assert "₹1,00,000" in text and "1,60,000" not in text


def test_towing_footnote_and_endorsements_are_linked(records):
    section = find(records, "Motor_Claims_Manual", "section 7.3")
    assert "Annexure C" in section["text"]
    assert "E-07" in section["amended_by"]


def test_endorsement_status_and_dates(records):
    assert find(records, "Manual", "Annexure C, E-07")["effective_from"] == 20261101
    assert find(records, "Manual", "Annexure C, E-09")["status"] == "proposed"
    withdrawn = find(records, "Manual", "Annexure C, E-05")
    assert (withdrawn["status"], withdrawn["effective_to"]) == ("withdrawn", 20260719)


def test_sop_update_interval(records):
    assert "48 hours" in find(records, "04_Claims_Desk_SOP", "section 6")["text"]


def test_tracked_changes_are_ignored():
    draft = next(config.docs_dir().glob("25_*.docx"))
    text = " ".join(line for _page, line in parse(draft, "docx"))
    assert "every 48 hours" in text


def test_labour_formula_is_calculated(records):
    assert "Tier 3: ₹2,040" in find(records, "Labour_Rate", "sheet Rates_2026, Painting")["text"]


def test_field_note_keeps_the_corrected_reading(records):
    text = find(records, "field_note", "field note")["text"]
    assert "1,62,400" in text and "~~98,400~~" in text


def test_corrected_bulletin_is_marked(records):
    wrong = [r["metadata"] for r in records if r["metadata"]["source_file"] == "bulletin_2026-06-15.md"]
    assert wrong[0]["corrected_by"] == "bulletin_2026-06-22.md"


def test_unreadable_fax_is_a_stub(records):
    fax = find(records, "fax_2026", "unreadable file")
    assert fax["status"] == "unreadable" and fax["claim_no"] == "CL-26-0001255"


@pytest.mark.parametrize("raw, masked", [
    ("5832 1111 4426", "XXXX XXXX 4426"),
    ("09999 12345", "XXXXXX2345"),
    ("+91 98765 43210", "XXXXXX3210"),
    ("+91 ••••• 41692", "XXXXXX1692"),
    ("LS-PC-26-015265 and CL-26-0001003", "LS-PC-26-015265 and CL-26-0001003"),
])
def test_masking(raw, masked):
    assert mask(raw) == masked


def test_no_full_id_number_in_index_or_transcripts(records):
    saved = [path.read_text(encoding="utf-8").split("---\n", 2)[2] for path in config.TRANSCRIPTS_DIR.glob("*.md")]
    for text in [r["text"] for r in records] + saved:
        assert mask(text) == text


def test_protected_pdf_needs_the_password(tmp_path, monkeypatch):
    path, pdf = tmp_path / "siu.pdf", pymupdf.open()
    pdf.new_page().insert_text((72, 72), "CL-26-0000001 finding")
    pdf.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="test-only", owner_pw="test-only")

    monkeypatch.delenv("SIU_PDF_PASSWORD", raising=False)
    with pytest.raises(SkipFile):
        parse(path, "encrypted_pdf")
    monkeypatch.setenv("SIU_PDF_PASSWORD", "test-only")
    assert parse(path, "encrypted_pdf") == [(1, "CL-26-0000001 finding")]
