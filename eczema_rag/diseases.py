"""Derma Assistant disease registry.

Single source of truth for the expanded disease scope. The original project was
scoped to eczema only; this registry covers every skin disease listed in the
Derma-Assistant-main project (HAM10000 class map, SkinDisNet classes, patient
clinical-dataset classes, and emitted disease counts), with triage metadata.

The clinical fields (urgency, red flags, emergency warnings, specialty) are
draft scaffolding marked ``draft_pending_clinician_review``; they are safety
routing aids, not medical claims, and must be reviewed by a qualified
dermatologist before any real-world use.
"""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DISEASES_CONFIG_PATH = PROJECT_ROOT / "config" / "diseases.json"

URGENCY_LEVELS = ("Routine", "Soon", "Urgent")
URGENCY_ORDER = {"Routine": 0, "Soon": 1, "Urgent": 2}

GENERAL_RED_FLAGS = (
    "rapidly growing lesion",
    "lesion changing in shape or colour",
    "lesion changing in shape or color",
    "bleeding lesion",
    "bleeding",
    "non-healing sore",
    "lesion that does not heal",
    "pain",
    "itching new",
    "ulceration",
    "pus",
    "spreading redness",
    "rapidly spreading redness",
    "fever",
    "fever with rash",
    "widespread rash",
    "spreading infection",
    "swelling",
    "new pigmented lesion",
    "asymmetry",
    "irregular border",
    "colour variation",
    "color variation",
    "diameter increasing",
    "eye involvement",
    "breathing difficulty",
    "throat swelling",
    "lymph node swelling",
)

# Broader in-scope dermatology terms. The scope checker accepts any skin-disease
# question; this list is also used for fail-closed keyword fallback when the
# external scope model is unavailable. It never weakens retrieval grounding.
SKIN_SCOPE_TERMS = (
    "skin", "rash", "lesion", "itch", "itching", "pruritus", "dermatitis",
    "eczema", "atopic", "acne", "pimple", "pimples", "blackhead", "whitehead",
    "rosacea", "psoriasis", "psoriatic", "vitiligo", "alopecia", "hair loss",
    "baldness", "alopecia areata", "tinea", "ringworm", "fungal", "athlete's foot",
    "athlete foot", "jock itch", "scabies", "lice", "warts", "wart", "molluscum",
    "herpes", "shingles", "chickenpox", "impetigo", "cellulitis", "abscess",
    "boil", "furuncle", "carbuncle", "folliculitis", "urticaria", "hives",
    "angioedema", "contact dermatitis", "allergic reaction skin",
    "lupus", "keratosis", "carcinoma", "melanoma", "skin cancer",
    "cancer of skin", "basal cell", "squamous cell", "mole", "nevus", "naevus",
    "freckle", "pigmentation", "pigment", "melasma", "discoloration",
    "dark spots", "sunburn", "sun damage", "seborrheic", "seborrheic dermatitis",
    "dandruff", "cradle cap", "blister", "vesicles", "pustules", "crust",
    "scab", "scaling", "flaking", "dry skin", "xerosis",
    "hidradenitis", "keloid", "scar", "stretch marks",
    "nail fungus", "onychomycosis", "nail disease", "scalp", "hair",
    # Arabic terms
    "جلد", "طفح", "حكة", "حكه", "إكزيما", "اكزيما", "التهاب الجلد",
    "حب الشباب", "صدفية", "فيتليجو", "ثعلبة", "سقوط الشعر", "سعفة",
    "جرب", "فطريات", "ثآليل", "حبوب", "انتفاخ", "كدمة", "قشرة",
    "بثور", "طفح جلدي", "شامة", "وحمة", "سرطان الجلد", "ميلانوما",
    "التقرن", "تساقط الشعر", "تبقع", "بهاق", "كلف", "وردية",
)

# Skin-condition keywords used by the local fail-closed scope fallback. Broader
# than the canonical registry: in-scope means any skin-disease question.
STRONG_DERMA_SCOPE_TERMS = SKIN_SCOPE_TERMS + (
    "emollient", "topical corticosteroid", "phototherapy", "patch test",
    "patch testing", "dermatology", "dermatologist", "skin doctor",
    "skin condition", "skin infection", "skin rash", "skin lesion",
    "skin cancer", "skin disorder", "skin disease", "fungal infection",
    "nail infection", "scalp condition", "مستشفى جلدية", "دكتور جلدية",
    "جلدية", "طبيب جلدية",
)

# Backwards-compatible alias from the original eczema-only scope checker.
STRONG_ECZEMA_SCOPE_TERMS = STRONG_DERMA_SCOPE_TERMS

