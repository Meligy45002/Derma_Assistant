from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ImagePrediction(BaseModel):
    status: Literal["not_available", "available", "uncertain"] = "not_available"
    predicted_type: str | None = None
    confidence: float | None = None
    alternatives: list[str] = Field(default_factory=list)


class ScopeCheckResponse(BaseModel):
    in_scope: bool
    confidence: float
    reason: str
    status: str


class RoutingResponse(BaseModel):
    experts: list[str]
    weights: dict[str, float]


class EvidenceItem(BaseModel):
    rank: int
    score: float
    raw_score: float
    text: str
    citation: str
    document: str
    section: str
    pdf_page_start: int
    pdf_page_end: int
    chunk_id: str


class GroundingReview(BaseModel):
    status: Literal[
        "approved",
        "revise",
        "refuse",
        "judge_error",
        "insufficient_evidence",
        "unsupported_claims",
    ]
    grounded: bool | None = None
    citation_valid: bool | None = None
    reason: str
    unsupported_claims: list[str] = Field(default_factory=list)
    citation_errors: list[str] = Field(default_factory=list)

    
class Timings(BaseModel):
    scope_check: int = 0
    image_classification: int = 0
    routing: int = 0
    retrieval: int = 0
    generation: int = 0
    judging: int = 0
    total: int = 0


class ChatResponse(BaseModel):
    request_id: str
    question: str
    scope_check: ScopeCheckResponse
    image_prediction: ImagePrediction
    routing: RoutingResponse
    evidence: list[EvidenceItem]
    answer: str
    answer_status: str
    grounding_review: GroundingReview
    warnings: list[str] = Field(default_factory=list)
    timings_ms: Timings


class RetrieveRequest(BaseModel):
    question: str
    image_metadata: ImagePrediction | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    document_filters: list[str] | None = None


class RetrieveResponse(BaseModel):
    question: str
    scope_check: ScopeCheckResponse
    routing: RoutingResponse
    evidence: list[EvidenceItem]
    timings_ms: Timings


# ------------------------- Derma Assistant: /analyze -------------------------

class AnalyzeResponse(BaseModel):
    """Skin-image + symptom triage output (never a definitive diagnosis)."""

    model_config = {"extra": "allow"}

    case_id: str = ""
    request_id: str = ""
    scope_check: ScopeCheckResponse | None = None
    answer_status: str = "analyzed"            # analyzed | out_of_scope | ...
    top3: list[dict[str, Any]] = Field(default_factory=list)
    probable_conditions: list[dict[str, Any]] = Field(default_factory=list)
    suspected_disease: str | None = None
    confidence: float | None = None
    confidence_threshold: float = 0.80
    low_confidence: bool = True
    not_sure: bool = True
    urgency: Literal["Routine", "Soon", "Urgent"] = "Routine"
    urgency_reasons: list[str] = Field(default_factory=list)
    red_flags: list[str] = Field(default_factory=list)
    explanation: str = ""
    symptom_summary: dict[str, Any] = Field(default_factory=dict)
    image_quality: dict[str, Any] = Field(default_factory=dict)
    image_prediction: ImagePrediction | None = None
    doctors: list[dict[str, Any]] = Field(default_factory=list)
    suggested_specialist: str = "Dermatology"
    location_notes: list[str] = Field(default_factory=list)
    treatments: list[dict[str, Any]] = Field(default_factory=list)
    treatment_hidden: bool = True
    treatments_no_information: bool = True
    emergency_warnings: list[str] = Field(default_factory=list)
    emergency_banner: bool = False
    emergency_banner_text: str = ""
    triage_questions: list[str] = Field(default_factory=list)
    care_summary_available: bool = False
    report_endpoint: str | None = None
    warnings: list[str] = Field(default_factory=list)
    disclaimer: str = ""


class FollowupResponse(AnalyzeResponse):
    followup_of: str = ""
    followup_case_id: str = ""
    comparison: dict[str, Any] = Field(default_factory=dict)


class ReportRequest(BaseModel):
    case_id: str
    language: Literal["en", "ar"] = "en"


class DoctorsResponse(BaseModel):
    matches: list[dict[str, Any]] = Field(default_factory=list)
    specialty: str = "Dermatology"
    location_notes: list[str] = Field(default_factory=list)
    total_doctors: int = 0
    location_provided: bool = False


class TranslateRequest(BaseModel):
    texts: list[str] = Field(default_factory=list, max_length=200)
    language: str = "ar"


class TranslateResponse(BaseModel):
    translations: list[str]
    language: str
    backend: str = "local"


