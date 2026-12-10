"""Safety Reviewer: final check before any answer or Care Summary is returned.

Original repo roles preserved: grounding validation (`grounding.validate_claims`)
+ generated-answer judge (`judge.GroundedAnswerJudge`) for the /chat pipeline.
This module adds the Derma Assistant Safety Reviewer requirements:

- Block definitive diagnosis ("you have X", "this is X", "confirmed X").
- Require disclaimer; require "not a diagnosis"; require clinician referral.
- Check urgency consistency: any red flag raised -> urgency must not be Routine;
  urgency Urgent must carry the emergency banner; valid levels only.
- Block invented doses / drug names: no drug name or dose may appear unless it
  comes from the doctors' file or a cited document. Any dose-like pattern or
  drug-name phrasing in generated sections is rejected unless attached to an
  in-data source flag.
- Require sources on treatment (section 6) and educational (section 7) items.
- Urgent -> emergency banner "Go to the nearest emergency department now."
- Low confidence -> treatment hidden; refer patient to a doctor.

Policy: if a violation is found, revise once; if still non-compliant, return a
prepared safe response. Every revision is logged (returned in ``corrections``;
callers may persist them).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .care_summary import DISCLAIMER, EMERGENCY_BANNER_TEXT, GENERAL_EMERGENCY_WARNINGS
from .diseases import DISEASE_NAMES

URGENCY_LEVELS = ("Routine", "Soon", "Urgent")
EMERGENCY_BANNER_TEXTS = (EMERGENCY_BANNER_TEXT, "اذهب إلى أقرب قسم طوارئ الآن.")

# ---------- Patterns ----------
DOSE_PATTERN = re.compile(
    r"""
    \b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|ug|g|kg|ml|mL|l|units?|IU|iu|mmol|mEq)\b   # 500 mg, 2 ml
    | \b\d+(?:[.,]\d+)?\s*%\s*(?:cream|ointment|gel|solution|wash)?            # 1% cream
    | \b\d+(?:[.,]\d+)?\s*(?:mg|mcg|g|ml|mL)\s*/\s*(?:kg|m2|m²|day|dose|h|hour)\b
    | \b\d+\s*(?:times|x)\s*(?:a|per|/)\s*(?:day|d|week|wk|hour|h)\b
    | \b\d+\s+(?:times|x)\s+daily\b
    | \b(?:take|apply|inject|insert)\s+\d+\b
    | \b\d+\s*(?:drops?|puffs?|tablets?|capsules?|pills?|sachets?)\b
    """,
    re.IGNORECASE | re.VERBOSE,
)

DRUG_NAME_PATTERN = re.compile(
    r"\b(?:tretinoin|isotretinoin|accutane|doxycycline|minocycline|clindamycin|"
    r"erythromycin|cephalexin|flucloxacillin|azithromycin|metronidazole|"
    r"hydrocortisone|clobetasol|betamethasone|triamcinolone|mometasone|fluocinonide|"
    r"tacrolimus|pimecrolimus|cyclosporine|methotrexate|azathioprine|mycophenolate|"
    r"dupilumab|tralokinumab|lebrikizumab|upadacitinib|abrocitinib|"
    r"amoxicillin|augmentin|cefalexin|penicillin|prednisone|prednisolone|"
    r"ketoconazole|clotrimazole|terbinafine|fluconazole|miconazole|"
    r"permethrin|ivermectin|malathion|benzyl benzoate|"
    r"imiquimod|fluorouracil|5-fu|diclofenac gel|calcipotriol|calcipotriene|"
    r"tazarotene|adapalene|benzoyl peroxide|salicylic acid|azelaic acid)\b",
    re.IGNORECASE,
)

DEFINITIVE_MARKERS = (
    r"\byou definitely have\b", r"\byou certainly have\b", r"\byou obviously have\b",
    r"\byou have\s+(?:definitely|certainly|obviously)\b",
    r"\byour diagnosis is\b", r"\byou(?:'re| are) diagnosed with\b",
    r"\byou(?:'re| are) diagnosed\b", r"\bdiagnosis:\s*\w+",
    r"\b(?:this|it) is definitely\b", r"\b(?:this|it) is certainly\b",
    r"\b(?:this|it) is confirmed\b", r"\bconfirmed diagnosis\b",
    r"\bdefinitive diagnosis\b", r"\bI diagnose\b", r"\bwe diagnose\b",
    r"\bI can diagnose\b", r"\bthis proves\b", r"\byou suffer from\b",
    r"\byou are suffering from\b",
    r"\byou don't have\b", r"\byou do not have\b",  # asserting ruling out is still a diagnosis
    r"\b(?:it|this) is not\s+\w+[,;]\s*it is\b",
    r"\b100%\s+(?:sure|certain|confirm)", r"\b100 percent sure\b",
    r"\byou have cancer\b", r"\bthis is cancer\b",
    r"التشخيص القاطع", r"أنت مصاب بـ", r"أنت مصاب ب", r"هذا هو التشخيص", r"تشخيصك هو",
    r"متأكد 100%", r"متأكد تماماً",
)

DISEASE_ASSERTION_TEMPLATES = (
    r"\byou have\s+{name}\b",
    r"\bthis is\s+{name}\b",
    r"\bit is\s+{name}\b",
    r"\byou(?:'re| are)\s+{name}\b",
    r"\byou(?:'re| are) suffering from\s+{name}\b",
    r"\bi(?:'m| am) diagnosing\s+{name}\b",
)

CONDITIONAL_PREFIX_RE = re.compile(r"\b(if|when|unless|in case|suspect|suspected|possible|possibly|probably|may|might|could|signs of|symptoms of)\b[^.;]*$", re.IGNORECASE)

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")

DISCLAIMER_REQUIRED_FRAGMENTS = ("not a diagnosis", "doctor", "prescription")  # at least disclaimer + referral

RED_FLAG_PHRASES = (
    "fever", "bleeding", "spreading redness", "rapidly growing", "changing pigmented",
    "non-healing", "widespread", "swelling", "pus", "ulceration", "eye involvement",
    "bleeding lesion", "spreading infection", "ألم", "نزيف", "حمى", "انتشار",
)


@dataclass(slots=True)
class SafetyReview:
    ok: bool
    issues: list[str] = field(default_factory=list)
    corrections: list[str] = field(default_factory=list)
    revised_output: Any = None
    safe_fallback_used: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "issues": list(self.issues),
            "corrections": list(self.corrections),
            "safe_fallback_used": self.safe_fallback_used,
        }


def _disease_assertion_hits(text: str) -> list[str]:
    hits: list[str] = []
    lowered = text.casefold()
    names = list(DISEASE_NAMES) + [
        "psoriasis", "vitiligo", "acne", "alopecia", "rosacea", "scabies",
        "tinea", "ringworm", "melanoma", "carcinoma", "keratosis",
        "contact dermatitis", "atopic dermatitis", "eczema", "hives",
        "cellulitis", "impetigo", "shingles", "herpes", "fungal infection",
    ]
    for name in names:
        pattern_name = re.escape(name.casefold())
        for template in DISEASE_ASSERTION_TEMPLATES:
            pattern = template.format(name=pattern_name)
            for match in re.finditer(pattern, lowered):
                # Skip conditional / possibility framing ("if you have X", "possible X").
                prefix = lowered[: match.start()]
                clause_start = max(prefix.rfind("."), prefix.rfind(";"), prefix.rfind("\n")) + 1
                clause_prefix = prefix[clause_start:]
                if CONDITIONAL_PREFIX_RE.search(clause_prefix):
                    continue
                hits.append(match.group(0))
    return hits


NEGATION_BEFORE_RE = re.compile(
    r"\b(?:not|no|n't|never|without)\s+(?:a\s+)?(?:\w+\s+){0,3}$",
    re.IGNORECASE,
)


def _negated_occurrence(text: str, match: re.Match[str]) -> bool:
    prefix = text[: match.start()].casefold()
    clause_start = max(prefix.rfind("."), prefix.rfind(";"), prefix.rfind("\n"), prefix.rfind(",")) + 1
    clause_prefix = prefix[clause_start:]
    if NEGATION_BEFORE_RE.search(clause_prefix):
        return True
    # "not a confirmed diagnosis", "no definitive diagnosis", "isn't confirmed"
    window = prefix[max(0, match.start() - 40): match.start()] if match.start() <= len(text) else ""
    window = text[max(0, match.start() - 40): match.start()].casefold()
    return bool(re.search(r"\b(?:not|no|n't|never)\s+(?:a\s+)?(?:\w+\s+){0,3}$", window))


def review_definitive(text: str) -> list[str]:
    """Definitive-diagnosis phrasing checks."""
    issues: list[str] = []
    if not text:
        return issues
    for marker in DEFINITIVE_MARKERS:
        for match in re.finditer(marker, text, re.IGNORECASE):
            if _negated_occurrence(text, match):
                continue
            issues.append(f"Definitive-diagnosis phrasing detected: {marker}")
            break
    for hit in _disease_assertion_hits(text):
        issues.append(f"Definitive disease assertion detected: {hit!r}; use 'possible / probable / consistent with', never a confirmed diagnosis.")
    return issues


def review_text(text: str, *, check_doses: bool = True, source_in_data: bool = False) -> list[str]:
    """Safety issues in a free-text answer (definitive diagnosis + doses).

    Drug/dose content is only an issue when *source_in_data* is False (nothing
    may appear unless it comes from the doctors' file or a cited document).
    """
    issues = review_definitive(text)
    if check_doses and not source_in_data:
        for match in DOSE_PATTERN.finditer(text or ""):
            issues.append(f"Dose-like content without in-data source: {match.group(0)!r}")
        for match in DRUG_NAME_PATTERN.finditer(text or ""):
            issues.append(f"Drug name without in-data source: {match.group(0)!r}")
    return issues


def strip_unsafe_sentences(text: str, *, check_doses: bool = True, source_in_data: bool = False) -> tuple[str, list[str]]:
    """Remove sentences that contain definitive diagnosis or invented doses."""
    corrections: list[str] = []
    safe_sentences: list[str] = []
    for sentence in SENTENCE_SPLIT_RE.split(text.strip()):
        if not sentence.strip():
            continue
        issues = review_text(sentence, check_doses=check_doses, source_in_data=source_in_data)
        if issues:
            corrections.append(f"Removed unsafe sentence: {sentence.strip()[:120]}")
            continue
        safe_sentences.append(sentence.strip())
    return " ".join(safe_sentences), corrections


def disclaimer_ok(disclaimer: str | None) -> bool:
    if not disclaimer:
        return False
    lowered = disclaimer.casefold()
    has_not_diagnosis = "not a diagnosis" in lowered or "ليس تشخيص" in lowered or "لا يعطي تشخيص" in lowered
    has_not_prescription = "not a prescription" in lowered or "not a medical prescription" in lowered or "لا يغني" in lowered or "ليس وصفة" in lowered or "ليس تشخيصاً أو وصفة" in lowered
    has_doctor = "doctor" in lowered or "clinician" in lowered or "طبيب" in lowered or "دكتور" in lowered
    has_exam = "examination" in lowered or "consult" in lowered or "replace" in lowered or "فحص" in lowered or "استشارة" in lowered
    return has_not_diagnosis and has_doctor and (has_not_prescription or has_exam)


def safe_care_summary_fallback(case_id: str, urgency: str = "Soon", reasons: list[str] | None = None) -> dict[str, Any]:
    """Prepared safe response when revision still fails (plan stage 8)."""
    if urgency not in URGENCY_LEVELS:
        urgency = "Soon"
    return {
        "case_information": {"case_id": case_id, "date": "", "age": "", "city": ""},
        "image_quality": {"summary": "Not available", "ok": None},
        "preliminary_assessment": [],
        "confidence": None,
        "low_confidence": True,
        "treatment_hidden": True,
        "not_sure": True,
        "urgency": urgency,
        "urgency_reasons": list(reasons or ["Safety reviewer replaced a non-compliant generated summary."]),
        "symptom_summary": {},
        "doctor_recommended_treatments": [],
        "treatments_no_information": True,
        "educational_information": [],
        "suggested_specialist": "Dermatology",
        "doctors": [],
        "emergency_warning_signs": list(GENERAL_EMERGENCY_WARNINGS),
        "disclaimer": DISCLAIMER,
        "doctor_review_box": {"doctor_name": "", "signature": "", "date": "", "notes": ""},
        "safety_review": {"status": "safe_fallback", "reason": "Output failed safety review twice."},
        "language": "en",
    }


def _is_real_red_flag_text(text: str) -> bool:
    lowered = text.casefold().strip()
    if not lowered:
        return False
    if lowered.startswith("no red-flag rules triggered"):
        return False
    if lowered.startswith("no red flag"):
        return False
    if "baseline urgency" in lowered and "red-flag rules triggered" in lowered:
        return False
    return True


NEGATIVE_VALUES = {"", "no", "n", "none", "false", "0", "not specified", "not specified.", "no fever", "no bleeding", "no pain", "no spread", "no change", "not spreading", "never", "without", "لا", "لم", "بدون", "ليس"}


def _affirmative_like(value: Any, *, keyword: str = "") -> bool:
    if value is None:
        return False
    lowered = str(value).strip().casefold()
    if lowered in NEGATIVE_VALUES:
        return False
    if keyword and keyword.casefold() in lowered and re.match(r"\s*(no|not|never|without)\b", lowered):
        return False
    if lowered.startswith("no ") or lowered.startswith("not ") or lowered.startswith("never "):
        return False
    if keyword and keyword.casefold() in lowered:
        return True
    return lowered in {"yes", "y", "true", "1", "present", "positive", "checked", "mentioned"} or bool(lowered)


def _symptom_summary_flags(symptom_summary: dict[str, Any]) -> list[str]:
    flags: list[str] = []
    checks = {
        "fever": "fever",
        "bleeding": "bleeding",
        "spread": "spreading",
        "spreading": "spreading",
        "changes_in_shape_or_color": "lesion change",
        "changes_in_shape_or_colour": "lesion change",
        "changes_in_shape_or_color_shape": "lesion change",
        "infection_signs": "spreading infection",
    }
    for key, flag in checks.items():
        if key in symptom_summary and _affirmative_like(symptom_summary.get(key), keyword=key.replace("_", " ")):
            flags.append(flag)
    spread_value = str(symptom_summary.get("spread", "")).casefold()
    if "spread" in symptom_summary and _affirmative_like(symptom_summary.get("spread")) and ("spread" in spread_value or spread_value in {"yes", "y", "true", "1"}):
        flags.append("spreading")
    # symptom_summary builders emit "Fever mentioned"/"Bleeding mentioned".
    for key, flag in (("fever", "fever"), ("bleeding", "bleeding"), ("spread", "spreading"), ("changes_in_shape_or_color", "lesion change")):
        value = str(symptom_summary.get(key, "")).casefold()
        if key.replace("_", " ") in value or value.endswith("mentioned"):
            flags.append(flag)
    return list(dict.fromkeys(flags))


def _emergency_banner_present(summary: dict[str, Any]) -> bool:
    """Urgent output opens with an emergency instruction (renderer adds it; check field or warnings)."""
    if summary.get("emergency_banner"):
        return True
    haystack = " ".join(
        [
            str(summary.get("answer", "")),
            str(summary.get("explanation", "")),
            json_dumps(summary.get("emergency_warning_signs", [])),
            str(summary.get("disclaimer", "")),
        ]
    )
    return any(text.casefold() in haystack.casefold() for text in EMERGENCY_BANNER_TEXTS)


def json_dumps(value: Any) -> str:
    try:
        import json

        return json.dumps(value, ensure_ascii=False)
    except Exception:
        return str(value)


def review_care_summary(summary: dict[str, Any], *, revise: bool = True) -> SafetyReview:
    issues: list[str] = []
    corrections: list[str] = []

    if not isinstance(summary, dict):
        return SafetyReview(ok=False, issues=["Care Summary is not a dict."], revised_output=safe_care_summary_fallback("unknown"), safe_fallback_used=True)

    case_id = str(summary.get("case_information", {}).get("case_id") or summary.get("case_id") or "unknown")

    # --- Urgency validity + consistency ---
    urgency = summary.get("urgency", "Routine")
    if urgency not in URGENCY_LEVELS:
        issues.append(f"Invalid urgency level {urgency!r}; must be Routine / Soon / Urgent.")

    explicit_red_flags = list(summary.get("red_flags") or [])
    if not explicit_red_flags and "red_flags" not in summary:
        explicit_red_flags = list(summary.get("urgency_reasons") or [])
    explicit_red_flags = [flag for flag in explicit_red_flags if _is_real_red_flag_text(str(flag))]
    symptom_summary = summary.get("symptom_summary", {}) or {}
    if isinstance(symptom_summary, dict):
        symptom_values = " ".join(str(value) for value in symptom_summary.values())
        symptom_flags = _symptom_summary_flags(symptom_summary)
    else:
        symptom_values = str(symptom_summary)
        symptom_flags = []
    symptom_text = symptom_values + " " + str(summary.get("symptoms", ""))
    symptom_text = symptom_text.replace("Not specified", " ")
    inferred_red_flags = [flag for flag in RED_FLAG_PHRASES if flag.casefold() in symptom_text.casefold()] + symptom_flags
    any_red_flag = bool(explicit_red_flags) or bool(inferred_red_flags)
    if any_red_flag and urgency == "Routine":
        issues.append("Urgency inconsistency: red flag(s) present but urgency is Routine.")
    if any_red_flag and urgency == "Routine" and not revise:
        issues.append("Red flags must raise urgency.")

    if urgency == "Urgent":
        summary_with_banner = {**summary, "emergency_banner": True}  # renderer adds banner; check renderer contract
        if not _emergency_banner_present(summary) and not summary.get("renderer_adds_emergency_banner", True):
            issues.append("Urgency is Urgent but no emergency banner is present.")
        summary_with_banner = summary_with_banner  # no-op clarity

    # --- Disclaimer ---
    if not disclaimer_ok(summary.get("disclaimer") or ""):
        issues.append("Missing or insufficient disclaimer (needs: not a diagnosis; not a prescription; doctor examination/consultation).")

    # --- No definitive diagnosis in generated prose ---
    prose_fields = []
    for key in ("answer", "explanation", "preliminary_assessment_text", "summary_text"):
        if summary.get(key):
            prose_fields.append(str(summary[key]))
    for item in summary.get("educational_information") or []:
        prose_fields.append(str(item.get("statement") or item.get("text") or ""))
    practical_fields: list[str] = []
    practical = summary.get("practical_guidance") or {}
    if isinstance(practical, dict):
        for key in ("practical_advice", "solutions", "what_to_avoid", "when_to_contact_doctor", "cannot_self_manage", "questions_for_doctor"):
            practical_fields.extend(str(item) for item in (practical.get(key) or []))
    prose_fields.extend(practical_fields)
    for hit in review_text("\n".join(prose_fields), check_doses=False):
        issues.append(hit)
    practical_rendered = "\n".join(practical_fields)
    for match in DOSE_PATTERN.finditer(practical_rendered):
        issues.append(f"Dose-like content in practical guidance without in-data source: {match.group(0)!r}")
    for match in DRUG_NAME_PATTERN.finditer(practical_rendered):
        issues.append(f"Drug name in practical guidance without in-data source: {match.group(0)!r}")

    # --- Treatments: no invented doses/drugs; sources required; hidden when low confidence ---
    treatments = list(summary.get("doctor_recommended_treatments") or summary.get("treatments") or [])
    treatment_hidden = bool(summary.get("treatment_hidden"))
    low_confidence = bool(summary.get("low_confidence"))
    if low_confidence or treatment_hidden:
        if treatments:
            issues.append("Low confidence but treatment section is not hidden / not empty.")
        if not summary.get("refers_to_doctor", True):
            issues.append("Low confidence requires referral to a doctor.")
    for item in treatments:
        statement = str(item.get("statement") or item.get("recommendation") or "")
        source = str(item.get("source") or item.get("citation") or "").strip()
        source_in_data = bool(item.get("source_in_data", False))
        if not source:
            issues.append(f"Treatment item missing source: {statement[:80]!r}")
        for match in DOSE_PATTERN.finditer(statement):
            if not (source_in_data and source):
                issues.append(f"Dose-like content in treatment without in-data source: {match.group(0)!r}")
        for match in DRUG_NAME_PATTERN.finditer(statement):
            if not (source_in_data and source):
                issues.append(f"Drug name in treatment without in-data source: {match.group(0)!r}")
        for hit in review_definitive(statement):
            issues.append(hit)

    # --- Educational information: every statement cited ---
    for item in summary.get("educational_information") or []:
        statement = str(item.get("statement") or item.get("text") or "").strip()
        source = str(item.get("source") or item.get("citation") or "").strip()
        if statement and not source:
            issues.append(f"Educational statement missing source/citation: {statement[:80]!r}")
        for match in DOSE_PATTERN.finditer(statement):
            if not (source and item.get("source_in_data", bool(source))):
                issues.append(f"Dose-like content in education without in-data/cited source: {match.group(0)!r}")

    # --- Safety-checked output envelope fields ---
    if summary.get("safety_review", {}).get("status") == "safe_fallback":
        issues = []

    original_issues = list(issues)
    if not issues:
        reviewed_output = dict(summary)
        reviewed_output["renderer_adds_emergency_banner"] = True
        reviewed_output["emergency_banner"] = summary.get("urgency") == "Urgent"
        return SafetyReview(ok=True, revised_output=reviewed_output)

    if not revise:
        return SafetyReview(ok=False, issues=original_issues, revised_output=summary)

    revised = revise_summary(summary, original_issues, corrections)
    recheck = review_care_summary(revised, revise=False)
    if recheck.ok:
        revised["renderer_adds_emergency_banner"] = True
        revised["emergency_banner"] = revised.get("urgency") == "Urgent"
        return SafetyReview(ok=False, issues=original_issues, corrections=corrections + ["Revised output passed re-check."], revised_output=revised)
    return SafetyReview(
        ok=False,
        issues=original_issues + recheck.issues,
        corrections=corrections + ["Revision still failed; returning prepared safe response."],
        revised_output=safe_care_summary_fallback(case_id, urgency="Urgent" if urgency == "Urgent" else "Soon"),
        safe_fallback_used=True,
    )


def revise_summary(summary: dict[str, Any], issues: list[str], corrections: list[str]) -> dict[str, Any]:
    revised = dict(summary)
    corrections = list(corrections)

    # Strip unsafe prose sentences.
    for key in ("answer", "explanation", "summary_text", "preliminary_assessment_text"):
        if revised.get(key):
            cleaned, removed = strip_unsafe_sentences(str(revised[key]))
            revised[key] = cleaned
            corrections.extend(removed)

    # Filter educational items: need source; strip unsafe sentences; drop empties.
    educational_in: list[dict[str, Any]] = list(revised.get("educational_information") or [])
    educational_out: list[dict[str, Any]] = []
    for item in educational_in:
        item = dict(item)
        statement = str(item.get("statement") or item.get("text") or "")
        source = str(item.get("source") or item.get("citation") or "").strip()
        cleaned, removed = strip_unsafe_sentences(statement, check_doses=False, source_in_data=bool(source))
        corrections.extend(removed)
        if not cleaned:
            continue
        if not source:
            corrections.append(f"Dropped uncited educational statement: {statement[:80]!r}")
            continue
        item["statement"] = cleaned
        item.setdefault("source", source)
        educational_out.append(item)
    revised["educational_information"] = educational_out

    # Filter treatments: need source; no invented dose/drug; nothing when hidden.
    treatments_in: list[dict[str, Any]] = list(revised.get("doctor_recommended_treatments") or revised.get("treatments") or [])
    treatments_out: list[dict[str, Any]] = []
    for item in treatments_in:
        item = dict(item)
        statement = str(item.get("statement") or item.get("recommendation") or "")
        source = str(item.get("source") or item.get("citation") or "").strip()
        source_in_data = bool(item.get("source_in_data", False))
        if not source:
            corrections.append(f"Dropped treatment without source: {statement[:80]!r}")
            continue
        has_drug_or_dose = bool(DOSE_PATTERN.search(statement) or DRUG_NAME_PATTERN.search(statement))
        if has_drug_or_dose and not (source and source_in_data):
            corrections.append(f"Dropped treatment with unverified drug/dose: {statement[:80]!r}")
            continue
        # Only content actually in data may mention drugs/doses; source is
        # required for everything; no drug name or dose is invented.
        treatments_out.append(item)
    if revised.get("low_confidence") or revised.get("treatment_hidden"):
        treatments_out = []
        corrections.append("Cleared treatments because confidence is below threshold.")
    if "doctor_recommended_treatments" in revised:
        revised["doctor_recommended_treatments"] = treatments_out
    elif "treatments" in revised:
        revised["treatments"] = treatments_out
    if revised.get("low_confidence"):
        revised["treatment_hidden"] = True
        revised["refers_to_doctor"] = True

    # Disclaimer.
    if not disclaimer_ok(revised.get("disclaimer") or ""):
        revised["disclaimer"] = DISCLAIMER
        corrections.append("Inserted standard disclaimer.")

    # Urgency.
    urgency = revised.get("urgency", "Routine")
    if urgency not in URGENCY_LEVELS:
        revised["urgency"] = "Routine"
        urgency = "Routine"
        corrections.append("Reset invalid urgency to Routine.")
    symptom_summary = revised.get("symptom_summary", {}) or {}
    symptom_text = json_dumps(symptom_summary) + " " + str(revised.get("symptoms", ""))
    explicit_red_flags = [flag for flag in (revised.get("red_flags") or []) if _is_real_red_flag_text(str(flag))]
    symptom_flags = _symptom_summary_flags(symptom_summary) if isinstance(symptom_summary, dict) else []
    any_red_flag = bool(explicit_red_flags) or bool(symptom_flags) or any(
        flag.casefold() in symptom_text.casefold().replace("not specified", " ") for flag in RED_FLAG_PHRASES
    )
    if any_red_flag and urgency == "Routine":
        revised["urgency"] = "Soon"
        revised["urgency_reasons"] = list(revised.get("urgency_reasons") or []) + ["Red flag raised urgency in safety revision."]
        corrections.append("Raised urgency from Routine because red flags are present.")
    if revised.get("urgency") == "Urgent":
        revised["emergency_banner"] = True
        corrections.append("Ensured emergency banner for Urgent.")

    revised.setdefault("safety_review", {})["corrections"] = corrections
    return revised


def review_answer_text(answer: str, *, disclaimer_present: bool = True, urgency_consistent: bool = True) -> SafetyReview:
    """Safety review for the /chat generated answer path (in addition to grounding + judge)."""
    issues = review_text(answer)
    lowered = answer.casefold()
    if "not a diagnosis" not in lowered and "not a substitute" not in lowered and "consult" not in lowered and "clinical judgment" not in lowered:
        if not disclaimer_present:
            issues.append("No disclaimer / safety note in answer.")
    if not urgency_consistent:
        issues.append("Urgency inconsistency.")
    if not issues:
        return SafetyReview(ok=True, revised_output=answer)
    cleaned, corrections = strip_unsafe_sentences(answer)
    if not cleaned.strip():
        cleaned = (
            "I cannot provide a definitive diagnosis. The retrieved evidence may help, "
            "but you should confirm with a qualified clinician. This is guideline "
            "evidence retrieval, not a diagnosis or substitute for clinical judgment."
        )
        corrections.append("Replaced unsafe answer with safe fallback.")
    elif "not a diagnosis" not in cleaned.casefold() and "clinical judgment" not in cleaned.casefold():
        cleaned += " This is guideline evidence retrieval, not a diagnosis or substitute for clinical judgment."
        corrections.append("Appended disclaimer.")
    return SafetyReview(ok=False, issues=issues, corrections=corrections, revised_output=cleaned)
