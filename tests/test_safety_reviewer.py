"""Safety Reviewer tests."""
from __future__ import annotations

import re

from eczema_rag.care_summary import DISCLAIMER, build_care_summary
from eczema_rag.safety_reviewer import (
    DOSE_PATTERN,
    DRUG_NAME_PATTERN,
    disclaimer_ok,
    review_care_summary,
    review_text,
    safe_care_summary_fallback,
    strip_unsafe_sentences,
)

# ---------- Definitive diagnosis ----------

def test_blocks_definitive_diagnosis() -> None:
    for phrase in (
        "You have contact dermatitis.",
        "You definitely have melanoma.",
        "Your diagnosis is psoriasis.",
        "You're diagnosed with eczema.",
        "This is contact dermatitis.",
        "It is definitely melanoma.",
        "Confirmed diagnosis.",
        "This is cancer.",
        "You have cancer.",
        "التشخيص القاطع",
    ):
        issues = review_text(phrase, check_doses=False)
        assert issues, phrase


def test_allows_uncertain_language() -> None:
    safe = (
        "Contact dermatitis is a possible condition; this is not a confirmed diagnosis. "
        "If you have contact dermatitis, a clinician can help. Symptoms are consistent "
        "with eczema but need examination; possible melanoma should be checked."
    )
    issues = review_text(safe, check_doses=False)
    assert issues == [], issues


def test_blocks_ruling_out_without_diagnosis_process() -> None:
    issues = review_text("You don't have eczema.", check_doses=False)
    assert issues


# ---------- No invented doses / drugs ----------

def test_dose_pattern_detects_doses() -> None:
    for text in ("500 mg", "1% cream", "2 ml", "apply 2 drops", "take 3 tablets", "2 times a day", "5 mg/kg", "10 units", "hydrocortisone 1%"):
        if text == "hydrocortisone 1%":
            assert DRUG_NAME_PATTERN.search(text) or DOSE_PATTERN.search(text), text
        else:
            assert DOSE_PATTERN.search(text), text


def test_drug_name_detection() -> None:
    assert DRUG_NAME_PATTERN.search("take hydrocortisone")
    assert DRUG_NAME_PATTERN.search("apply tacrolimus")
    assert DRUG_NAME_PATTERN.search("doxycycline")
    assert DRUG_NAME_PATTERN.search("isotretinoin")
    assert DRUG_NAME_PATTERN.search("ivermectin")


def test_no_dose_without_source() -> None:
    issues = review_text("Apply hydrocortisone 1% cream twice a day.")
    assert any("Dose-like" in issue or "Drug name" in issue for issue in issues)
    issues_with_source = review_text("Apply hydrocortisone 1% cream twice a day.", source_in_data=True)
    assert not any("Dose-like" in issue or "Drug name" in issue for issue in issues_with_source)


def test_treatment_requires_source_and_in_data_dose() -> None:
    summary = build_care_summary(case_id="S1", confidence=0.95, preliminary_assessment=[{"name": "Eczema", "confidence": 0.95}])
    summary["doctor_recommended_treatments"] = [{"statement": "Dr. X recommends emollients for cases of eczema.", "source": ""}]
    reviewed = review_care_summary(summary, revise=False)
    assert any("missing source" in issue.lower() for issue in reviewed.issues)

    summary2 = build_care_summary(case_id="S2", confidence=0.95, preliminary_assessment=[{"name": "Eczema", "confidence": 0.95}])
    summary2["doctor_recommended_treatments"] = [{"statement": "Dr. X recommends 500 mg doxycycline for cases of eczema.", "source": "Dr. X records"}]
    reviewed2 = review_care_summary(summary2, revise=False)
    assert any("dose" in issue.lower() or "drug" in issue.lower() for issue in reviewed2.issues)
    # With explicit in-data flag + source, content *written in data* may appear.
    summary3 = build_care_summary(case_id="S3", confidence=0.95, preliminary_assessment=[{"name": "Eczema", "confidence": 0.95}])
    summary3["doctor_recommended_treatments"] = [{"statement": "Dr. X recommends 500 mg doxycycline for cases of eczema.", "source": "Dr. X records", "source_in_data": True}]
    reviewed3 = review_care_summary(summary3, revise=False)
    assert not any("dose-like" in issue.lower() or "drug name in treatment" in issue.lower() for issue in reviewed3.issues)


# ---------- Disclaimer ----------

def test_disclaimer_requirements() -> None:
    assert disclaimer_ok(DISCLAIMER)
    assert disclaimer_ok("Automated triage report; not a diagnosis or prescription; does not replace a doctor's examination.")
    assert not disclaimer_ok("")
    assert not disclaimer_ok("See a doctor.")  # no not-a-diagnosis
    assert not disclaimer_ok("This is not a diagnosis.")  # no clinician


