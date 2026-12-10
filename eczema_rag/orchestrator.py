"""Orchestrator - Derma Assistant multi-agent pipeline.

Fixed order (Derma Assistant plan stage 7, "Version 1: plain Python functions
in a fixed order"), preserving the existing architecture:

    Triage -> Vision -> Knowledge -> Doctors -> Treatment -> Safety -> Care Summary

One shared ``CaseState`` moves between agents. Inputs: skin image (optional) +
symptoms + location. Outputs: top-3 possible conditions with confidence,
urgency, plain-language explanation, nearest relevant doctors, doctor-recorded
treatments, emergency warnings, disclaimer, printable Care Summary (PDF).

Rules:
- Never a definitive diagnosis; "possible/probable/consistent with", never
  "you have X confirmed".
- No invented drug names or doses; treatment only from doctors' data or cited
  documents.
- Confidence below threshold -> "Not sure, please see a doctor"; treatment
  hidden; referral to a doctor.
- Red-flag rules are code, not LLM opinion; any red flag raises urgency;
  Urgent -> emergency banner.
- Safety Reviewer checks everything; on violation revise once, then return a
  prepared safe response; corrections are logged.
- Version 2 routing (MDAgents-style): simple vs complex/urgent cases take
  different paths - complex runs extra evidence retrieval + safety revision;
  urgent surfaces emergency instructions. LangGraph can replace this after the
  fixed pipeline is proven.
"""
from __future__ import annotations

import os
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .care_summary import DISCLAIMER, EMERGENCY_BANNER_TEXT, GENERAL_EMERGENCY_WARNINGS, build_care_summary, render_care_summary_pdf
from .diseases import canonical_disease, disease_spec, emergency_warnings_for_disease, specialty_for_disease
from .doctor_finder import find_doctors
from .retriever import GuidelineRetriever, citation_for_hit
from .safety_reviewer import review_care_summary
from .treatment import recommend_treatments
from .triage import TriageAnswers, evaluate_triage
from .translation import practical_guidance_for
from .vision import CONFIDENCE_THRESHOLD, analyze_image

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CORE_DISCLAIMER = DISCLAIMER

NOT_SURE_MESSAGE = "Not sure, please see a doctor."

# Case store (ephemeral, in-memory; no images stored without explicit consent).
CASE_STORE: dict[str, dict[str, Any]] = {}


@dataclass(slots=True)
class CaseState:
    """One shared state passed between agents (original contract fields + Derma fields)."""

    case_id: str
    image_bytes: bytes | None = None            # transient; not persisted without consent
    image_quality: dict[str, Any] = field(default_factory=dict)
    symptoms: str = ""                          # free-text symptom description
    answers: TriageAnswers = field(default_factory=TriageAnswers)
    suspected_disease: str | None = None
    possible_conditions: list[dict[str, Any]] = field(default_factory=list)
    urgency: str = "Routine"                    # Routine / Soon / Urgent
    urgency_reasons: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)
    triage: dict[str, Any] = field(default_factory=dict)
    vision: dict[str, Any] = field(default_factory=dict)
    knowledge: list[dict[str, Any]] = field(default_factory=list)
    educational_information: list[dict[str, Any]] = field(default_factory=list)
    doctors: list[dict[str, Any]] = field(default_factory=list)
    suggested_specialist: str = "Dermatology"
    location: dict[str, Any] = field(default_factory=dict)   # latitude/longitude/city
    treatments: list[dict[str, Any]] = field(default_factory=list)
    treatments_no_information: bool = True
    safety: dict[str, Any] = field(default_factory=dict)
    emergency_warnings: list[str] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)
    followups: list[dict[str, Any]] = field(default_factory=list)
    routing: str = "short"                      # simple vs complex
    language: str = "en"
    case_information: dict[str, Any] = field(default_factory=dict)
    results: dict[str, Any] = field(default_factory=dict)


