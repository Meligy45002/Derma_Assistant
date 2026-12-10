from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from eczema_rag.care_summary import DISCLAIMER
from eczema_rag.doctor_finder import find_doctors
from eczema_rag.orchestrator import CASE_STORE, DermaOrchestrator
from eczema_rag.safety_reviewer import review_care_summary  # noqa: F401  (re-exported contract)
from eczema_rag.translation import _argos_available, translate_text

from .dependencies import get_orchestrator, get_service, get_settings
from .schemas import (
    AnalyzeResponse,
    ChatResponse,
    DoctorsResponse,
    FollowupResponse,
    ReportRequest,
    RetrieveRequest,
    RetrieveResponse,
    ScopeCheckResponse,
    TranslateRequest,
    TranslateResponse,
)
from .services import ClinicalRagService, ServiceError

settings = get_settings()
app = FastAPI(
    title="Derma Assistant",
    version="1.0.0",
    description=(
        "Multi-agent skin-disease triage & referral assistant (not a diagnosis "
        "system). Covers all skin diseases supported in config/diseases.json, "
        "not only eczema. Never gives definitive diagnosis or invented drugs/doses."
    ),
)
app.add_middleware(CORSMiddleware, allow_origins=list(settings.cors_origins), allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

# ------------------------- FastAPI-served web UI -------------------------
# Replaces the original Streamlit UI. No separate frontend server required:
# `uvicorn api.main:app` serves an attractive responsive page at `/`.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = PROJECT_ROOT / "web"
WEB_ASSETS_DIR = WEB_DIR / "assets"
WEB_ASSETS_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/assets", StaticFiles(directory=WEB_ASSETS_DIR), name="assets")

OUT_OF_SCOPE_MESSAGE = "I can only help with skin-disease and dermatology questions."


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def web_home() -> HTMLResponse:
    index_file = WEB_DIR / "index.html"
    if not index_file.is_file():
        return HTMLResponse("<h1>Derma Assistant</h1><p>Web UI files not found.</p>", status_code=500)
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.post("/translate", response_model=TranslateResponse)
def translate_ui_text(payload: TranslateRequest) -> TranslateResponse:
    """Translate rendered UI / report text (e.g. to Arabic) without inventing content.

    Local offline translation when installed; exact medical-term mappings;
    honest original-language passthrough when no translation backend can render
    a string. Remote translation is disabled unless explicitly enabled.
    """
    language = payload.language if payload.language in {"en", "ar"} else "ar"
    source_texts = [(text or "")[:4500] for text in payload.texts[:200]]
    if language == "en":
        translations = source_texts
    else:
        translations = [translate_text(text, "ar") if text.strip() else text for text in source_texts]
    return TranslateResponse(
        translations=translations,
        language=language,
        backend="argos_offline" if _argos_available() else "mapping_or_original",
    )


@app.exception_handler(ServiceError)
async def service_error_handler(_, exc: ServiceError):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


@app.get("/health")
def health(service: ClinicalRagService = Depends(get_service)) -> dict[str, object]:
    base = service.health()
    return {**base, "project": "Derma Assistant", "scope": "all_skin_diseases"}


@app.post("/retrieve", response_model=RetrieveResponse)
def retrieve(payload: RetrieveRequest, service: ClinicalRagService = Depends(get_service)) -> RetrieveResponse:
    scope, routing, evidence, timings = service.retrieve(payload.question, payload.top_k, payload.document_filters)
    return RetrieveResponse(question=payload.question.strip(), scope_check=scope, routing=routing, evidence=evidence, timings_ms=timings)


@app.post("/chat", response_model=ChatResponse)
async def chat(question: str = Form(...), image: UploadFile | None = File(None), top_k: int | None = Form(None), service: ClinicalRagService = Depends(get_service)) -> ChatResponse:
    if top_k is not None and not 1 <= top_k <= 20:
        raise HTTPException(status_code=422, detail="top_k must be between 1 and 20.")
    image_bytes = await image.read() if image else None
    payload = service.chat(question, image_bytes, image.filename if image else "", image.content_type if image else None, top_k)
    return ChatResponse.model_validate(payload)


def _scope_check(service: ClinicalRagService, question: str) -> ScopeCheckResponse:
    decision = service.scope_checker.check(question)
    return ScopeCheckResponse(**decision.to_dict())


def _out_of_scope_analyze(case_id: str, scope: ScopeCheckResponse) -> AnalyzeResponse:
    return AnalyzeResponse(
        case_id=case_id,
        request_id=case_id,
        scope_check=scope,
        answer_status="out_of_scope",
        top3=[],
        probable_conditions=[],
        urgency="Routine",
        explanation=OUT_OF_SCOPE_MESSAGE,
        disclaimer=DISCLAIMER,
        warnings=["No image classification, retrieval, treatment lookup, or referral was performed."],
    )


async def _read_and_validate_image(image: UploadFile, max_image_bytes: int) -> bytes:
    mime_type = image.content_type
    if mime_type not in settings.allowed_image_types:
        raise HTTPException(status_code=415, detail="Unsupported image type. Upload a JPG, JPEG, or PNG image.")
    image_bytes = await image.read()
    if len(image_bytes) > max_image_bytes:
        raise HTTPException(status_code=413, detail="Image exceeds the configured maximum size.")
    if not image_bytes:
        raise HTTPException(status_code=400, detail="The uploaded image is empty.")
    return image_bytes


# ------------------------- Derma Assistant endpoints -------------------------

@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    symptoms: str = Form(""),
    question: str = Form(""),
    duration: str = Form(""),
    itch_or_pain: str = Form(""),
    spread: str = Form(""),
    changes_in_shape_or_color: str = Form(""),
    fever: str = Form(""),
    current_medications: str = Form(""),
    allergies: str = Form(""),
    bleeding: str = Form(""),
    infection_signs: str = Form(""),
    image: UploadFile | None = File(None),
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    city: str | None = Form(None),
    age: str | None = Form(None),
    disease_hint: str | None = Form(None),
    language: str = Form("en"),
    consent: bool = Form(False),
    orchestrator: DermaOrchestrator = Depends(get_orchestrator),
    service: ClinicalRagService = Depends(get_service),
) -> AnalyzeResponse:
    """Skin image (optional) + symptoms + location -> triage + referral.

    Consent: uploading an image requires explicit consent; image bytes are used
    transiently for analysis and never persisted. The Care Summary case is kept
    (in memory, no image) only when ``consent=true``. Image size/type are
    limited; image quality is checked before analysis. Nothing is diagnosed
    definitively; no drugs or doses are invented.
    """
    case_id = f"CASE-{uuid4().hex[:10].upper()}"
    combined_text = " ".join(part.strip() for part in (question, symptoms) if part and part.strip()).strip()
    if not combined_text and image is None:
        raise HTTPException(status_code=422, detail="Provide symptoms/question text or a skin image.")

    if image is not None and not consent:
        raise HTTPException(status_code=422, detail="Explicit consent is required before uploading a skin image.")

    image_bytes: bytes | None = None
    if image is not None:
        image_bytes = await _read_and_validate_image(image, settings.max_image_bytes)

    # Scope check first - fail closed for anything not dermatology/skin health.
    scope_query = combined_text
    if not scope_query:
        scope_query = "skin disease image triage" if image_bytes else ""
    scope = _scope_check(service, scope_query) if scope_query else ScopeCheckResponse(in_scope=False, confidence=0.0, reason="No content to check.", status="invalid_question")
    if not scope.in_scope:
        return _out_of_scope_analyze(case_id, scope)

    result = orchestrator.analyze(
        image_bytes=image_bytes,
        symptoms=" ".join(part for part in (question, symptoms) if part),
        symptom_fields={
            "duration": duration,
            "itch_or_pain": itch_or_pain,
            "spread": spread,
            "changes_in_shape_or_color": changes_in_shape_or_color,
            "fever": fever,
            "current_medications": current_medications,
            "allergies": allergies,
            "bleeding": bleeding,
            "infection_signs": infection_signs,
        },
        latitude=latitude,
        longitude=longitude,
        city=city,
        age=age,
        language="ar" if language == "ar" else "en",
        disease_hint=disease_hint or None,
        case_id=case_id,
        consent=consent,
        store=consent,   # Care Summary stored only with explicit consent
    )
    result["scope_check"] = scope.model_dump()
    result["answer_status"] = "analyzed"
    result["report_endpoint"] = f"/report" if consent else None
    result["report_available"] = bool(consent)
    return AnalyzeResponse.model_validate(result)