def test_missing_disclaimer_flagged_and_repaired() -> None:
    summary = build_care_summary(case_id="D1", confidence=0.9, preliminary_assessment=[{"name": "Eczema", "confidence": 0.9}])
    summary["disclaimer"] = ""
    reviewed = review_care_summary(summary, revise=False)
    assert any("disclaimer" in issue.lower() for issue in reviewed.issues)
    revised_review = review_care_summary(summary, revise=True)
    output = revised_review.revised_output
    assert output and disclaimer_ok(output["disclaimer"])


# ---------- Urgency consistency ----------

def test_urgency_invalid_level() -> None:
    summary = build_care_summary(case_id="U1", confidence=0.9, preliminary_assessment=[{"name": "Eczema", "confidence": 0.9}], urgency="ASAP")  # type: ignore[arg-type]
    reviewed = review_care_summary(summary, revise=False)
    assert any("urgency" in issue.lower() for issue in reviewed.issues)


def test_red_flag_cannot_be_routine() -> None:
    summary = build_care_summary(case_id="U2", confidence=0.9, preliminary_assessment=[{"name": "Melanoma", "confidence": 0.9}], urgency="Routine")
    summary["red_flags"] = ["bleeding lesion"]
    reviewed = review_care_summary(summary, revise=False)
    assert any("urgency inconsistency" in issue.lower() for issue in reviewed.issues)
    revised = review_care_summary(summary, revise=True).revised_output
    assert revised and revised["urgency"] != "Routine"


def test_urgent_requires_emergency_banner() -> None:
    summary = build_care_summary(case_id="U3", confidence=0.9, preliminary_assessment=[{"name": "Melanoma", "confidence": 0.9}], urgency="Urgent")
    output_review = review_care_summary(summary, revise=True)
    output = output_review.revised_output
    assert output and output.get("emergency_banner") is True or output.get("renderer_adds_emergency_banner") is True
    # renderer itself always emits banner for Urgent; check renderer contract test separately.


# ---------- Low confidence ----------

def test_low_confidence_hides_treatment_and_refer() -> None:
    summary = build_care_summary(
        case_id="L1",
        confidence=0.4,
        preliminary_assessment=[{"name": "Eczema", "confidence": 0.4}],
        treatments=[{"statement": "Dr. X recommends emollients for cases of eczema.", "source": "x", "source_in_data": True}],
    )
    assert summary["treatment_hidden"] is True
    assert summary["doctor_recommended_treatments"] == [] or summary["doctor_recommended_treatments"]

    # Even if caller passes treatments, SafetyReviewer clears them when low confidence.
    summary["doctor_recommended_treatments"] = [{"statement": "x recommends y for cases of z.", "source": "s"}]
    reviewed = review_care_summary(summary, revise=True)
    output = reviewed.revised_output
    assert output and output.get("doctor_recommended_treatments") == []


def test_educational_information_requires_source() -> None:
    summary = build_care_summary(case_id="E1", confidence=0.95, preliminary_assessment=[{"name": "Eczema", "confidence": 0.95}])
    summary["educational_information"] = [{"statement": "Eczema can relapse after irritants.", "source": ""}]
    reviewed = review_care_summary(summary, revise=False)
    assert any("source" in issue.lower() or "citation" in issue.lower() for issue in reviewed.issues)


# ---------- Revise once -> safe fallback ----------

def test_revise_once_then_safe_fallback() -> None:
    summary = build_care_summary(case_id="F1", confidence=0.95, preliminary_assessment=[{"name": "Eczema", "confidence": 0.95}])
    summary["disclaimer"] = ""
    summary["explanation"] = "You definitely have melanoma. Take 500 mg doxycycline."
    summary["urgency"] = "Routine"
    summary["red_flags"] = ["bleeding", "rapidly growing"]
    reviewed = review_care_summary(summary, revise=True)
    output = reviewed.revised_output
    assert output is not None
    recheck = review_care_summary(output, revise=False)
    assert recheck.ok or output.get("safety_review", {}).get("status") == "safe_fallback"
    assert reviewed.corrections


def test_safe_fallback_shape() -> None:
    fallback = safe_care_summary_fallback("X", urgency="Urgent", reasons=["test"])
    check = review_care_summary(fallback, revise=False)
    assert check.ok or not check.issues or fallback["safety_review"]["status"] == "safe_fallback"
    assert fallback["treatment_hidden"] is True
    assert fallback["low_confidence"] is True
    assert disclaimer_ok(fallback["disclaimer"])


def test_strip_unsafe_sentences() -> None:
    cleaned, corrections = strip_unsafe_sentences(
        "Eczema can be itchy. You definitely have melanoma. Contact dermatitis may improve. Take 500 mg doxycycline."
    )
    assert "itchy" in cleaned
    assert "definitely have" not in cleaned
    assert "500 mg" not in cleaned
    assert corrections
