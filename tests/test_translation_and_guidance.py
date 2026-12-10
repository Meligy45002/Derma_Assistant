"""Full translation + condition-specific practical guidance + referral."""
from __future__ import annotations

from eczema_rag.care_summary import build_care_summary, render_care_summary_pdf
from eczema_rag.diseases import DISEASES
from eczema_rag.translation import localize_disease, practical_guidance_for, translate_text


def test_medical_terms_and_app_phrases_translate() -> None:
    assert translate_text("Contact Dermatitis", "ar")
    assert translate_text("Fever or chills", "ar") == "حمى أو قشعريرة"
    assert translate_text("Symptom summary", "ar") == "ملخص الأعراض"
    assert translate_text("Go to the nearest emergency department now.", "ar") == "اذهب إلى أقرب قسم طوارئ الآن."
    assert translate_text("No drug name or dose appears unless it comes from verified recorded data.", "ar")
    assert translate_text("Duration", "ar") == "المدة"
    assert translate_text("What causes contact dermatitis?", "ar")


def test_localize_disease_uses_registry_arabic_names() -> None:
    for spec in DISEASES:
        rendered = localize_disease(spec.name, "ar")
        assert rendered, spec.name
        if spec.name_ar:
            assert rendered == spec.name_ar


def test_every_disease_has_condition_specific_practical_guidance_en_ar() -> None:
    for spec in DISEASES:
        en = practical_guidance_for(spec.name, "en")
        ar = practical_guidance_for(spec.name, "ar")
        for field in ("practical_advice", "solutions", "what_to_avoid", "when_to_contact_doctor", "cannot_self_manage", "questions_for_doctor"):
            assert en[field], (spec.name, field)
            assert ar[field], (spec.name, field, ar)
            assert all(str(item).strip() for item in en[field])
            assert all(str(item).strip() for item in ar[field])
            assert en[field] != ar[field], (spec.name, field)
        assert en["condition"] == spec.name
        assert ar["condition_ar"] == spec.name_ar
        assert en["not_medical_prescription"] is True
        assert en["review_status"] == "draft_pending_clinician_review"


def test_condition_specific_not_generic_for_known_diseases() -> None:
    contact = practical_guidance_for("Contact Dermatitis", "en")
    melanoma = practical_guidance_for("Melanoma", "en")
    scabies = practical_guidance_for("Scabies", "en")
    contact_text = " ".join(sum((list(contact[k]) for k in ("practical_advice", "solutions", "what_to_avoid")), []))
    melanoma_text = " ".join(sum((list(melanoma[k]) for k in ("practical_advice", "solutions", "what_to_avoid")), []))
    scabies_text = " ".join(sum((list(scabies[k]) for k in ("practical_advice", "solutions", "what_to_avoid")), []))
    assert "irritants/allergens" in contact_text or "allergen" in contact_text
    assert "ABCDE" in melanoma_text or melanoma["when_to_contact_doctor"]
    assert "hot water" in scabies_text or "household" in scabies_text or "contacts" in scabies_text
    assert contact["practical_advice"] != melanoma["practical_advice"]
    assert contact["solutions"] != scabies["solutions"]


def test_no_invented_drugs_or_doses_in_practical_guidance() -> None:
    import re

    for spec in DISEASES:
        for language in ("en", "ar"):
            guidance = practical_guidance_for(spec.name, language)
            rendered = "\n".join(str(item) for value in guidance.values() if isinstance(value, list) for item in value)
            # No invented numeric dosing patterns. Words like "dose" in
            # disclaimers are okay; actual "X mg"/"X ml" content is not.
            assert not re.search(r"\d+(?:\.\d+)?\s*(?:mg|mcg|ml|mL|g|iu|units?)\b", rendered, re.I), (spec.name, rendered[:300])


def test_care_summary_has_practical_advice_solutions_referral() -> None:
    summary = build_care_summary(
        case_id="P1", confidence=0.9, preliminary_assessment=[{"name": "Contact Dermatitis", "confidence": 0.9}],
        suspected_disease="Contact Dermatitis", urgency="Routine", symptom_summary={"duration": "2 days"},
    )
    guidance = summary["practical_guidance"]
    assert guidance["condition"] == "Contact Dermatitis"
    assert guidance["practical_advice"]
    assert guidance["solutions"]
    assert guidance["cannot_self_manage"]
    assert guidance["when_to_contact_doctor"]
    assert guidance["questions_for_doctor"]


def test_render_care_summary_pdf_includes_practical_section_en(tmp_path) -> None:
    summary = build_care_summary(case_id="P2", confidence=0.9, preliminary_assessment=[{"name": "Melanoma", "confidence": 0.9}], suspected_disease="Melanoma", urgency="Urgent")
    output = render_care_summary_pdf(summary, tmp_path / "practical_en.pdf")
    from pypdf import PdfReader

    text = "\n".join(page.extract_text() or "" for page in PdfReader(str(output)).pages)
    assert "Practical advice, solutions & referral" in text
    assert "Practical advice" in text
    assert "Solutions" in text
    assert "What to avoid" in text
    assert "When to contact a doctor" in text
    assert "What cannot safely be handled at home" in text
    assert "Questions for your doctor" in text
    assert "ABCDE" in text or "asymmetry" in text.lower()
    assert "not a diagnosis" in text.lower()


def test_render_care_summary_pdf_full_arabic(tmp_path) -> None:
    summary = build_care_summary(case_id="P3", language="ar", confidence=0.9, preliminary_assessment=[{"name": "Contact Dermatitis", "confidence": 0.9}], suspected_disease="Contact Dermatitis", urgency="Routine", symptom_summary={"duration": "3 days", "itch_or_pain": "itchy"})
    output = render_care_summary_pdf(summary, tmp_path / "practical_ar.pdf")
    data = output.read_bytes()
    assert data.startswith(b"%PDF")
    assert len(data) > 5000
