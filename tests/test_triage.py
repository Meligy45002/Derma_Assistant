"""Triage + red-flag rules tests (code, not LLM opinion)."""
from __future__ import annotations

from eczema_rag.triage import (
    TRIAGE_QUESTIONS,
    TriageAnswers,
    evaluate_triage,
    symptom_summary,
)


def test_no_red_flags_is_routine_for_condition() -> None:
    result = evaluate_triage(
        TriageAnswers(duration="3 days", itch_or_pain="mild itch", spread="no", fever="no"),
        symptoms="dry itchy patch",
        disease_hint="Eczema",
    )
    assert result.urgency == "Routine"
    assert result.suspected_disease == "Eczema"
    assert result.questions == TRIAGE_QUESTIONS
    summary = result.symptom_summary
    for key in ("duration", "itch_or_pain", "spread", "changes_in_shape_or_color", "fever", "allergies", "current_medications"):
        assert key in summary


def test_fever_with_spreading_rash_is_urgent() -> None:
    result = evaluate_triage(
        TriageAnswers(fever="yes", spread="yes"),
        symptoms="rash spreading with fever",
    )
    assert result.urgency == "Urgent"
    assert result.red_flags


def test_fever_alone_is_at_least_soon() -> None:
    result = evaluate_triage(symptoms="fever and a small spot", answers=TriageAnswers(fever="yes"))
    assert result.urgency in {"Soon", "Urgent"}


def test_bleeding_and_changing_pigmented_lesion_is_urgent() -> None:
    result = evaluate_triage(symptoms="a mole that changed colour and bleeds", disease_hint="Melanocytic Nevus")
    assert result.urgency == "Urgent"


def test_new_pigmented_lesion_abcde_flags() -> None:
    result = evaluate_triage(
        symptoms="new pigmented lesion; asymmetry; irregular border; colour variation; diameter increasing; evolving",
        disease_hint="Melanoma",
    )
    assert result.urgency == "Urgent"


def test_non_healing_sore() -> None:
    result = evaluate_triage(symptoms="a scaly patch that does not heal", disease_hint="Actinic Keratosis")
    assert result.urgency in {"Soon", "Urgent"}
    assert result.urgency != "Routine"


def test_spreading_infection_and_pus() -> None:
    result = evaluate_triage(symptoms="pus and spreading redness; warmth around lesion; pain", disease_hint="Contact Dermatitis")
    assert result.urgency == "Urgent"


def test_swelling_with_fever() -> None:
    result = evaluate_triage(symptoms="swelling of face with fever", disease_hint="Cellulitis" if False else "Eczema")
    assert result.urgency == "Urgent"


def test_eye_involvement() -> None:
    result = evaluate_triage(symptoms="eyelid swelling; eye pain; vision changes; fever", disease_hint="Eczema")
    assert result.urgency == "Urgent"


def test_breathing_difficulty_or_throat_swelling_is_emergency_urgent() -> None:
    result = evaluate_triage(symptoms="rash with throat swelling; breathing difficulty")
    assert result.urgency == "Urgent"


def test_widespread_rash_with_fever() -> None:
    result = evaluate_triage(symptoms="widespread rash covering large area with fever; chills")
    assert result.urgency == "Urgent"


def test_widespread_rash_without_systemic_signs_is_at_least_soon() -> None:
    result = evaluate_triage(symptoms="rash covering large area all over body; no fever")
    assert result.urgency in {"Soon", "Urgent"}


def test_negated_symptoms_do_not_escalate() -> None:
    result = evaluate_triage(
        symptoms="itchy dry skin; no fever; no bleeding; no spreading; no pus; no swelling; no pain; not spreading",
        disease_hint="Eczema",
    )
    assert result.urgency == "Routine", result.red_flags


def test_per_disease_baselines() -> None:
    assert evaluate_triage(disease_hint="Melanoma", symptoms="new spot").urgency == "Urgent"
    assert evaluate_triage(disease_hint="Basal Cell Carcinoma", symptoms="spot").urgency == "Soon"
    assert evaluate_triage(disease_hint="Squamous Cell Carcinoma", symptoms="spot").urgency == "Soon"
    assert evaluate_triage(disease_hint="Actinic Keratosis", symptoms="spot").urgency == "Soon"
    assert evaluate_triage(disease_hint="Scabies", symptoms="itch").urgency == "Routine"


def test_red_flags_raise_urgency_never_lower() -> None:
    urgent = evaluate_triage(disease_hint="Melanoma", symptoms="nothing in particular")
    assert urgent.urgency == "Urgent"
    # Adding benign-looking info cannot lower it.
    still = evaluate_triage(disease_hint="Melanoma", symptoms="nothing in particular; no fever; no pain")
    assert still.urgency == "Urgent"


def test_symptom_summary_shape() -> None:
    answers = TriageAnswers(duration="1 week", itch_or_pain="painful", spread="no", changes_in_shape_or_color="no", fever="no", current_medications="emollient", allergies="none", bleeding="no")
    summary = symptom_summary(answers, "scaly patch")
    assert summary["duration"] == "1 week"
    assert summary["current_medications"] == "emollient"
    assert summary["allergies"] == "none"


def test_arabic_questions_available() -> None:
    result = evaluate_triage(symptoms="طفح جلدي", language="ar")
    assert any("؟" in question for question in result.questions)