def _triage_answers_from(
    answers: TriageAnswers | dict[str, Any] | None,
    symptoms: str = "",
    symptom_fields: dict[str, Any] | None = None,
) -> TriageAnswers:
    if isinstance(answers, TriageAnswers):
        base = answers
    else:
        source = {**(answers or {}), **(symptom_fields or {})}
        base = TriageAnswers(
            duration=str(source.get("duration", "") or ""),
            itch_or_pain=str(source.get("itch_or_pain", "") or source.get("itch_or_pain", "") or source.get("pain_or_itch", "") or ""),
            spread=str(source.get("spread", "") or source.get("spreading", "") or ""),
            changes_in_shape_or_color=str(source.get("changes_in_shape_or_color", "") or source.get("changes_in_shape_or_colour", "") or source.get("changes", "") or ""),
            fever=str(source.get("fever", "") or ""),
            current_medications=str(source.get("current_medications", "") or source.get("medications", "") or ""),
            allergies=str(source.get("allergies", "") or source.get("allergy", "") or ""),
            bleeding=str(source.get("bleeding", "") or ""),
            infection_signs=str(source.get("infection_signs", "") or source.get("infection", "") or ""),
            symptoms=str(source.get("symptoms", symptoms) or ""),
        )
    if symptoms and not base.symptoms:
        base.symptoms = symptoms
    return base


def _knowledge_citations(hits: list[Any], max_items: int = 4) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for hit in hits:
        chunk = hit.chunk
        raw_chunk_text = chunk.text or ""
        body_text = raw_chunk_text
        # Strip the renderer-added "Section: ...\n\n" prefix for readability.
        if raw_chunk_text.startswith("Section:"):
            parts = raw_chunk_text.split("\n\n", 1)
            if len(parts) == 2 and parts[1].strip():
                body_text = parts[1]
            else:
                parts = raw_chunk_text.split("\n", 1)
                if len(parts) == 2 and parts[1].strip():
                    body_text = parts[1]
        text = " ".join(body_text.split())
        # Keep a short sourced excerpt; statements remain verbatim from source.
        excerpt = text[:450].strip()
        if len(text) > 450:
            excerpt = excerpt.rsplit(" ", 1)[0] + " …"
        source = citation_for_hit(hit)
        section = " > ".join(chunk.section_path or [])
        items.append(
            {
                "statement": excerpt,
                "source": source,
                "document": chunk.document_name,
                "section": section,
                "pdf_page_start": chunk.page_start,
                "pdf_page_end": chunk.page_end,
                "chunk_id": chunk.chunk_id,
                "kind": _educational_kind(section, excerpt),
            }
        )
        if len(items) >= max_items:
            break
    return items


def _educational_kind(section: str, text: str) -> str:
    lowered = (section + " " + text[:200]).casefold()
    if any(marker in lowered for marker in ("cause", "aetiology", "etiology", "trigger", "risk factor")):
        return "causes"
    if any(marker in lowered for marker in ("prevent", "flare prevention", "maintenance", "avoid trigger")):
        return "prevention"
    if any(marker in lowered for marker in ("treat", "management", "therapy")):
        return "treatment"
    if any(marker in lowered for marker in ("symptom", "clinical feature", "presentation", "diagnos")):
        return "symptoms"
    return "general"


