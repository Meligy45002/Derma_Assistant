"""Scope checker (originally eczema-only; now all skin diseases).

Fail-closed scope gate classifying the user question *before* any expensive
RAG step (image classification, embedding, retrieval, generation, judging).

IN SCOPE  - any question about skin diseases / conditions, dermatology,
            rashes, lesions, itching, skin infections, skin cancer, hair or
            nail conditions affecting skin health, diagnosis, causes, symptoms,
            treatment, prevention, triage, or referral for ANY skin disease
            (not only eczema); which conditions have guideline evidence in the
            corpus is a retrieval question, not a scope question.
OUT       - unrelated diseases, politics, finance, general non-skin questions,
            anything not directly related to skin health.

The full list of canonical conditions currently scaffolded lives in
``config/diseases.json`` (originally sourced from the Derma-Assistant-main
dataset class maps). Whether evidence exists for a condition is decided by
retrieval; scope checking never invents evidence.

Provider: Gemini when GEMINI_API_KEY is configured. When the external model is
unavailable or uncertain, a strict local keyword fallback keeps clearly
in-scope dermatology questions usable; unrelated or ambiguous questions still
fail closed. Confidence below threshold -> treated as out of scope.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from .diseases import DISEASE_NAMES, STRONG_DERMA_SCOPE_TERMS, detect_disease_in_text

# Backwards-compatible alias.
STRONG_ECZEMA_SCOPE_TERMS = STRONG_DERMA_SCOPE_TERMS

SUPPORTED_DISEASES_PROMPT = "\n".join(f"- {name}" for name in DISEASE_NAMES)

SCOPE_SYSTEM_PROMPT = f"""
You are a strict scope classifier for a comprehensive dermatology (skin-disease)
clinical RAG system. The system covers ALL skin diseases, not only eczema.

Return JSON only, with exactly these keys:
{{
  "in_scope": true or false,
  "confidence": number between 0 and 1,
  "reason": "short explanation"
}}

IN SCOPE means the user question is directly about any skin disease, skin
condition, skin lesion, rash, itching, skin infection, skin cancer, scalp,
hair or nail condition, pigmentation, or dermatology topic, including:
- symptoms, diagnosis, clinical history, severity, causes, triggers, or
  differential diagnosis of any skin condition;
- treatment, prevention, management, emergency warnings, or referral for any
  skin condition;
- triage or first-aid questions about a skin problem;
- any specific condition, for example (non-exhaustive; not limited to these):
{SUPPORTED_DISEASES_PROMPT}
  acne, psoriasis, vitiligo, alopecia areata, hair loss, rosacea, herpes,
  shingles, impetigo, cellulitis, scabies, lice, warts, molluscum, fungal
  infections (tinea, ringworm, nail fungus), hives/urticaria, contact
  dermatitis, eczema/atopic dermatitis, melanoma, basal cell carcinoma,
  squamous cell carcinoma, actinic keratosis, seborrheic dermatitis, keratosis,
  skin pigmentation, skin cancer;
- questions in any language (e.g. Arabic or English) about skin health.

OUT OF SCOPE means the question is mainly about non-skin health (cancer of
other organs, heart disease, mental health, etc.), politics, finance,
unrelated diseases, or any subject not directly related to skin health.
A word such as "cancer" appearing in a skin guideline does not make a
non-skin cancer question relevant. General cosmetic makeup questions with no
skin-health content are out of scope.

Important rules:
1. Classify only the USER QUESTION.
2. Do not inspect or infer from retrieved evidence; no evidence is provided here.
3. Whether a guideline document exists for the condition is NOT relevant;
   in-scope questions without retrieved evidence will get an honest
   "no evidence" answer later.
4. If the question is ambiguous and cannot clearly be connected to skin
   health or dermatology, return in_scope=false.
5. Return JSON only. Do not add Markdown, commentary, or code fences.
""".strip()


@dataclass(frozen=True, slots=True)
class ScopeDecision:
    in_scope: bool
    confidence: float
    reason: str
    status: str = "ok"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GeminiScopeChecker:
    def __init__(
        self,
        model_name: str | None = None,
        *,
        confidence_threshold: float = 0.70,
    ) -> None:
        load_dotenv()
        api_key = os.getenv("GEMINI_API_KEY")
        # No hard failure when no key is configured: `check()` uses a strict
        # local keyword fallback (still fail-closed for unrelated questions)
        # instead of rejecting every question.
        self.client = genai.Client(api_key=api_key) if api_key else None
        self.model_name = model_name or os.getenv(
            "GEMINI_SCOPE_MODEL",
            os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        )
        self.confidence_threshold = confidence_threshold

    def check(self, question: str) -> ScopeDecision:
        question = " ".join((question or "").split())
        if not question:
            return ScopeDecision(
                in_scope=False,
                confidence=1.0,
                reason="The question is empty.",
                status="invalid_question",
            )

        if self.client is None:
            return self._local_keyword_fallback(
                question,
                reason_detail="No scope model configured; strict local keyword check",
                status="fallback_keyword_match",
                error_status="scope_check_unavailable",
            )

        prompt = f"{SCOPE_SYSTEM_PROMPT}\n\nUSER QUESTION:\n{question}"
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.0,
                    response_mime_type="application/json",
                ),
            )
            raw_text = (getattr(response, "text", "") or "").strip()
            payload = json.loads(raw_text)
            in_scope = bool(payload["in_scope"])
            confidence = max(0.0, min(1.0, float(payload["confidence"])))
            reason = str(payload.get("reason", "")).strip()

            # Treat low-confidence decisions as out of scope so uncertain queries
            # cannot trigger expensive retrieval or unsupported clinical answers.
            if confidence < self.confidence_threshold:
                return ScopeDecision(
                    in_scope=False,
                    confidence=confidence,
                    reason=reason or "The scope decision was uncertain.",
                    status="uncertain",
                )

            return ScopeDecision(
                in_scope=in_scope,
                confidence=confidence,
                reason=reason,
                status="ok",
            )
        except Exception as exc:
            # Strict local fallback keeps unmistakable dermatology questions
            # usable during a provider outage; unrelated or ambiguous questions
            # still fail closed.
            return self._local_keyword_fallback(
                question,
                reason_detail="The scope check was unavailable; a strict local keyword check",
                status="fallback_keyword_match",
                error_status=f"scope_check_error:{type(exc).__name__}",
                exc=exc,
            )

    def _local_keyword_fallback(
        self,
        question: str,
        *,
        reason_detail: str,
        status: str,
        error_status: str,
        exc: Exception | None = None,
    ) -> ScopeDecision:
        normalized_question = question.casefold()
        if any(term.casefold() in normalized_question for term in STRONG_DERMA_SCOPE_TERMS) or detect_disease_in_text(question):
            return ScopeDecision(
                in_scope=True,
                confidence=1.0,
                reason=f"{reason_detail} allowed this clearly in-scope question.",
                status=status,
            )
        if exc is not None:
            reason = "Scope verification was unavailable; the request was stopped safely."
        else:
            reason = "Scope verification is not configured; only clearly in-scope dermatology questions are allowed."
        return ScopeDecision(
            in_scope=False,
            confidence=0.0,
            reason=reason,
            status=error_status if exc is not None else error_status,
        )