@app.post("/report")
def report(payload: ReportRequest, orchestrator: DermaOrchestrator = Depends(get_orchestrator)) -> Response:
    """Download printable Care Summary PDF (not a diagnosis or prescription)."""
    case_id = payload.case_id.strip()
    if not case_id:
        raise HTTPException(status_code=422, detail="case_id is required.")
    record = CASE_STORE.get(case_id)
    if record is None:
        raise HTTPException(
            status_code=404,
            detail="No stored Care Summary for this case. Re-run /analyze with consent=true.",
        )
    if not (record.get("result", {}).get("consent")):
        raise HTTPException(status_code=403, detail="Care Summary storage requires explicit user consent.")
    try:
        pdf_path = orchestrator.render_report(case_id, language=payload.language)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="No stored Care Summary for this case.") from exc
    data = pdf_path.read_bytes()
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="care_summary_{case_id}.pdf"'},
    )


@app.get("/doctors", response_model=DoctorsResponse)
def doctors(
    specialty: str | None = Query(None),
    disease: str | None = Query(None),
    city: str | None = Query(None),
    latitude: float | None = Query(None),
    longitude: float | None = Query(None),
    urgency: str = Query("Routine", pattern="^(Routine|Soon|Urgent)$"),
    top_k: int = Query(3, ge=1, le=20),
    orchestrator: DermaOrchestrator = Depends(get_orchestrator),  # noqa: ARG001 - symmetry
) -> DoctorsResponse:
    """Direct doctor/clinic search by specialty + location + urgency."""
    result = find_doctors(
        specialty=specialty,
        disease=disease,
        latitude=latitude,
        longitude=longitude,
        city=city,
        urgency=urgency,
        top_n=top_k,
    )
    return DoctorsResponse.model_validate(result)