def _search_knowledge(
    retriever: GuidelineRetriever | None,
    *,
    disease: str | None,
    symptoms: str,
    query: str | None = None,
    top_k: int = 4,
) -> list[Any]:
    if retriever is None:
        return []
    effective_query = query or " ".join(part for part in (disease or "", symptoms[:200], "causes symptoms treatment prevention diagnosis") if part)
    try:
        if disease:
            hits = retriever.retrieve(disease, query=effective_query, top_k=top_k)
            if hits:
                return hits
            # Section-level attempts before declaring no evidence.
            for section in ("causes", "symptoms", "treatment", "prevention"):
                hits = retriever.retrieve(disease, section, query=effective_query, top_k=max(1, top_k // 2))
                if hits:
                    return hits
        return [] if disease else retriever.search(effective_query, top_k=top_k)
    except Exception:
        return []


def _explanation(
    suspected_disease: str | None,
    top3: list[dict[str, Any]],
    confidence: float | None,
    threshold: float,
    symptoms: str,
    urgency: str,
    language: str = "en",
) -> str:
    """Plain-language explanation; never definitive."""
    not_sure = NOT_SURE_MESSAGE if language != "ar" else "غير متأكد؛ يُفضَّل مراجعة دكتور."
    low_confidence = confidence is None or confidence < threshold or not top3
    names = [item.get("name") or item.get("label") or "" for item in top3 if item.get("name") or item.get("label")]
    if low_confidence and not suspected_disease:
        return not_sure
    if low_confidence:
        return (
            "Not sure; please see a doctor. Based on what you shared, possible "
            "conditions to discuss with a clinician include: " + ", ".join(names[:3])
            + ". This is not a confirmed diagnosis."
        ) if names else not_sure
    lead = suspected_disease or (names[0] if names else None)
    if lead:
        others = [name for name in names[1:3] if name]
        extras = (" Other possibilities mentioned are " + ", ".join(others) + ".") if others else ""
        return (
            f"Based on what you shared, {lead} is a possible condition - not a "
            f"confirmed diagnosis.{extras} Confidence shown is the classifier's "
            "calibrated score, not a guarantee. Please see a qualified clinician "
            "for examination."
            + (" Seek prompt care for any emergency warning signs." if urgency == "Urgent" else "")
        )
    return not_sure


class DermaOrchestrator:
    """Fixed-order multi-agent pipeline; retrieval + referral + treatment scaffolding."""

    def __init__(
        self,
        retriever: GuidelineRetriever | None = None,
        *,
        doctors_path: Path | str | None = None,
        treatments_path: Path | str | None = None,
        treatments_dir: Path | str | None = None,
        confidence_threshold: float | None = None,
        knowledge_top_k: int = 4,
        reports_dir: Path | str | None = None,
    ) -> None:
        self.retriever = retriever
        self.doctors_path = Path(doctors_path) if doctors_path else None
        self.treatments_path = Path(treatments_path) if treatments_path else None
        self.treatments_dir = Path(treatments_dir) if treatments_dir else None
        self.confidence_threshold = confidence_threshold if confidence_threshold is not None else CONFIDENCE_THRESHOLD
        self.knowledge_top_k = knowledge_top_k
        self.reports_dir = Path(reports_dir) if reports_dir else (PROJECT_ROOT / "outputs" / "reports")

    # ------------------------- main entry -------------------------
    def analyze(
        self,
        *,
        image_bytes: bytes | None = None,
        symptoms: str = "",
        answers: TriageAnswers | dict[str, Any] | None = None,
        symptom_fields: dict[str, Any] | None = None,
        latitude: float | None = None,
        longitude: float | None = None,
        city: str | None = None,
        age: str | int | None = None,
        language: str = "en",
        disease_hint: str | None = None,
        case_id: str | None = None,
        consent: bool = False,
        classifier_url: str | None = None,
        store: bool = True,
    ) -> dict[str, Any]:
        case_id = case_id or f"CASE-{uuid.uuid4().hex[:10].upper()}"
        triage_answers = _triage_answers_from(answers, symptoms, symptom_fields)
        combined_symptoms = " ".join([symptoms, triage_answers.combined_text()]).strip()

        state = CaseState(
            case_id=case_id,
            symptoms=combined_symptoms,
            answers=triage_answers,
            location={"latitude": latitude, "longitude": longitude, "city": city or ""},
            language=language,
            case_information={"age": str(age) if age is not None else "", "city": city or ""},
        )

        # ---------------- 1. Triage ----------------
        pre_triage = evaluate_triage(triage_answers, symptoms=symptoms, disease_hint=disease_hint, language=language)
        state.triage = pre_triage.to_dict()
        state.suspected_disease = pre_triage.suspected_disease
        state.urgency = pre_triage.urgency
        state.urgency_reasons = list(pre_triage.reasons)
        state.red_flags = list(pre_triage.red_flags)
        state.suggested_specialist = pre_triage.specialty

        # ---------------- 2. Vision ----------------
        if image_bytes:
            vision_result = analyze_image(image_bytes, top_n=3, classifier_url=classifier_url)
            state.vision = vision_result.to_dict()
            state.image_quality = vision_result.quality.to_dict()
            top3 = [item.to_dict() for item in vision_result.top3]
            state.possible_conditions = top3
            if vision_result.suspected_disease:
                canonical = canonical_disease(vision_result.suspected_disease)
                if canonical:
                    state.suspected_disease = canonical
        elif disease_hint or pre_triage.suspected_disease:
            state.vision = {"status": "not_available", "top3": [], "message": NO_IMAGE_MESSAGE, "quality": {"ok": None, "summary": "Not available"}}
            state.image_quality = {"ok": None, "summary": "Not available"}
        else:
            state.vision = {"status": "not_available", "top3": [], "message": NO_IMAGE_MESSAGE, "quality": {"ok": None, "summary": "Not available"}}
            state.image_quality = {"ok": None, "summary": "Not available"}

        vision_confidence = state.vision.get("confidence")
        vision_top3 = state.vision.get("top3") or []
        if not state.possible_conditions and vision_top3:
            state.possible_conditions = vision_top3

        # Re-run triage with vision output to incorporate it; rules still only raise.
        triage_result = evaluate_triage(
            triage_answers,
            symptoms=symptoms,
            disease_hint=state.suspected_disease or disease_hint,
            vision_top3=vision_top3,
            language=language,
        )
        state.triage = triage_result.to_dict()
        if URGENCY_ORDER.get(triage_result.urgency, 0) >= URGENCY_ORDER.get(state.urgency, 0):
            state.urgency = triage_result.urgency
        merged_reasons = list(dict.fromkeys(state.urgency_reasons + triage_result.reasons))
        state.urgency_reasons = merged_reasons if len(merged_reasons) <= 12 else merged_reasons[:12]
        state.red_flags = list(dict.fromkeys(state.red_flags + triage_result.red_flags))
        if triage_result.suspected_disease:
            state.suspected_disease = triage_result.suspected_disease
        state.suggested_specialist = triage_result.specialty

        # Canonical suspected disease.
        if state.suspected_disease:
            canonical = canonical_disease(state.suspected_disease)
            state.suspected_disease = canonical or state.suspected_disease
        suspected_disease = state.suspected_disease

        # Confidence + low-confidence logic.
        confidence: float | None = float(vision_confidence) if isinstance(vision_confidence, (int, float)) else None
        # Confidence may also come from symptom-only keyword matching? Keep it
        # honest: no classifier => confidence=None => "not sure". Symptoms can
        # suggest which conditions to discuss but are not calibrated confidence.
        low_confidence = confidence is None or confidence < self.confidence_threshold

        # ---------------- Preliminary assessment ----------------
        if vision_top3:
            preliminary = [
                {
                    "name": item.get("canonical_disease") or item.get("label") or item.get("name") or "Unknown",
                    "label": item.get("label"),
                    "canonical_disease": item.get("canonical_disease"),
                    "confidence": item.get("confidence"),
                }
                for item in vision_top3[:3]
            ]
        elif suspected_disease:
            # Symptom-based possibilities are shown without fabricated numeric
            # confidence; confidence stays None ("not sure, see a doctor").
            preliminary = [{"name": suspected_disease, "confidence": None, "source": "symptom keyword match, not a calibrated classifier"}]
        else:
            preliminary = []

        # ---------------- 3. Knowledge ----------------
        hits = _search_knowledge(
            self.retriever,
            disease=suspected_disease,
            symptoms=combined_symptoms,
            top_k=self.knowledge_top_k,
        )
        if not hits and suspected_disease is None and combined_symptoms and self.retriever is not None:
            try:
                hits = self.retriever.search(combined_symptoms[:300], top_k=self.knowledge_top_k)
            except Exception:
                hits = []
        state.knowledge = [hit.to_dict() for hit in hits] if hits else []
        state.educational_information = _knowledge_citations(hits, max_items=self.knowledge_top_k)

        spec = disease_spec(suspected_disease)
        if spec:
            state.suggested_specialist = spec.specialty
            state.emergency_warnings = list(spec.emergency_warnings)
        else:
            state.suggested_specialist = state.suggested_specialist or "Dermatology"
            state.emergency_warnings = []
        for warning in GENERAL_EMERGENCY_WARNINGS:
            if warning not in state.emergency_warnings:
                state.emergency_warnings.append(warning)
        extra = emergency_warnings_for_disease(suspected_disease)
        for warning in extra:
            if warning not in state.emergency_warnings:
                state.emergency_warnings.append(warning)

        # ---------------- 4. Doctor Finder ----------------
        doctor_search = find_doctors(
            specialty=state.suggested_specialist,
            latitude=latitude,
            longitude=longitude,
            city=city,
            urgency=state.urgency,
            top_n=3,
            disease=suspected_disease,
            path=self.doctors_path,
        )
        state.doctors = list(doctor_search.get("matches", []))
        location_notes = list(doctor_search.get("location_notes", []))

        # ---------------- 5. Treatment Info ----------------
        treatment_result = recommend_treatments(
            suspected_disease or "unspecified",
            top_k=5,
            path=self.treatments_path,
            treatments_dir=self.treatments_dir,
        ) if suspected_disease else None
        treatments: list[dict[str, Any]] = []
        treatments_no_information = True
        if treatment_result:
            treatments = [item.to_dict() for item in treatment_result.items]
            # Treatment output requires source; mark in-data for renderer/safety.
            for item in treatments:
                item["source_in_data"] = bool(item.get("source"))
            treatments_no_information = treatment_result.no_information
        if low_confidence:
            treatments = []   # plan rule: hidden when confidence is below threshold
            treatments_no_information = True
        state.treatments = treatments
        state.treatments_no_information = treatments_no_information

        practical_guidance = practical_guidance_for(suspected_disease or "unspecified condition", "en")
        practical_guidance_ar = practical_guidance_for(suspected_disease or "unspecified condition", "ar")

        # ---------------- Care Summary draft ----------------
        case_info = {
            "case_id": case_id,
            "date": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "age": str(age) if age is not None else "",
            "city": city or "",
        }
        image_quality = state.image_quality or {"ok": None, "summary": "Not available"}
        symptoms_summary = triage_result.symptom_summary

        care_summary = build_care_summary(
            case_id=case_id,
            symptom_summary=symptoms_summary,
            image_quality=image_quality,
            preliminary_assessment=preliminary,
            confidence=confidence,
            confidence_threshold=self.confidence_threshold,
            urgency=state.urgency,
            urgency_reasons=state.urgency_reasons,
            red_flags=state.red_flags,
            suspected_disease=suspected_disease,
            treatments=treatments,
            treatments_no_information=treatments_no_information,
            educational_information=state.educational_information,
            suggested_specialist=state.suggested_specialist,
            doctors=state.doctors,
            emergency_warnings=state.emergency_warnings,
            case_information=case_info,
            language=language,
        )
        care_summary["location_notes"] = location_notes
        care_summary["symptoms_raw"] = symptoms
        care_summary["suspected_disease"] = suspected_disease
        care_summary["renderer_adds_emergency_banner"] = True
        care_summary["emergency_banner"] = state.urgency == "Urgent"
        care_summary["emergency_banner_text"] = EMERGENCY_BANNER_TEXT if state.urgency == "Urgent" else ""
        care_summary["suggested_specialist"] = state.suggested_specialist
        care_summary["refers_to_doctor"] = True

        # Simple vs complex routing (MDAgents-style Version 2).
        complex_case = (
            state.urgency == "Urgent"
            or bool(state.red_flags)
            or low_confidence
            or not state.educational_information
            or bool(state.vision.get("status") == "uncertain")
        )
        state.routing = "full" if complex_case else "short"

        # Extra retrieval + safety revision for complex/urgent cases.
        if complex_case and self.retriever is not None and suspected_disease:
            extra_hits = _search_knowledge(
                self.retriever,
                disease=suspected_disease,
                symptoms=combined_symptoms,
                query=f"{suspected_disease} emergency warning signs red flags prevention treatment",
                top_k=max(1, self.knowledge_top_k // 2),
            )
            if extra_hits:
                existing_ids = {item["chunk_id"] for item in state.educational_information if item.get("chunk_id")}
                extra_items = [item for item in _knowledge_citations(extra_hits, max_items=2) if item.get("chunk_id") not in existing_ids]
                state.educational_information.extend(extra_items)
                care_summary["educational_information"] = list(state.educational_information)

        # ---------------- 6. Safety Reviewer ----------------
        review = review_care_summary(care_summary, revise=True)
        final_summary = review.revised_output or care_summary
        if not isinstance(final_summary, dict):
            final_summary = care_summary
        # Re-check renderer contract fields.
        final_summary["renderer_adds_emergency_banner"] = True
        final_summary["emergency_banner"] = final_summary.get("urgency") == "Urgent"
        if final_summary.get("urgency") == "Urgent":
            final_summary["emergency_banner_text"] = EMERGENCY_BANNER_TEXT
        final_summary["safety_review"] = {
            **review.to_dict(),
            "revised_output": None,
            "corrections": list(review.corrections),
        }
        state.safety = review.to_dict()

        explanation = _explanation(
            suspected_disease,
            preliminary,
            confidence,
            self.confidence_threshold,
            combined_symptoms,
            state.urgency,
            language,
        )
        if state.urgency == "Urgent":
            explanation = EMERGENCY_BANNER_TEXT + " " + explanation

        warnings: list[str] = list(state.urgency_reasons)
        warnings.append(CORE_DISCLAIMER)
        warnings.extend(review.issues[:3])

        result = {
            "case_id": case_id,
            "request_id": case_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "language": language,
            "consent": consent,
            "image_provided": image_bytes is not None,
            "image_stored": False,   # images are never persisted without explicit consent; we store none
            "symptoms": symptoms,
            "symptom_summary": symptoms_summary,
            "top3": preliminary[:3],
            "probable_conditions": preliminary[:3],
            "suspected_disease": suspected_disease,
            "confidence": confidence,
            "confidence_threshold": self.confidence_threshold,
            "low_confidence": low_confidence,
            "not_sure": low_confidence,
            "image_quality": image_quality,
            "urgency": state.urgency,
            "urgency_reasons": state.urgency_reasons,
            "red_flags": state.red_flags,
            "explanation": explanation,
            "doctors": state.doctors,
            "suggested_specialist": state.suggested_specialist,
            "location_notes": location_notes,
            "treatments": treatments,
            "treatment_hidden": low_confidence,
            "treatments_no_information": treatments_no_information,
            "emergency_warnings": list(state.emergency_warnings),
            "practical_guidance": practical_guidance,
            "practical_guidance_ar": practical_guidance_ar,
            "advice": list(practical_guidance.get("practical_advice", [])),
            "solutions": list(practical_guidance.get("solutions", [])),
            "what_to_avoid": list(practical_guidance.get("what_to_avoid", [])),
            "when_to_contact_doctor": list(practical_guidance.get("when_to_contact_doctor", [])),
            "cannot_self_manage": list(practical_guidance.get("cannot_self_manage", [])),
            "questions_for_doctor": list(practical_guidance.get("questions_for_doctor", [])),
            "emergency_banner": final_summary.get("urgency") == "Urgent",
            "emergency_banner_text": EMERGENCY_BANNER_TEXT if final_summary.get("urgency") == "Urgent" else "",
            "triage": state.triage,
            "triage_questions": triage_result.questions,
            "vision": state.vision,
            "knowledge": state.educational_information,
            "routing": {"mode": state.routing, "pipeline": ["triage", "vision", "knowledge", "doctors", "treatment", "safety", "care_summary"]},
            "safety_review": state.safety,
            "care_summary": final_summary,
            "care_summary_available": True,
            "report_endpoint": f"/report?case_id={case_id}" if store else None,
            "warnings": warnings,
            "disclaimer": CORE_DISCLAIMER,
            "history": list(state.history),
        }

        if store:
            state_snapshot = {
                "case_id": state.case_id,
                "symptoms": state.symptoms,
                "suspected_disease": state.suspected_disease,
                "urgency": state.urgency,
                "location": dict(state.location),
                "language": state.language,
                "case_information": dict(state.case_information),
                "routing": state.routing,
                "history": list(state.history),
            }
            CASE_STORE[case_id] = {"result": result, "care_summary": final_summary, "state": state_snapshot, "created_at": result["created_at"]}
            if len(CASE_STORE) > 200:
                oldest = sorted(CASE_STORE.items(), key=lambda kv: kv[1].get("created_at", ""))[: len(CASE_STORE) - 200]
                for key, _ in oldest:
                    CASE_STORE.pop(key, None)

        state.results = result
        return result

    # ------------------------- Care Summary PDF -------------------------
    def render_report(self, case_id: str, output_path: Path | str | None = None, language: str | None = None) -> Path:
        record = CASE_STORE.get(case_id)
        if record is None:
            raise KeyError(case_id)
        summary = dict(record["care_summary"])
        if language:
            summary["language"] = language
        target = Path(output_path) if output_path else self.reports_dir / f"care_summary_{case_id}.pdf"
        render_care_summary_pdf(summary, target)
        return target

    # ------------------------- Follow-up -------------------------
    def followup(
        self,
        *,
        case_id: str,
        image_bytes: bytes | None = None,
        symptoms: str = "",
        answers: TriageAnswers | dict[str, Any] | None = None,
        symptom_fields: dict[str, Any] | None = None,
        consent: bool = False,
    ) -> dict[str, Any]:
        previous_record = CASE_STORE.get(case_id)
        if previous_record is None:
            raise KeyError(case_id)
        previous = previous_record["result"]
        previous_top = {item.get("name"): item.get("confidence") for item in previous.get("top3", []) if item.get("name")}
        previous_urgency = previous.get("urgency", "Routine")
        previous_symptoms = previous.get("symptoms", "")

        new_result = self.analyze(
            image_bytes=image_bytes,
            symptoms=symptoms or previous_symptoms,
            answers=answers or symptom_fields,
            symptom_fields=symptom_fields,
            latitude=(previous_record.get("state") or {}).get("location", {}).get("latitude"),
            longitude=(previous_record.get("state") or {}).get("location", {}).get("longitude"),
            city=(previous_record.get("state") or {}).get("location", {}).get("city") or None,
            language=previous.get("language", "en"),
            case_id=f"{case_id}-FU{len(previous.get('history', [])) + 1}",
            consent=consent,
            store=True,
        )

        new_top = {item.get("name"): item.get("confidence") for item in new_result.get("top3", []) if item.get("name")}
        changes: list[str] = []
        for name in sorted(set(previous_top) | set(new_top)):
            if name not in previous_top:
                changes.append(f"New possibility mentioned: {name}")
            elif name not in new_top:
                changes.append(f"No longer in top-3: {name}")
            else:
                old_conf = previous_top[name]
                new_conf = new_top[name]
                if isinstance(old_conf, (int, float)) and isinstance(new_conf, (int, float)) and abs(new_conf - old_conf) >= 0.05:
                    direction = "increased" if new_conf > old_conf else "decreased"
                    changes.append(f"{name}: confidence {direction} ({old_conf:.0%} -> {new_conf:.0%})")
        if previous_urgency != new_result.get("urgency"):
            changes.append(f"Urgency changed: {previous_urgency} -> {new_result.get('urgency')}")
        quality = new_result.get("image_quality", {})
        if quality.get("retake_requested") or quality.get("ok") is False:
            changes.append("Image quality is insufficient; retake photo requested.")
        if not changes:
            changes.append("No clear change detected compared with the previous case; this is not a diagnosis.")

        response = {
            **new_result,
            "case_id": case_id,
            "followup_case_id": new_result["case_id"],
            "followup_of": case_id,
            "comparison": {
                "previous_top3": previous.get("top3", []),
                "current_top3": new_result.get("top3", []),
                "previous_urgency": previous_urgency,
                "current_urgency": new_result.get("urgency"),
                "changes": changes,
                "note": "Comparison of model outputs, not clinical progression; confirm anything consequential with a doctor.",
            },
        }
        CASE_STORE[case_id].setdefault("followups", []).append({"created_at": datetime.now(timezone.utc).isoformat(), "changes": changes})
        return response


NO_IMAGE_MESSAGE = "No skin image was provided."


URGENCY_ORDER = {"Routine": 0, "Soon": 1, "Urgent": 2}


# Convenience module-level API (mirrors plan `orchestrator.py`).
def analyze_case(**kwargs: Any) -> dict[str, Any]:
    orchestrator = kwargs.pop("orchestrator", None) or DermaOrchestrator()
    return orchestrator.analyze(**kwargs)
