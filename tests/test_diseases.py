"""Disease registry tests - expanded scope beyond eczema (Derma-Assistant-main)."""
from __future__ import annotations

from eczema_rag.diseases import (
    DISEASE_NAMES,
    DISEASES,
    URGENCY_LEVELS,
    canonical_disease,
    canonicalize_classifier_label,
    detect_disease_in_text,
    disease_keywords,
    disease_spec,
    emergency_warnings_for_disease,
    specialty_for_disease,
    urgency_for_disease,
)

# Confirmed outputs in Derma-Assistant-main cell 4 + printed counts (12).
CONFIRMED_OUTPUTS = {
    "Actinic Keratosis", "Atopic Dermatitis", "Basal Cell Carcinoma",
    "Contact Dermatitis", "Eczema", "Melanocytic Nevus", "Melanoma", "Scabies",
    "Seborrheic Dermatitis", "Seborrheic Keratosis", "Squamous Cell Carcinoma",
    "Tinea Corporis",
}

# HAM10000 `label_map` targets in Derma-Assistant-main cell 2 (4 extra).
HAM10000_MAPPED = {
    "Actinic Keratoses and Intraepithelial Carcinoma",
    "Benign Keratosis-like Lesion",
    "Vascular Lesion",
    "Dermatofibroma",
}


def test_not_just_eczema_all_skin_diseases_from_derma_assistant_main() -> None:
    names = set(DISEASE_NAMES)
    assert len(DISEASES) == 16
    assert len(names) == 16
    assert CONFIRMED_OUTPUTS <= names
    assert HAM10000_MAPPED <= names
    assert names != {"Eczema"}


def test_every_disease_has_complete_disease_spec() -> None:
    for spec in DISEASES:
        assert spec.name
        assert spec.name_ar, spec.name
        assert spec.specialty, spec.name
        assert spec.urgency in URGENCY_LEVELS, spec.name
        assert spec.urgency in {"Routine", "Soon", "Urgent"}
        assert spec.synonyms, spec.name
        assert spec.red_flags, spec.name
        assert spec.emergency_warnings, spec.name
        assert spec.source_targets, spec.name
        assert spec.knowledge_status in {"partial", "pending_licensed_source"}
        assert spec.slug


def test_canonicalization_aliases() -> None:
    assert canonical_disease("atopic eczema") == "Atopic Dermatitis"
    assert canonical_disease("AD") == "Atopic Dermatitis"
    assert canonical_disease("BCC") == "Basal Cell Carcinoma"
    assert canonical_disease("basal cell cancer") == "Basal Cell Carcinoma"
    assert canonical_disease("SCC") == "Squamous Cell Carcinoma"
    assert canonical_disease("MEL") == "Melanoma"
    assert canonical_disease("malignant melanoma") == "Melanoma"
    assert canonical_disease("nv") == "Melanocytic Nevus"
    assert canonical_disease("mole") == "Melanocytic Nevus"
    assert canonical_disease("ACK") == "Actinic Keratosis"
    assert canonical_disease("akiec") == "Actinic Keratoses and Intraepithelial Carcinoma"
    assert canonical_disease("bkl") == "Benign Keratosis-like Lesion"
    assert canonical_disease("vasc") == "Vascular Lesion"
    assert canonical_disease("df") == "Dermatofibroma"
    assert canonical_disease("SEK") == "Seborrheic Keratosis"
    assert canonical_disease("CD") == "Contact Dermatitis"
    assert canonical_disease("contact eczema") == "Contact Dermatitis"
    assert canonical_disease("SD") == "Seborrheic Dermatitis"
    assert canonical_disease("dandruff") == "Seborrheic Dermatitis"
    assert canonical_disease("ringworm") == "Tinea Corporis"
    assert canonical_disease("fungal infection") == "Tinea Corporis"
    assert canonical_disease("scabies") == "Scabies"
    assert canonical_disease("nonsense") is None


def test_detect_disease_in_text_and_arabic() -> None:
    assert detect_disease_in_text("I think I have contact dermatitis from detergent") == "Contact Dermatitis"
    assert detect_disease_in_text("a changing mole on my arm") == "Melanocytic Nevus"
    assert detect_disease_in_text("my scalp has dandruff") == "Seborrheic Dermatitis"
    assert detect_disease_in_text("الإكزيما") == "Eczema"
    assert detect_disease_in_text("التهاب الجلد التأتبي") == "Atopic Dermatitis"
    assert detect_disease_in_text("hello world") is None


def test_specialty_urgency_emergency_helpers() -> None:
    assert specialty_for_disease("Melanoma") == "Dermatology"
    assert urgency_for_disease("Melanoma") == "Urgent"
    assert urgency_for_disease("Contact Dermatitis") == "Routine"
    assert emergency_warnings_for_disease("Melanoma")
    spec = disease_spec("Eczema")
    assert spec and spec.name_ar


def test_classifier_label_mapping() -> None:
    assert canonicalize_classifier_label("AD") == "Atopic Dermatitis"
    assert canonicalize_classifier_label("CD") == "Contact Dermatitis"
    assert canonicalize_classifier_label("SD") == "Seborrheic Dermatitis"
    assert canonicalize_classifier_label("nv") == "Melanocytic Nevus"
    assert canonicalize_classifier_label("Contact Dermatitis") == "Contact Dermatitis"
    assert canonicalize_classifier_label("Tinea Corporis") == "Tinea Corporis"
    assert canonicalize_classifier_label("Psoriasis") is None


def test_disease_keywords_include_arabic_and_english() -> None:
    keywords = disease_keywords()
    lowered = {keyword.casefold() for keyword in keywords}
    assert "contact dermatitis" in lowered
    assert "melanoma" in lowered
    assert "الإكزيما" in keywords
    assert len(keywords) > len(DISEASES)
