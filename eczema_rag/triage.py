"""Triage Agent: structured clarifying questions + red-flag rules as plain code.

The LLM (when configured upstream) only phrases questions in the user's language
and parses answers. The urgency decision itself is made by deterministic rules
in this module; LLM opinion never overrides a red flag. Red flags are code, not
model opinion.

Urgency levels (per the Derma Assistant plans): Routine / Soon / Urgent.
Clinical rules are draft scaffolding pending review by a qualified
dermatologist; they are safety escalations, not diagnosis.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .diseases import (
    URGENCY_ORDER,
    canonical_disease,
    detect_disease_in_text,
    disease_spec,
    urgency_for_disease,
)

URGENCY_ROUTINE = "Routine"
URGENCY_SOON = "Soon"
URGENCY_URGENT = "Urgent"

# Structured clarifying questions (symptom intake). An LLM may rephrase these in
# the user's language (Arabic or English); it does not choose the urgency.
TRIAGE_QUESTIONS = [
    "How long have you had the symptoms or skin change?",
    "Is it itchy or painful, and how bad is it?",
    "Is it spreading, or has it spread to other body areas?",
    "Have the shape, size, colour, or surface of the lesion changed?",
    "Do you have fever, chills, or feel unwell?",
    "Does the lesion bleed, ooze, crust, or fail to heal?",
    "Which medicines or treatments are you currently using, including anything applied to the skin?",
    "Do you have any allergies (medicines, plants, cosmetics, detergents, metals, foods)?",
    "Is there any swelling, warmth, pus, or spreading redness around the area?",
    "Has anyone close to you (family member, partner, school/work contact) had a similar condition?",
]

# Arabic rendering of the same questions (structured; an LLM may re-phrase).
TRIAGE_QUESTIONS_AR = [
    "منذ متى بدأت الأعراض أو التغيّر على الجلد؟",
    "هل توجد حكة أو ألم، وما شدتها؟",
    "هل الحالة تنتشر أو انتشرت إلى مناطق أخرى؟",
    "هل تغيّر شكل الآفة أو حجمها أو لونها أو سطحها؟",
    "هل لديك حمى أو قشعريرة أو شعور بالمرض؟",
    "هل تنزف الآفة أو تفرز سوائل أو تتقشر أو لا تلتئم؟",
    "ما الأدوية أو العلاجات التي تستخدمها حالياً، بما فيها العلاجات الموضعية؟",
    "هل لديك حساسية (أدوية، نباتات، مستحضرات، منظفات، معادن، أطعمة)؟",
    "هل توجد تورم أو دفء أو قيح أو احمرار متزايد حول المنطقة؟",
    "هل يعاني أحد أفراد العائلة أو المخالطين من حالة مشابهة؟",
]

# Keyword scans applied to free-text symptoms + answers. Conservative: presence
# of a keyword escalates urgency; it never lowers it.
FEVER_TERMS = ("fever", "chills", "febrile", "high temperature", "حمى", "حرارة", "قشعريرة", "سخونة")
BLEEDING_TERMS = ("bleed", "bleeding", "blood", "bled", "نزيف", "ينزف", "دم", "نزف")
PAIN_TERMS = ("pain", "painful", "hurt", "hurts", "tender", "sore", "ألم", "يؤلم", "مؤلم", "أليم", "وجع")
SPREAD_TERMS = ("spread", "spreading", "spreads", "expanding", "worsening", "انتشار", "ينتشر", "يمتد", "تزايد", "أسوأ", "تفاقم")
CHANGE_TERMS = (
    "changing", "changed", "change in shape", "change in color", "change in colour",
    "color change", "colour change", "shape change", "size change", "growing",
    "growth", "evolving", "new pigmented", "asymmetry", "irregular border",
    "تغيّر", "تغير", "نمو", "يكبر", "لون", "شكل", "حجم", "غير منتظم",
)
INFECTION_TERMS = ("pus", "ooze", "oozing", "purulent", "infected infection", "infection", "spreading redness", "warmth", "abscess", "قيح", "صديد", "عدوى", "التهاب", "دفء")
NON_HEALING_TERMS = ("non-healing", "not healing", "won't heal", "wont heal", "does not heal", "sore that does not heal", "لا يلتئم", "لا تلتئم", "لم يلتئم", "لم تلتئم")
SWELLING_TERMS = ("swelling", "swollen", "lymph node", "gland", "edema", "oedema", "تورم", "انتفاخ", "غدة", "عقدة")
EYE_TERMS = ("eye", "eyelid", "vision", "orbital", "عين", "جفن", "رؤية", "بصر")
BREATHING_TERMS = ("breathing difficulty", "shortness of breath", "can't breathe", "cannot breathe", "throat swelling", "anaphylaxis", "ضيق تنفس", "صعوبة تنفس", "تورم الحلق", "حساسية شديدة")
WIDESPREAD_TERMS = ("widespread", "all over", "entire body", "large area", "covering large", "شامل", "منتشر بالكامل", "مساحة كبيرة", "جسم كامل")

# Lesion-level diseases where change/bleeding/growth has extra weight.
PIGMENTED_OR_CANCER_HINTS = (
    "melanoma", "melanocytic nevus", "mole", "pigmented", "basal cell",
    "squamous cell", "actinic keratosis", "skin cancer", "carcinoma",
    "keratosis", "seborrheic keratosis", "benign keratosis", "dermatofibroma",
    "vascular lesion", "شامة", "وحمة", "سرطان الجلد", "ميلانوما",
)


@dataclass(slots=True)
class TriageAnswers:
    duration: str = ""
    itch_or_pain: str = ""
    spread: str = ""
    changes_in_shape_or_color: str = ""
    fever: str = ""
    current_medications: str = ""
    allergies: str = ""
    bleeding: str = ""
    infection_signs: str = ""
    symptoms: str = ""

    def combined_text(self) -> str:
        parts = [
            self.duration, self.itch_or_pain, self.spread,
            self.changes_in_shape_or_color, self.fever,
            self.current_medications, self.allergies, self.bleeding,
            self.infection_signs, self.symptoms,
        ]
        return " ".join(part for part in parts if part)


@dataclass(slots=True)
class TriageResult:
    urgency: str
    reasons: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)
    suspected_disease: str | None = None
    specialty: str = "Dermatology"
    questions: list[str] = field(default_factory=list)
    symptom_summary: dict[str, str] = field(default_factory=dict)
    disclaimer: str = (
        "Automated triage only; not a diagnosis. Urgent red flags require "
        "prompt medical review. Confirm anything consequential with a qualified clinician."
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "urgency": self.urgency,
            "reasons": list(self.reasons),
            "red_flags": list(self.red_flags),
            "suspected_disease": self.suspected_disease,
            "specialty": self.specialty,
            "questions": list(self.questions),
            "symptom_summary": dict(self.symptom_summary),
            "disclaimer": self.disclaimer,
        }


NEGATION_PREFIX_RE = re.compile(
    r"(?:\b(?:no|not|never|without|denies|denied|negative\s+for|n't)\b|لا|لم|ليس|بدون)"
    r"(?:\s+\w+){0,3}\s*$"
)
CLAUSE_SPLIT_RE = re.compile(r"[.;!?\n,]|\bbut\b|\bhowever\b|لكن|ولكن")


def _contains(text: str, terms: tuple[str, ...]) -> bool:
    """Keyword match that ignores occurrences negated earlier in the clause."""
    if not text:
        return False
    lowered = text.casefold()
    clauses = CLAUSE_SPLIT_RE.split(lowered)
    for term in terms:
        needle = term.casefold().strip()
        if not needle:
            continue
        for clause in clauses:
            index = clause.find(needle)
            if index == -1:
                continue
            prefix_in_clause = clause[:index]
            if NEGATION_PREFIX_RE.search(prefix_in_clause):
                # The term occurrence itself is negated; check later occurrences.
                rest = clause[index + len(needle):]
                if needle in rest:
                    trailing_index = rest.find(needle)
                    absolute = index + len(needle) + trailing_index
                    if not NEGATION_PREFIX_RE.search(clause[:absolute]):
                        return True
                continue
            return True
    return False


def _affirmative(value: str) -> bool:
    lowered = value.strip().casefold()
    if not lowered:
        return False
    if lowered in {"n", "no", "none", "false", "0", "never", "not", "without", "لا", "لم", "ليس", "بدون"}:
        return False
    if re.match(r"\s*(?:no|not|never|without|denies|denied|n't)\b", lowered):
        return False
    if lowered.startswith(("لا ", "لم ", "ليس ", "بدون ")) or lowered in {"لا", "لم", "ليس", "بدون"}:
        return False
    return True


def symptom_summary(answers: TriageAnswers, symptoms: str = "") -> dict[str, str]:
    """Shape the Care Summary symptom section (plan section 5)."""
    combined = " ".join([symptoms, answers.combined_text()]).strip()
    return {
        "duration": answers.duration or "Not specified",
        "itch_or_pain": answers.itch_or_pain or ("Mentioned in symptoms" if _contains(combined, PAIN_TERMS + ("itch", "itchy", "حكة")) else "Not specified"),
        "spread": answers.spread or ("Spreading mentioned" if _contains(combined, SPREAD_TERMS) else "Not specified"),
        "changes_in_shape_or_color": answers.changes_in_shape_or_color or ("Change mentioned" if _contains(combined, CHANGE_TERMS) else "Not specified"),
        "fever": answers.fever or ("Fever mentioned" if _contains(combined, FEVER_TERMS) else "Not specified"),
        "allergies": answers.allergies or "Not specified",
        "current_medications": answers.current_medications or "Not specified",
        "bleeding": answers.bleeding or ("Bleeding mentioned" if _contains(combined, BLEEDING_TERMS) else "Not specified"),
    }


def evaluate_triage(
    answers: TriageAnswers | None = None,
    symptoms: str = "",
    disease_hint: str | None = None,
    vision_top3: list[dict[str, Any]] | None = None,
    language: str = "en",
) -> TriageResult:
    """Deterministic urgency classification.

    Urgency starts at the per-disease baseline (Routine / Soon / Urgent) and is
    raised - never lowered - by red-flag rules. Any rule match forces at least
    the rule's urgency regardless of model confidence.
    """
    answers = answers or TriageAnswers()
    combined = " ".join([symptoms, answers.combined_text()]).strip()
    lowered = combined.casefold()

    suspected = canonical_disease(disease_hint) if disease_hint else None
    if suspected is None:
        suspected = detect_disease_in_text(combined)
    if suspected is None and vision_top3:
        for item in vision_top3:
            label = item.get("canonical_disease") or item.get("label") or item.get("name") or ""
            suspected = canonical_disease(str(label))
            if suspected:
                break

    spec = disease_spec(suspected)
    specialty = spec.specialty if spec else "Dermatology"

    urgency = URGENCY_ROUTINE
    if spec:
        urgency = spec.urgency if spec.urgency in URGENCY_ORDER else URGENCY_ROUTINE
    reasons: list[str] = []
    red_flags: list[str] = []

    def raise_to(level: str, reason: str, flag: str | None = None) -> None:
        nonlocal urgency
        if URGENCY_ORDER[level] > URGENCY_ORDER[urgency]:
            urgency = level
        if reason not in reasons:
            reasons.append(reason)
        if flag and flag not in red_flags:
            red_flags.append(flag)

    # ---------------- Red-flag rules (plain code; never LLM-only) ----------------
    has_fever = _contains(combined, FEVER_TERMS) or _affirmative(answers.fever)
    has_bleeding = _contains(combined, BLEEDING_TERMS) or _affirmative(answers.bleeding)
    has_spread = _contains(combined, SPREAD_TERMS) or _affirmative(answers.spread)
    has_change = _contains(combined, CHANGE_TERMS) or _affirmative(answers.changes_in_shape_or_color)
    has_pain = _contains(combined, PAIN_TERMS) or _contains(answers.itch_or_pain, PAIN_TERMS)
    has_infection = _contains(combined, INFECTION_TERMS) or _affirmative(answers.infection_signs)
    has_swelling = _contains(combined, SWELLING_TERMS)
    has_non_healing = _contains(combined, NON_HEALING_TERMS)
    has_widespread = _contains(combined, WIDESPREAD_TERMS)
    has_eye = _contains(combined, EYE_TERMS)
    has_breathing = _contains(combined, BREATHING_TERMS)

    if has_breathing or _contains(combined, ("anaphylaxis", "throat swelling", "تورم الحلق")):
        raise_to(URGENCY_URGENT, "Breathing difficulty or throat swelling can be an emergency.", "breathing difficulty / throat swelling")

    if has_bleeding and _contains(combined, ("not stop", "won't stop", "wont stop", "heavy bleeding", "لا يتوقف", "نزيف حاد")):
        raise_to(URGENCY_URGENT, "Bleeding that does not stop needs immediate help.", "bleeding that does not stop")

    if has_fever and (has_spread or has_infection or has_widespread or has_pain):
        raise_to(URGENCY_URGENT, "Fever with a spreading, painful, or infected skin lesion.", "fever with spreading/infected rash")
    elif has_fever and _contains(combined, ("rash", "lesion", "skin", "eruption", "طفح", "جلد", "آفة")):
        raise_to(URGENCY_URGENT, "Fever accompanying a skin change.", "fever with skin change")
    elif has_fever:
        raise_to(URGENCY_SOON, "Fever reported; check for systemic or infected causes.", "fever")

    if has_spread and has_infection:
        raise_to(URGENCY_URGENT, "Spreading redness or infection signs around a lesion.", "spreading infection")
    elif has_infection and has_pain:
        raise_to(URGENCY_URGENT, "Pain with pus, oozing, warmth, or infection signs.", "painful infected lesion")
    elif has_infection:
        raise_to(URGENCY_SOON, "Possible infection signs (pus, oozing, warmth, spreading redness).", "infection signs")

    if has_bleeding and has_change:
        raise_to(URGENCY_URGENT, "A changing lesion that bleeds.", "changing + bleeding lesion")
    elif has_bleeding:
        raise_to(URGENCY_SOON, "Bleeding lesion needs checking.", "bleeding lesion")
    elif has_bleeding and _contains(combined, PIGMENTED_OR_CANCER_HINTS):
        raise_to(URGENCY_URGENT, "Bleeding in a pigmented or possibly cancerous lesion.", "bleeding pigmented lesion")

    if has_change and _contains(combined, PIGMENTED_OR_CANCER_HINTS + ("pigment", "colour", "color", "shape", "size", "لون", "شكل", "حجم")):
        raise_to(URGENCY_URGENT, "Changing pigmented or possibly cancerous lesion (ABCDE-style red flag).", "changing pigmented lesion")
    elif has_change:
        raise_to(URGENCY_SOON, "Lesion changing in shape, size, or colour.", "lesion change")

    if _contains(combined, ("new pigmented lesion", "new mole", "شامة جديدة", "وحمة جديدة")) and has_change:
        raise_to(URGENCY_URGENT, "New pigmented lesion that is changing.", "new changing pigmented lesion")

    if _contains(combined, ("rapidly growing", "rapid growth", "growing fast", "يكبر بسرعة", "نمو سريع")) or (has_change and _contains(combined, ("grow", "growing", "growth", "يكبر", "نمو"))):
        raise_to(URGENCY_URGENT, "Rapidly growing lesion.", "rapidly growing lesion")

    if has_non_healing:
        raise_to(URGENCY_SOON, "A sore or lesion that does not heal.", "non-healing lesion")
        if has_bleeding or has_change or has_pain or _contains(combined, PIGMENTED_OR_CANCER_HINTS):
            raise_to(URGENCY_URGENT, "A non-healing lesion with additional red flags.", "non-healing + other red flags")

    if has_swelling and (has_infection or has_fever or has_pain):
        raise_to(URGENCY_URGENT, "Swelling with infection, fever, or pain.", "swelling + infection/fever/pain")
    elif _contains(combined, ("lymph node", "gland", "غدة", "عقدة")) and has_swelling:
        raise_to(URGENCY_SOON, "Possible lymph-node swelling.", "lymph node swelling")

    if has_eye and (has_infection or has_swelling or _contains(combined, ("pain", "vision", "ألم", "رؤية"))):
        raise_to(URGENCY_URGENT, "Eye or periorbital involvement.", "eye involvement")

    if has_widespread and (has_infection or has_fever or has_pain):
        raise_to(URGENCY_URGENT, "Widespread rash with infection, fever, or pain.", "widespread rash + systemic signs")
    elif has_widespread:
        raise_to(URGENCY_SOON, "Rash covering a large area.", "widespread rash")

    # Condition-specific baselines are already applied via *spec.urgency*.
    if spec and spec.urgency == URGENCY_URGENT:
        raise_to(URGENCY_URGENT, f"{spec.name} carries an Urgent baseline pending dermatologist review.", f"{spec.name.lower()} urgent baseline")
    elif spec and spec.urgency == URGENCY_SOON:
        raise_to(URGENCY_SOON, f"{spec.name} carries a Soon baseline pending dermatologist review.", f"{spec.name.lower()} soon baseline")

    if not reasons:
        reasons.append(f"No red-flag rules triggered; baseline urgency for {suspected or 'unspecified condition'} is {urgency}.")

    questions = TRIAGE_QUESTIONS_AR if language == "ar" else TRIAGE_QUESTIONS
    return TriageResult(
        urgency=urgency,
        reasons=reasons,
        red_flags=red_flags,
        suspected_disease=suspected,
        specialty=specialty,
        questions=questions,
        symptom_summary=symptom_summary(answers, symptoms),
    )


def triage(answers: TriageAnswers | None = None, symptoms: str = "", disease_hint: str | None = None, language: str = "en") -> TriageResult:
    """Convenience wrapper mirroring the plan's ``triage.py`` deliverable."""
    return evaluate_triage(answers=answers, symptoms=symptoms, disease_hint=disease_hint, language=language)


RED_FLAG_RULES_DOC = """
Red-flag rules (code, not LLM opinion); any match raises urgency, never lowers it:
1. Breathing difficulty or throat swelling -> Urgent.
2. Bleeding that does not stop -> Urgent.
3. Fever + spreading/infected/painful skin lesion (or any fever with a skin change) -> Urgent; fever alone -> Soon.
4. Spreading redness / pus / warmth / infection signs; pain + infection signs -> Urgent; infection signs alone -> Soon.
5. Changing + bleeding lesion -> Urgent; changing pigmented/possibly cancerous lesion (ABCDE) -> Urgent; change alone -> Soon.
6. New pigmented lesion + change -> Urgent; rapidly growing lesion -> Urgent.
7. Non-healing sore -> Soon; non-healing + other red flags -> Urgent.
8. Swelling + infection/fever/pain -> Urgent; lymph-node swelling -> Soon.
9. Eye / periorbital involvement -> Urgent.
10. Widespread rash + systemic signs -> Urgent; widespread rash alone -> Soon.
11. Per-disease baseline (Routine / Soon / Urgent) from config/diseases.json; Urgent baselines force Urgent.
"""
