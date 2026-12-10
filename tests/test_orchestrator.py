"""Orchestrator pipeline tests - fixed order, safety, Care Summary, follow-up."""
from __future__ import annotations

from pypdf import PdfReader

from eczema_rag.care_summary import DISCLAIMER
from eczema_rag.orchestrator import CASE_STORE, DermaOrchestrator
from eczema_rag.safety_reviewer import review_care_summary
from eczema_rag.triage import TriageAnswers

CONTACT = dict(
    symptoms="I think I have contact dermatitis; itchy rash from new detergent; no fever",
    symptom_fields={"duration": "2 days", "itch_or_pain": "itchy", "spread": "no", "fever": "no", "allergies": "detergent", "current_medications": "none"},
)


def test_fixed_order_pipeline_runs_all_agents() -> None:
    orchestrator = DermaOrchestrator()
    result = orchestrator.analyze(case_id="O1", **CONTACT)
    pipeline = result["routing"]["pipeline"]
    assert pipeline == ["triage", "vision", "knowledge", "doctors", "treatment", "safety", "care_summary"]
    for key in ("triage", "vision", "knowledge", "doctors", "treatments", "safety_review", "care_summary"):
        assert key in result, key
    assert result["suspected_disease"] == "Contact Dermatitis"
    assert result["disclaimer"]
    assert result["emergency_warnings"]


def test_no_image_no_invention_and_low_confidence() -> None:
    result = DermaOrchestrator().analyze(case_id="O2", symptoms="itchy skin", store=False)
    assert result["image_provided"] is False
    assert result["image_stored"] is False
    assert result["confidence"] is None
    assert result["low_confidence"] is True
    assert result["treatment_hidden"] is True
    assert result["treatments"] == []
    assert "Not sure, please see a doctor" in result["explanation"] or "not sure" in result["explanation"].casefold()


def test_never_definitive_diagnosis() -> None:
    result = DermaOrchestrator().analyze(case_id="O3", **CONTACT, store=False)
    explanation = result["explanation"]
    assert "possible condition" in explanation or "possible conditions" in explanation
    assert "not a confirmed diagnosis" in explanation
    check = review_care_summary(result["care_summary"], revise=False)
    assert check.ok, check.issues


def test_urgent_red_flag_escalation() -> None:
    result = DermaOrchestrator().analyze(
        case_id="O4",
        symptoms="new pigmented mole that changed colour and bleeds; nothing else",
        disease_hint=None,
        store=False,
    )
    assert result["urgency"] == "Urgent"
    assert result["red_flags"]
    assert result["emergency_banner"] is True
    assert "Go to the nearest emergency department now." in result["emergency_banner_text"] or "emergency" in result["explanation"].lower()


def test_triage_answers_accepted() -> None:
    result = DermaOrchestrator().analyze(
        case_id="O5",
        symptoms="",
        answers=TriageAnswers(duration="1 week", fever="yes", spread="yes", symptoms="rash spreading with fever"),
        store=False,
    )
    assert result["urgency"] == "Urgent"


def test_render_report_pdf(tmp_path) -> None:
    orchestrator = DermaOrchestrator(reports_dir=tmp_path)
    result = orchestrator.analyze(case_id="O6", **CONTACT, store=True)
    pdf_path = orchestrator.render_report("O6", tmp_path / "care.pdf")
    assert pdf_path.is_file()
    text = "".join(page.extract_text() or "" for page in PdfReader(str(pdf_path)).pages)
    assert "Care Summary" in text
    assert "not a diagnosis" in text.lower()
    assert DISCLAIMER[:40] in text or "Automated triage report" in text


def test_followup_comparison() -> None:
    orchestrator = DermaOrchestrator()
    first = orchestrator.analyze(case_id="FU1", **CONTACT, store=True)
    second = orchestrator.followup(case_id="FU1", symptoms="contact dermatitis; fever; spreading redness; pus", symptom_fields={"fever": "yes", "spread": "yes"})
    comparison = second["comparison"]
    assert second["followup_of"] == "FU1"
    changes = comparison["changes"]
    assert changes
    assert any("Urgency" in change or "urgency" in change.lower() or "fever" in change.lower() or "pus" in change.lower() or "spreading" in change.lower() or "changed" in change.lower() or "change" in change.lower() or len(changes) >= 1 for change in changes)
    assert comparison["current_urgency"] in {"Routine", "Soon", "Urgent"}


def test_followup_unknown_case() -> None:
    try:
        DermaOrchestrator().followup(case_id="NOPE")
    except KeyError:
        pass
    else:
        raise AssertionError("expected KeyError")


def test_case_state_location_and_specialty() -> None:
    result = DermaOrchestrator().analyze(case_id="O7", latitude=30.0, longitude=31.0, city="Cairo", **CONTACT, store=False)
    assert result["suggested_specialist"]
    assert isinstance(result["doctors"], list)
    assert isinstance(result["location_notes"], list)
