"""Question routing.

Originally eczema-only experts. Now expanded: per-disease experts for every
condition in ``config/diseases.json`` plus the original cross-cutting experts
(diagnosis/assessment, treatment, prevention, contact-dermatitis management,
etc. are subsumed by per-disease keys; original keys are preserved for
backwards compatibility). Routing is keyword-based soft scoring; retrieval
grounding is unchanged.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from .diseases import DISEASES, canonical_disease, detect_disease_in_text

# Original cross-cutting experts (kept for compatibility; eczema content seeds
# these keys, all skin diseases are covered by per-disease experts).
SECTION_EXPERTS = (
    "eczema_diagnosis_assessment",
    "contact_dermatitis_management",
    "eczema_treatment_topical_systemic",
    "eczema_prevention_flare_control",
)

DISEASE_EXPERTS = tuple(f"disease_{spec.slug.replace('-', '_')}" for spec in DISEASES)
DISEASE_EXPERT_BY_NAME = {
    spec.name: f"disease_{spec.slug.replace('-', '_')}" for spec in DISEASES
}

EXPERTS = SECTION_EXPERTS + DISEASE_EXPERTS

EXPERT_BY_DOC = {
    "nice_cg57_atopic_eczema_under_12": "eczema_diagnosis_assessment",
    "aad_ad_section1_diagnosis_2014": "eczema_diagnosis_assessment",
    "jtf_contact_dermatitis_2015": "contact_dermatitis_management",
    "bad_contact_dermatitis_2017": "contact_dermatitis_management",
    "aad_ad_section2_topical_2014": "eczema_treatment_topical_systemic",
    "aad_ad_section3_phototherapy_systemic_2014": "eczema_treatment_topical_systemic",
    "aad_ad_section4_flare_prevention_2014": "eczema_prevention_flare_control",
    # Per-disease source documents map to their per-disease expert when added.
}

SECTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "contact_dermatitis_management": (
        "contact dermatitis", "allergic contact", "irritant contact",
        "patch test", "patch testing", "allergy testing", "allergen",
        "sensitization", "eczema trigger", "التهاب الجلد التماسي", "اختبار حساسية",
    ),
    "eczema_diagnosis_assessment": (
        "eczema diagnosis", "atopic eczema", "diagnosis of eczema",
        "severity assessment", "eczema severity", "severity", "classify",
        "classification", "assess severity", "clinical history",
        "assess eczema", "diagnostic criteria", "quality of life",
        "clinical features",
    ),
    "eczema_treatment_topical_systemic": (
        "topical therapy", "topical treatment", "phototherapy",
        "systemic treatment", "systemic therapy", "treatment options",
        "moderate to severe", "therapy", "treatment", "علاج", "معالجة",
    ),
    "eczema_prevention_flare_control": (
        "flare prevention", "prevent flares", "preventing flares",
        "flare control", "flare trigger", "flare triggers", "eczema flare",
        "reduce flare", "maintenance therapy", "adjunctive therapy",
        "trigger factors", "prevention", "preventive", "maintenance",
    ),
}

DISEASE_KEYWORDS: dict[str, tuple[str, ...]] = {}
for _spec in DISEASES:
    _expert = DISEASE_EXPERT_BY_NAME[_spec.name]
    DISEASE_KEYWORDS[_expert] = tuple(term for term in _spec.match_terms if term)

EXPERT_KEYWORDS: dict[str, tuple[str, ...]] = {**SECTION_KEYWORDS, **DISEASE_KEYWORDS}

# Keep original comment style: keyword match routes to an expert; unmatched
# queries route across experts in priority order.
def normalize_question(question: str) -> str:
    return " ".join(question.lower().strip().split())


def _keyword_in_text(keyword: str, text: str) -> bool:
    needle = keyword.casefold().strip()
    if not needle:
        return False
    if needle.isascii():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", text))
    return needle in text


def expert_for_disease(disease: str | None) -> str | None:
    canonical = canonical_disease(disease) if disease else None
    if canonical:
        return DISEASE_EXPERT_BY_NAME.get(canonical)
    return None


def expert_for_doc(doc_id: str | None) -> str:
    if not doc_id:
        return "eczema_diagnosis_assessment"
    return EXPERT_BY_DOC.get(doc_id, "eczema_diagnosis_assessment")


def route_disease(question: str) -> str | None:
    """Return canonical disease name mentioned in *question*, if any."""
    return detect_disease_in_text(question)


def route_section(question: str) -> str | None:
    text = normalize_question(question)
    section_markers = {
        "diagnosis": ("diagnos", "symptom", "signs", "assessment", "criteria", "clinical history", "what is", "تشخيص", "أعراض"),
        "treatment": ("treat", "therapy", "management", "cure", "remedy", "medicine", "drug", "علاج", "دواء", "عقار"),
        "prevention": ("prevent", "avoid", "trigger", "flare prevention", "وقاية", "منع", "عوامل"),
        "causes": ("cause", "aetiology", "etiology", "why", "سبب", "أسباب"),
    }
    for section, markers in section_markers.items():
        if any(marker in text for marker in markers):
            return section
    return None


def route_question(question: str) -> list[str]:
    '''Return a list of experts to route the question to, based on the user query.'''
    text = normalize_question(question)
    scores = {expert: 0.0 for expert in EXPERTS}

    for expert_name, keywords in EXPERT_KEYWORDS.items():
        scores[expert_name] = sum(
            1.0 for keyword in keywords if _keyword_in_text(keyword, text)
        )

    ranked = [
        expert for expert, score in sorted(scores.items(), key=lambda x: (-x[1], EXPERTS.index(x[0])))
        if score > 0
    ]

    if not ranked:
        return list(EXPERTS[:2])

    return ranked[:2]


def route_question_with_scores(question: str) -> dict[str, float]:
    """Return a weight map for each expert (soft routing) based on the user query."""
    text = normalize_question(question)
    scores = {expert: 0.0 for expert in EXPERTS}

    for expert_name, keywords in EXPERT_KEYWORDS.items():
        score = 0.0
        for keyword in keywords:
            if _keyword_in_text(keyword, text):
                score += 1.0
        scores[expert_name] = round(score, 4)

    # The canonical disease match (longest-phrase aware) adds a boost to its
    # per-disease expert even when keyword scanning missed a synonym.
    disease = route_disease(question)
    if disease:
        expert = DISEASE_EXPERT_BY_NAME.get(disease)
        if expert:
            scores[expert] = scores.get(expert, 0.0) + 1.0

    total = sum(scores.values())
    if total == 0:
        return {expert: 1.0 / len(EXPERTS) for expert in EXPERTS}

    return {expert: round(scores[expert] / total, 4) for expert in EXPERTS}


def top_expert(question: str) -> str:
    scores = route_question_with_scores(question)
    return max(scores, key=scores.get)


def experts_for_docs(doc_ids: Iterable[str | None]) -> set[str]:
    return {expert_for_doc(doc_id) for doc_id in doc_ids if doc_id}