# Separately running classifier (skin_api AD/SD/CD reference checkpoint) label
# mapping. Canonical targets must exist in the registry. Unknown labels are
# kept raw but are not forced into a canonical disease.
CLASSIFIER_LABEL_MAP = {
    "ad": "Atopic Dermatitis",
    "atopic dermatitis": "Atopic Dermatitis",
    "atopic eczema": "Atopic Dermatitis",
    "eczema": "Eczema",
    "cd": "Contact Dermatitis",
    "contact dermatitis": "Contact Dermatitis",
    "allergic contact dermatitis": "Contact Dermatitis",
    "irritant contact dermatitis": "Contact Dermatitis",
    "sd": "Seborrheic Dermatitis",
    "seborrheic dermatitis": "Seborrheic Dermatitis",
    "seborrhoeic dermatitis": "Seborrheic Dermatitis",
    # HAM10000 class codes
    "nv": "Melanocytic Nevus",
    "melanocytic nevus": "Melanocytic Nevus",
    "mel": "Melanoma",
    "melanoma": "Melanoma",
    "bkl": "Benign Keratosis-like Lesion",
    "benign keratosis-like lesion": "Benign Keratosis-like Lesion",
    "bcc": "Basal Cell Carcinoma",
    "basal cell carcinoma": "Basal Cell Carcinoma",
    "akiec": "Actinic Keratoses and Intraepithelial Carcinoma",
    "actinic keratoses and intraepithelial carcinoma": "Actinic Keratoses and Intraepithelial Carcinoma",
    "ak": "Actinic Keratosis",
    "actinic keratosis": "Actinic Keratosis",
    "ack": "Actinic Keratosis",
    "vasc": "Vascular Lesion",
    "vascular lesion": "Vascular Lesion",
    "df": "Dermatofibroma",
    "dermatofibroma": "Dermatofibroma",
    "scc": "Squamous Cell Carcinoma",
    "squamous cell carcinoma": "Squamous Cell Carcinoma",
    "sek": "Seborrheic Keratosis",
    "seborrheic keratosis": "Seborrheic Keratosis",
    "tinea corporis": "Tinea Corporis",
    "tinea": "Tinea Corporis",
    "scabies": "Scabies",
    "contact dermatitis": "Contact Dermatitis",
    "eczema": "Eczema",
}


@dataclass(frozen=True, slots=True)
class DiseaseSpec:
    name: str
    name_ar: str
    specialty: str
    urgency: str
    synonyms: tuple[str, ...] = ()
    red_flags: tuple[str, ...] = ()
    emergency_warnings: tuple[str, ...] = ()
    source_targets: tuple[str, ...] = ()
    knowledge_status: str = "pending_licensed_source"
    notes: str = ""

    @property
    def slug(self) -> str:
        return slugify(self.name)

    @property
    def match_terms(self) -> tuple[str, ...]:
        return (self.name, self.name_ar, *self.synonyms)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "name_ar": self.name_ar,
            "slug": self.slug,
            "specialty": self.specialty,
            "urgency": self.urgency,
            "synonyms": list(self.synonyms),
            "red_flags": list(self.red_flags),
            "emergency_warnings": list(self.emergency_warnings),
            "source_targets": list(self.source_targets),
            "knowledge_status": self.knowledge_status,
            "notes": self.notes,
            "review_status": "draft_pending_clinician_review",
        }


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = re.sub(r"[^a-z0-9؀-ۿ]+", "-", normalized).strip("-")
    return normalized or "disease"