@app.post("/followup", response_model=FollowupResponse)
async def followup(
    case_id: str = Form(...),
    symptoms: str = Form(""),
    image: UploadFile | None = File(None),
    duration: str = Form(""),
    itch_or_pain: str = Form(""),
    spread: str = Form(""),
    changes_in_shape_or_color: str = Form(""),
    fever: str = Form(""),
    consent: bool = Form(False),
    orchestrator: DermaOrchestrator = Depends(get_orchestrator),
) -> FollowupResponse:
    """Compare a new image/symptoms against a previously stored case."""
    if case_id not in CASE_STORE:
        raise HTTPException(status_code=404, detail="Unknown case_id; run /analyze with consent=true first.")
    if image is not None and not consent:
        raise HTTPException(status_code=422, detail="Explicit consent is required before uploading a skin image.")
    image_bytes: bytes | None = None
    if image is not None:
        image_bytes = await _read_and_validate_image(image, settings.max_image_bytes)

    try:
        result = orchestrator.followup(
            case_id=case_id,
            image_bytes=image_bytes,
            symptoms=symptoms,
            symptom_fields={
                "duration": duration,
                "itch_or_pain": itch_or_pain,
                "spread": spread,
                "changes_in_shape_or_color": changes_in_shape_or_color,
                "fever": fever,
            },
            consent=consent,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Unknown case_id.") from exc
    return FollowupResponse.model_validate(result)
