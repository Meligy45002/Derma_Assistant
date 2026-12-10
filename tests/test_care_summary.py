"""Care Summary PDF + content tests."""
from __future__ import annotations

from pypdf import PdfReader

from eczema_rag.care_summary import (
    DISCLAIMER,
    EMERGENCY_BANNER_TEXT,
    GENERAL_EMERGENCY_WARNINGS,
    build_care_summary,
    render_care_summary_pdf,
)
from eczema_rag.safety_reviewer import review_care_summary


def sample_summary(**overrides):
    summary = build_care_summary(
        case_id="CS-1",
        symptom_summary={
            "duration": "3 days", "itch_or_pain": "itchy", "spread": "no",
            "changes_in_shape_or_color": "no", "fever": "no", "allergies": "none",
            "current_medications": "emollient",
        },
        image_quality={"ok": True, "summary": "Good"},
        preliminary_assessment=[
            {"name": "Contact Dermatitis", "confidence": 0.88},
            {"name": "Eczema", "confidence": 0.07},
            {"name": "Scabies", "confidence": 0.05},
        ],
        confidence=0.88,
        urgency="Routine",
        urgency_reasons=["No red-flag rules triggered."],
        suspected_disease="Contact Dermatitis",
        treatments=[{"statement": "Dr. X recommends emollients for cases of contact dermatitis.", "source": "Dr. X clinic notes p.1", "source_in_data": True}],
        educational_information=[{"statement": "Contact dermatitis can result from irritants or allergens.", "source": "BAD contact dermatitis 2017 p.3"}],
        suggested_specialist="Dermatology",
        doctors=[{"name": "Dr. A", "distance_km": 2.5, "address": "1 St", "city": "Cairo", "phone": "123", "map_link": "https://maps.example/x"}],
        emergency_warnings=["Fever or chills", "Spreading redness"],
        case_information={"age": "34", "city": "Cairo"},
    )
    summary.update(overrides)
    return summary


def pdf_text(path) -> str:
    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def test_all_sections_present(tmp_path) -> None:
    output = render_care_summary_pdf(sample_summary(), tmp_path / "cs.pdf")
    text = pdf_text(output)
    assert output.stat().st_size > 1000
    for section in (
        "Case information", "Image quality", "Preliminary assessment",
        "Urgency level", "Symptom summary", "Doctor-recommended treatments",
        "Educational information", "Suggested specialist", "Emergency warning signs",
        "Disclaimer", "Doctor review box",
    ):
        assert section in text, section
    assert "Care Summary" in text


def test_case_info_top3_urgency_symptoms(tmp_path) -> None:
    output = render_care_summary_pdf(sample_summary(), tmp_path / "cs.pdf")
    text = pdf_text(output)
    assert "CS-1" in text
    assert "Cairo" in text
    assert "Contact Dermatitis" in text
    assert "88%" in text
    assert "Routine" in text
    assert "3 days" in text
    assert "Dr. A" in text
    assert "2.5 km" in text


def test_treatment_source_disclaimer_and_no_invented_dose(tmp_path) -> None:
    output = render_care_summary_pdf(sample_summary(), tmp_path / "cs.pdf")
    text = pdf_text(output)
    assert "Dr. X recommends emollients" in text
    assert "Dr. X clinic notes p.1" in text
    assert "not a diagnosis" in text.lower()
    assert "not a diagnosis or prescription" in text.lower() or "not a prescription" in text.lower() or "not a medical prescription" in text.lower()
    assert "not replace a doctor's examination" in text or "does not replace a doctor's examination" in text
    import re
    # No invented drug/dose inside section 6 (treatments).
    section_start = text.index("Doctor-recommended treatments")
    section_end = text.index("Educational information")
    treatments_section = text[section_start:section_end]
    for match in re.finditer(r"\d+\s*(mg|ml|mcg|g|%)", treatments_section, re.I):
        raise AssertionError(f"Unexpected dose-like content in treatments: {match.group(0)}")


def test_urgent_opens_with_emergency_banner(tmp_path) -> None:
    output = render_care_summary_pdf(sample_summary(urgency="Urgent", emergency_banner=True), tmp_path / "urgent.pdf")
    text = pdf_text(output)
    assert EMERGENCY_BANNER_TEXT in text
    # banner appears before case information
    assert text.index(EMERGENCY_BANNER_TEXT) < text.index("Case information")


def test_low_confidence_hides_treatment_and_refers(tmp_path) -> None:
    summary = sample_summary(confidence=0.4, low_confidence=True, treatment_hidden=True, doctor_recommended_treatments=[], treatments=[])
    summary["doctor_recommended_treatments"] = []
    output = render_care_summary_pdf(summary, tmp_path / "low.pdf")
    text = pdf_text(output)
    assert "Not sure, please see a doctor" in text
    assert "Treatment section hidden" in text
    assert "Dr. X recommends emollients" not in text


def test_per_disease_and_general_emergency_warnings(tmp_path) -> None:
    summary = build_care_summary(
        case_id="M1",
        confidence=0.9,
        preliminary_assessment=[{"name": "Melanoma", "confidence": 0.9}],
        urgency="Urgent",
        suspected_disease="Melanoma",
    )
    output = render_care_summary_pdf(summary, tmp_path / "m.pdf")
    text = pdf_text(output)
    assert "ABCDE" in text or "asymmetry" in text.lower()
    assert "bleeding" in text.lower()
    assert "fever" in text.lower()


def test_blank_doctor_review_box(tmp_path) -> None:
    output = render_care_summary_pdf(sample_summary(), tmp_path / "cs.pdf")
    text = pdf_text(output)
    assert "Doctor name" in text
    assert "Signature" in text
    assert "Notes" in text


def test_arabic_rendering(tmp_path) -> None:
    output = render_care_summary_pdf(sample_summary(language="ar", disclaimer=""), tmp_path / "ar.pdf")
    data = output.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(data) > 5000


def test_safety_review_then_render(tmp_path) -> None:
    summary = sample_summary()
    summary["explanation"] = "This is contact dermatitis. Take 500 mg doxycycline."
    reviewed = review_care_summary(summary, revise=True)
    output = render_care_summary_pdf(reviewed.revised_output or summary, tmp_path / "safe.pdf")
    text = pdf_text(output)
    assert "500 mg" not in text
    assert "doxycycline" not in text.lower()
    assert reviewed.corrections


def test_disclaimer_constants() -> None:
    assert "not a diagnosis" in DISCLAIMER
    assert "not a diagnosis or prescription" in DISCLAIMER or "not a prescription" in DISCLAIMER
    assert "doctor" in DISCLAIMER
    assert GENERAL_EMERGENCY_WARNINGS