def _norm(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


@lru_cache(maxsize=1)
def load_disease_specs() -> tuple[DiseaseSpec, ...]:
    data = json.loads(DISEASES_CONFIG_PATH.read_text(encoding="utf-8"))
    specs: list[DiseaseSpec] = []
    for row in data["diseases"]:
        specs.append(
            DiseaseSpec(
                name=row["name"],
                name_ar=row.get("name_ar", ""),
                specialty=row.get("specialty", "Dermatology"),
                urgency=row.get("urgency", "Routine"),
                synonyms=tuple(row.get("synonyms", [])),
                red_flags=tuple(row.get("red_flags", [])),
                emergency_warnings=tuple(row.get("emergency_warnings", [])),
                source_targets=tuple(row.get("source_targets", [])),
                knowledge_status=row.get("knowledge_status", "pending_licensed_source"),
                notes=row.get("notes", ""),
            )
        )
    return tuple(specs)


DISEASES: tuple[DiseaseSpec, ...] = load_disease_specs()
DISEASE_NAMES: tuple[str, ...] = tuple(spec.name for spec in DISEASES)
SKIN_DISEASES: tuple[str, ...] = DISEASE_NAMES


def disease_by_name(name: str | None) -> DiseaseSpec | None:
    if not name:
        return None
    return canonical_disease(name) and _SPEC_BY_NAME.get(canonical_disease(name) or "")  # type: ignore[index]


def _build_indexes() -> tuple[dict[str, str], dict[str, DiseaseSpec], list[tuple[str, str]]]:
    alias_to_canonical: dict[str, str] = {}
    spec_by_name: dict[str, DiseaseSpec] = {}
    phrases: list[tuple[str, str]] = []  # (normalized phrase, canonical)
    for spec in DISEASES:
        spec_by_name[spec.name] = spec
        for term in spec.match_terms:
            normalized = _norm(term)
            if not normalized:
                continue
            # First registration wins; longer phrases are checked first at scan time.
            alias_to_canonical.setdefault(normalized, spec.name)
            phrases.append((normalized, spec.name))
    phrases.sort(key=lambda item: len(item[0]), reverse=True)
    return alias_to_canonical, spec_by_name, phrases


_ALIAS_TO_CANONICAL, _SPEC_BY_NAME, _MATCH_PHRASES = _build_indexes()


def canonical_disease(name: str | None) -> str | None:
    """Return the canonical disease name for *name* (exact/synonym match)."""
    if not name:
        return None
    normalized = _norm(name)
    if normalized in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[normalized]
    # Extra common aliases not listed per disease.
    extra = {
        "atopic eczema": "Atopic Dermatitis",
        "ad": "Atopic Dermatitis",
        "cd": "Contact Dermatitis",
        "sd": "Seborrheic Dermatitis",
        "seborrhoeic dermatitis": "Seborrheic Dermatitis",
        "seborrhoeic keratosis": "Seborrheic Keratosis",
        "naevus": "Melanocytic Nevus",
        "nv": "Melanocytic Nevus",
        "nevus": "Melanocytic Nevus",
        "mole": "Melanocytic Nevus",
        "benign nevus": "Melanocytic Nevus",
        "malignant melanoma": "Melanoma",
        "bcc": "Basal Cell Carcinoma",
        "scc": "Squamous Cell Carcinoma",
        "ak": "Actinic Keratosis",
        "akiec": "Actinic Keratoses and Intraepithelial Carcinoma",
        "bkl": "Benign Keratosis-like Lesion",
        "vasc": "Vascular Lesion",
        "df": "Dermatofibroma",
        "sek": "Seborrheic Keratosis",
        "mel": "Melanoma",
        "nev": "Melanocytic Nevus",
        "ack": "Actinic Keratosis",
        "ringworm": "Tinea Corporis",
        "tinea": "Tinea Corporis",
        "fungal infection": "Tinea Corporis",
    }
    return extra.get(normalized)


def disease_spec(name: str | None) -> DiseaseSpec | None:
    canonical = canonical_disease(name)
    if canonical is None:
        return None
    return _SPEC_BY_NAME.get(canonical)


def detect_disease_in_text(text: str | None) -> str | None:
    """Find the first canonical disease mentioned in *text* (longest match wins)."""
    if not text:
        return None
    haystack = _norm(text)
    for phrase, canonical in _MATCH_PHRASES:
        if len(phrase) < 3:
            continue
        # Word-boundary match for latin phrases; substring for Arabic.
        if phrase.isascii():
            if re.search(rf"(?<![a-z0-9]){re.escape(phrase)}(?![a-z0-9])", haystack):
                return canonical
        elif phrase in haystack:
            return canonical
    return None


def disease_keywords() -> list[str]:
    terms: list[str] = []
    for spec in DISEASES:
        terms.extend(spec.match_terms)
    return sorted({term for term in terms if term})


def specialty_for_disease(name: str | None, default: str = "Dermatology") -> str:
    spec = disease_spec(name)
    return spec.specialty if spec else default


def urgency_for_disease(name: str | None, default: str = "Routine") -> str:
    spec = disease_spec(name)
    return spec.urgency if spec else default


def emergency_warnings_for_disease(name: str | None) -> list[str]:
    spec = disease_spec(name)
    extras = list(spec.emergency_warnings) if spec else []
    return extras


def canonicalize_classifier_label(label: str | None) -> str | None:
    if not label:
        return None
    normalized = _norm(label)
    mapped = CLASSIFIER_LABEL_MAP.get(normalized)
    if mapped:
        return mapped
    return canonical_disease(label)
