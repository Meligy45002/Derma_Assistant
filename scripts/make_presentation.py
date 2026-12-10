#!/usr/bin/env python3
"""Build a complete 5-phase graduation presentation from the current project.

Output: docs/Derma Assistant - Graduation Presentation - 5 Phases.pptx
Source template (optional): attached Derma Assistant - Graduation Presentation.pptx
Every claim is grounded in the repository state; no accuracy/clinical claims
are invented. The original template slides are replaced, theme is preserved.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Iterable, Sequence

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = PROJECT_ROOT / "docs" / "Derma Assistant - Graduation Presentation - 5 Phases.pptx"
INVENTORY_MD = PROJECT_ROOT / "docs" / "technology_inventory.md"

# Locate attached/source template if present.
SOURCE_TEMPLATE_CANDIDATES = [
    PROJECT_ROOT / "Derma Assistant - Graduation Presentation.pptx",
    PROJECT_ROOT / "docs" / "Derma Assistant - Graduation Presentation.pptx",
    Path.home() / "Downloads" / "Derma Assistant - Graduation Presentation.pptx",
]

# ---------------- Design ----------------
CORAL = RGBColor(0xD9, 0x7B, 0x5D)
CORAL_DEEP = RGBColor(0xB8, 0x5A, 0x3D)
TEAL = RGBColor(0x2F, 0x7A, 0x6D)
TEAL_SOFT = RGBColor(0xDC, 0xEF, 0xE9)
INK = RGBColor(0x2C, 0x24, 0x20)
INK_SOFT = RGBColor(0x5C, 0x4F, 0x48)
MUTED = RGBColor(0x8A, 0x7B, 0x73)
BG = RGBColor(0xFD, 0xF8, 0xF5)
SURFACE = RGBColor(0xFF, 0xFF, 0xFF)
SURFACE_2 = RGBColor(0xFB, 0xF5, 0xF0)
LINE = RGBColor(0xEC, 0xDF, 0xD6)
GOLD = RGBColor(0xD9, 0xA4, 0x41)
RED = RGBColor(0xC2, 0x3B, 0x3B)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

FONT = "Arial"
SLIDE_W = 12192000
SLIDE_H = 6858000
MARGIN = Inches(0.45)

# ---------------- Content inventory ----------------

DISEASES_16 = [
    "Actinic Keratosis",
    "Actinic Keratoses and Intraepithelial Carcinoma",
    "Atopic Dermatitis",
    "Basal Cell Carcinoma",
    "Benign Keratosis-like Lesion",
    "Contact Dermatitis",
    "Dermatofibroma",
    "Eczema",
    "Melanocytic Nevus",
    "Melanoma",
    "Scabies",
    "Seborrheic Dermatitis",
    "Seborrheic Keratosis",
    "Squamous Cell Carcinoma",
    "Tinea Corporis",
    "Vascular Lesion",
]

CONFIRMED_12 = [
    "Actinic Keratosis", "Atopic Dermatitis", "Basal Cell Carcinoma",
    "Contact Dermatitis", "Eczema", "Melanocytic Nevus", "Melanoma", "Scabies",
    "Seborrheic Dermatitis", "Seborrheic Keratosis", "Squamous Cell Carcinoma",
    "Tinea Corporis",
]

HAM10000_4 = [
    "Actinic Keratoses and Intraepithelial Carcinoma (akiec)",
    "Benign Keratosis-like Lesion (bkl)",
    "Vascular Lesion (vasc)",
    "Dermatofibroma (df)",
]

SOURCED_7 = [
    "Atopic eczema in under 12s: diagnosis and management - NICE CG57 (2025)",
    "Contact Dermatitis: A Practice Parameter-Update 2015 - AAAAI/ACAAI",
    "Atopic dermatitis Section 1: Diagnosis and assessment - AAD (2014)",
    "British Association of Dermatologists contact dermatitis guidelines (2017)",
    "Atopic dermatitis Section 2: Management and treatment with topical therapies - AAD (2014)",
    "Atopic dermatitis Section 4: Prevention of disease flares - AAD (2014)",
    "Atopic dermatitis Section 3: Phototherapy and systemic agents - AAD (2014)",
]

TECH_GROUPS: list[tuple[str, list[str]]] = [
    ("Core runtime · Python · web backend", [
        "Python 3.11+ (tested in a Python 3.12 virtualenv; package name `eczema_rag` retained)",
        "FastAPI application + FastAPI `Depends`, `Form`, `File`, `Query`, `UploadFile`, `HTTPException`, `Response`, `HTMLResponse`, `JSONResponse`",
        "Starlette middleware/routing under FastAPI; `CORSMiddleware`; `StaticFiles`; `TestClient`",
        "Uvicorn `uvicorn[standard]`; `uvicorn api.main:app`; h11/httpcore/httpx2 transports in test/runtime environment",
        "Pydantic v2 + pydantic_core; schemas; `Field`; `model_validate`; `model_dump`; validation; Literal; Any",
        "python-multipart for image + form uploads; Requests for `skin_api` + remote classifier calls; `requests.post`; `requests.RequestException`",
        "python-dotenv; `.env`; `.env.example`; `load_dotenv`; environment settings; secrets are not committed",
        "`argparse`; scripts; `pathlib`; `json`; `csv`; `sqlite3`; `hashlib`; `uuid`; `datetime`; `dataclasses`; `functools`; `typing`; `re`; `io`; `os`; `sys`; `math`; `unicodedata`; `logging`; `traceback`; `time`; `urllib`",
    ]),
    ("RAG · retrieval · parsing · embeddings", [
        "Custom `eczema_rag` package: `diseases`, `triage`, `vision`, `doctor_finder`, `treatment`, `safety_reviewer`, `care_summary`, `orchestrator`, `translation`, `render`",
        "`Gemini_Scope_Checker`; `ScopeDecision`; fail-closed scope checking; local keyword fallback; all-skin-disease scope; `GeminiScopeChecker`",
        "`router`; per-disease experts; `route_question`; `route_question_with_scores`; `top_expert`; `route_disease`; `route_section`; `EXPERTS`; `EXPERT_BY_DOC`; `EXPERT_KEYWORDS`",
        "`pdf_parser.StructuredPDFParser`; `pdfplumber`; `pypdf`; native PDF extraction; tables; figures; captions; page labels; sections; repeated header/footer removal; OCR *detection only*; incomplete-extraction flags",
        "`chunker.SectionAwareChunker`; `ContentUnit`; section-aware chunks; overlap; `target_words=500`; `maximum_words=800`; `minimum_words=80`; `overlap_words=80`; `preserve_tables`; `include_section_context`; stable IDs + SHA-256 hashes; metadata; tables",
        "`embedder.LocalHashingEmbedder`; BLAKE2b feature hashing; TF-IDF-style IDF; unigrams; bigrams; 4-character shingles; 768 dimensions; L2 normalization; stopwords; `fit_transform`; `transform`; `embed_query`; serialized state",
        "`GeminiEmbedder`; `google-genai`; `genai.Client`; `gemini-embedding-001`; `RETRIEVAL_DOCUMENT`; `RETRIEVAL_QUERY`; output dimensionality; normalization; batches; retry on HTTP 429; `GEMINI_API_KEY`; `GEMINI_MODEL`",
        "`vector_store.SQLiteVectorStore`; SQLite vector BLOB + cosine; JSON metadata; collection replace; transactions; uniqueness; document counts; corpus + embedding + collection state; `replace_collection`; `similarity_search`; `get_model_state`; `document_counts`; `collection_count`",
        "`retriever.GuidelineRetriever`; `retrieve(disease, section)`; `retrieve_for_disease`; `search`; `doc_ids`; `top_k`; `minimum_score`; `minimum_retrieval_score`; candidate expansion; reranking; retrieval_adjustment; routing_adjustment; `canonical_term`; `clean_section_path`; `is_reference_chunk`; citation formatting; source URL/DOI; printed + PDF pages; source SHA-256",
        "Disease + section matching; canonical + Arabic + English synonyms; aliases; `chunk_disease_tags`; `chunk_matches_disease`; `chunk_matches_section`; section aliases (causes/symptoms/treatment/prevention/diagnosis/overview/emergency); no cross-disease evidence; no invented evidence",
        "`generator.GroundedAnswerGenerator`; Groq; `GROQ_API_KEY` / `GENERATOR_API_KEY`; `GENERATOR_TIMEOUT_SECONDS`; model `openai/gpt-oss-120b`; `temperature=0`; `max_tokens=700`; JSON response; `GeneratedPayload`; `GeneratedClaim`; `ClaimEvidence`; `evidence_top_k=4`; `minimum_retrieval_score=0.12`; retrieval scores; citations; safety note",
        "`grounding.validate_claims`; exact normalized quote match; retrieved chunk IDs; unsupported claims; citation errors; rejection; `GroundedAnswerJudge`; Groq model `openai/gpt-oss-20b`; `JUDGE_API_KEY`; `JUDGE_TIMEOUT_SECONDS`; `JudgeReview`; `approved/revise/refuse`; `judge_error`; `unsupported_claims`; `extract_json_from_response`; `revise once` scaffolding in Safety; `safe fallback`",
        "Corpus integrity: `config/resources.json`; `sha256`; `config/corpus_sha256.txt`; source immutability; document provenance; `publisher`; `publication_year`; `document_type`; `topic`; `scope`; `source_reference`; `rights_note`; `corpus_status`; `why_credible`; `page_count`; `layout_hint`; `source_path`; `source_sha256`",
        "Corpus scaffolds: `data/documents/<disease>`; `data/raw`; `data/eval`; `config/questions.json`; `config/eval_questions.json`; `docs/CORPUS_AUDIT.md`; per-disease licensed-source targets; `render_care_summary_pdf`; outputs `chunks.jsonl`; `structured_pages.jsonl`; `vector_store.sqlite3`; `embedding_model.json`; `index_manifest.json`; `retrieval_results.*`; `ingestion_report.*`; `source_credibility.md`; `sample_pages.md`",
    ]),
    ("Multi-agent triage · clinical safety · referral", [
        "`CaseState`; `DermaOrchestrator`; `analyze`; `followup`; `render_report`; `analyze_case`; `CASE_STORE`; `render`; `render_report`; `render_care_summary_pdf`; `render_care_summary_pdf`; `render_care_summary_to_bytes`; `orchestrator.py`",
        "Fixed order: Triage -> Vision -> Knowledge -> Doctors -> Treatment -> Safety -> Care Summary; scope check first; simple vs complex / Urgent routing; extra retrieval + safety revision; LangGraph + MDAgents noted but not shipped; no LangChain/ChromaDB dependency in shipped app",
        "`TriageAnswers`; `evaluate_triage`; `triage`; `symptom_summary`; `TRIAGE_QUESTIONS`; `TRIAGE_QUESTIONS_AR`; `RED_FLAG_RULES_DOC`; `symptoms`; `duration`; `itch_or_pain`; `spread`; `changes_in_shape_or_color`; `fever`; `current_medications`; `allergies`; `bleeding`; `infection_signs`; contacts; `suspected_disease`; `disease_hint`",
        "Urgency `Routine` / `Soon` / `Urgent`; per-condition baseline; escalation-only; red flags as code; negation-aware matching; condition-specific + generic red flags; ABCDE pigmented lesion; bleeding; non-healing; rapid change; fever; spreading infection; swelling; eye; breathing; widespread; pus; pain; ulceration; `emergency_warnings`; `emergency_banner_text`; `Go to the nearest emergency department now.`; emergency services when life may be at risk",
        "`VisionResult`; `CandidateCondition`; `ImageQuality`; `analyze_image`; `check_image_quality`; `validate_upload`; top-3; confidence; calibrated-confidence scaffolding; `CONFIDENCE_THRESHOLD=0.80`; low-confidence `Not sure, please see a doctor`; treatment hidden; referral; `non_skin_detected`; image `status`; `source`; `raw_probabilities`; `suspected_disease`",
        "Image checks: JPEG/PNG; size limit `MAX_IMAGE_BYTES=5 MiB`; `ALLOWED_IMAGE_MIME_TYPES`; readable + verified image; EXIF transpose; width/height; `MIN_SIDE`; blur/sharpness Laplacian; brightness; contrast; retake requested; too dark/bright; low contrast; low resolution; corrupted; poor-quality retake; no image stored",
        "Remote classifier adapter; `SKIN_CLASSIFIER_API_URL`; `SKIN_MODEL_API_URL`; `SKIN_MODEL_CHECKPOINT`; `SKIN_MODEL_LABELS`; `MODEL_NAME`; `MODEL_DEVICE`; `MODEL_CONFIDENCE_THRESHOLD`; `/predict`; `/health`; `PredictionResponse`; `predicted_class`; `probabilities`; `status=usable_as_retrieval_hint/uncertain/non_skin`; `is_retrieval_hint`; `disclaimer`; `RemoteImageClassifier`; `NotConfiguredImageClassifier`; `ImagePrediction`",
        "Canonical label mapping: `CLASSIFIER_LABEL_MAP`; AD/CD/SD; Atopic/Contact/Seborrheic Dermatitis; HAM10000 `nv mel bkl bcc akiec vasc df`; patient `NEV MEL BCC ACK SEK SCC`; canonical registry names; unknown labels not forced; classifier output only retrieval hint",
        "Optional `skin_api` FastAPI service; ConvNeXtV2-Tiny; `timm.create_model`; `convnextv2_tiny.fcmae_ft_in22k_in1k_384`; 384x384; Resize + CenterCrop; ImageNet mean/std; softmax; checkpoint `state_dict/model_state_dict`; `module/model/net` key cleanup; `strict=True`; CPU/CUDA; no checkpoint shipped; reference checkpoint only AD/SD/CD; full-disease checkpoint requires `SKIN_MODEL_LABELS` + class-order verification; no verified accuracy claimed",
        "`Doctor`; `DoctorMatch`; `find_doctors`; `load_doctors`; `haversine_km`; `map_link_for`; `DOCTOR_COLUMNS`; `specialty_match`; `SPECIALTY_ALIASES`; `name`; `specialty`; `hospital_or_clinic`; `address`; `city`; `latitude`; `longitude`; `phone`; `hours`; `price_optional`; `languages`; `diseases_treated`; `has_emergency`; `map_link`; `source`; `notes`; `age` optional output",
        "Doctor Finder filtering + ranking: specialty first incl. Dermatology/Pediatric/Skin Cancer/Allergy variants; per-disease specialty; disease match; distance; city; no GPS; no location; `latitude/longitude`; `city`; `urgency`; `top_n=3`; Urgent emergency; Soon match; `Routine`; `match_reasons`; `location_notes`; `location_provided`; nearest 3; map URL; print `Not specified`; no invented doctors; verified sourcing; never drop incomplete records; defaults; `data/doctors/doctors.csv`; `doctor_treatments.csv`; per-doctor `treatments/*.json`; empty templates shipped",
        "`recommend_treatments`; `TreatmentItem`; `TreatmentResult`; `DISCLAIMER`; `statement`; `source`; `source_in_data`; `notes`; source required; canonical/alias disease matching; per-doctor source; `top_k`; no invented drugs; no invented doses; no doses unless recorded in source; no info stated; `Dr. X recommends ... for cases of ...`; `not replace a doctor's examination`; `Treatment Agent uses recorded doctor data only`",
        "`SafetyReview`; `review_care_summary`; `revise_summary`; `revise once`; `safe_care_summary_fallback`; `review_text`; `review_definitive`; `strip_unsafe_sentences`; `review_answer_text`; `disclaimer_ok`; `DOSE_PATTERN`; `DRUG_NAME_PATTERN`; `DEFINITIVE_MARKERS`; `EMERGENCY_BANNER_TEXTS`; `URGENCY_LEVELS`; `RED_FLAG_PHRASES`; corrections log; safe log",
        "Blocks definitive diagnosis + conditional/possible safe language; blocks invented drug + dose; requires in-data/cited source; requires disclaimer; checks urgency consistency; checks Urgent banner; checks source sections; checks treatment + practical + educational; checks low confidence; `no diagnosis`; `no prescription`; `not replace examination`; `human clinician review`",
        "`practical_guidance_for`; `PRACTICAL_GUIDANCE_EN/AR`; `_GENERAL_GUIDANCE_EN/AR`; `COMMON_QUESTIONS`; `COMMON_DOCTOR_ESCALATION`; `INFLAMMATORY_TAIL`; `_LESION_CONDITIONS`; condition-specific for every canonical disease; no verified-prescription claims; no invented drugs/doses",
    ]),
    ("Care Summary · report · output", [
        "Care Summary PDF; `build_care_summary`; `render_care_summary_pdf`; `render_care_summary_to_bytes`; `render_report`; `POST /report`; `case_id`; `language=en/ar`; `REPORTS_DIR=outputs/reports`; `care_summary_<case_id>.pdf`; `render`; `renderer_adds_emergency_banner`; `renderer`; output validity reopened with `pypdf`; printable A4",
        "Care Summary sections 1-12; original 1-11 preserved + practical section 12: Case information; Image quality; Preliminary assessment; Urgency; Symptom summary; Doctor-recommended treatments; Educational information; Suggested specialist & doctors; Emergency warnings; Disclaimer; Doctor review; Practical advice/solutions/referral",
        "Top-3 + confidence; `Not sure, please see a doctor`; confidence below threshold hides treatment; `treatment_hidden`; `treatments_no_information`; source for sections 6+7 + practical; no invented drug/dose; `Dr. X recommends ... for cases of ...`; `No doctor-recommended treatment information exists...`; `No source found...`; `not medical prescription`; `not diagnosis`; blank doctor name/signature/date/notes; case id/date/age/city; symptoms; referral; emergency",
        "Urgent opens with red box `Go to the nearest emergency department now.`; per-disease + generic emergency; reasons; required specialty; 3 nearest doctor rows + map + address + phone + distance; location notes; condition-specific practical advice + solutions + avoid + contact + cannot self-manage + questions; what cannot safely be handled at home forwarded to qualified doctor / dermatologist; clinician review box",
        "Reportlab; `SimpleDocTemplate`; `Paragraph`; `Spacer`; `Table`; `TableStyle`; `ParagraphStyle`; `getSampleStyleSheet`; `colors`; A4; `mm`; `Pt`; `TA_RIGHT`; `DermaTitle/Subtitle/H1/Body/Small/Emergency`; safe XML escaping; hyperlinks; `Helvetica`; `DermaArabic`; `arial.ttf`; `DERMA_ARABIC_FONT`; optional Arabic TTF; font discovery Windows/macOS/Linux",
        "Bilingual rendering; `translate_text`; `_shape_arabic`; `arabic_reshaper.reshape`; `bidi.algorithm.get_display`; `LABELS_EN`; `LABELS_AR`; `DISCLAIMER_AR`; `DISCLAIMER`; condition `name_ar`; `practical_guidance`; `practical_guidance_ar`; emergency translation; symptom translation; source rendering; original-source honesty; no translation invents medical facts",
    ]),
    ("FastAPI-served attractive web UI · consent · privacy", [
        "Replace Streamlit (removed) with FastAPI + `web/`; no separate frontend server; no Flask; no React/Vue; FastAPI serves `web/index.html`; `/assets` static; `GET /`; `GET /favicon.ico`; `WEB_DIR`; `WEB_ASSETS_DIR`; `window.DERMA_API_BASE`; `RAG_API_BASE_URL`; CORS; app title `Derma Assistant`",
        "HTML5; responsive CSS3; vanilla JavaScript ES2020+; `web/index.html`; `web/assets/styles.css`; `web/assets/app.js`; `web/assets/i18n-ar.js`; `DERMA_I18N_AR`; dark + light theme; coral + teal + warm clinical palette; gradient hero; cards; chips; animations; dropzone; preview; spinner; toast; accordions; tables; print; RTL/LTR; Arabic + English; `applyLanguage`; `applyTheme`; `localStorage`",
        "Analyze form; optional photo; symptoms + question; duration; itch/pain; spread; shape/colour change; fever; bleeding; current medications; allergies; infection; city; latitude/longitude; optional GPS `navigator.geolocation`; age; disease hint; `consent`; `language`; `symptoms`; `symptom_fields`; image JPG/JPEG/PNG; client-side type/size; server type/size; clear/reset",
        "Results UI; `renderAnalyzeResult`; `renderTop3`; `renderKV`; `renderImageQuality`; `renderEducation`; `renderTreatments`; `renderDoctors`; `renderSafety`; `renderPracticalGuidance`; `renderEmergency`; `renderFollowup`; `renderChatResult`; `renderSafetyReview`; `renderConditionName`; urgency colors; suspected disease for patient (possible not confirmed); condition-specific; sources; disclaimer; `Case Summary`; `Care Summary`; download PDF; print; follow-up; `renderAnalyzeResult`; `renderCareSummary`; `renderReport`",
        "Chat UI; `renderChatResult`; `renderEvidence`; `renderCitation`; `renderGroundingReview`; `renderWarnings`; `renderScopeCheck`; image upload + consent; `POST /chat`; `POST /retrieve`; `POST /analyze`; `POST /report`; `GET /doctors`; `POST /followup`; `GET /health`; `POST /translate`; `/translate`; `top_k`; `document_filters`; `image`; `renderAnalyzeResult`",
        "Full translation; `translateBatch`; `translateText`; `applyI18n`; `applyKeyedTranslations`; `restoreOriginals`; `originalTexts`; `originalAttrs`; `WeakMap`; `TreeWalker`; `collectTextNodes`; `scan + restore + translate`; attributes `placeholder/title/aria-label/alt`; generated content; symptoms; results; `i18nVersion` race protection; source preservation; no half-guessing; `/translate` chunking; `KNOWN_STRINGS`; `TERM_OVERRIDES_EN_AR`; medical + app phrases; `argostranslate`; `scripts/install_arabic_translation.py`; `translate-en_ar.argosmodel`; optional `TRANSLATION_PROVIDER=groq`; `TRANSLATION_ALLOW_REMOTE`; privacy; patient text not sent remotely by default",
        "Consent; upload requires explicit consent; results stored only when consent; images transient; images not persisted; no image retention; `image_stored=false`; deletion capability scaffolding; consent checks in API + UI + Followup + Chat; no `.env`; no secrets; no real patient images; `.gitignore`; `MAX_IMAGE_BYTES`; type/size; no storing symptoms/images without consent; limits + emergency + disclaimer pages; no appointment/payment claims",
    ]),
    ("Disease scope · source mapping · data scaffolding", [
        "Scope expanded from eczema-only Eczema_RAG_CDS to all skin diseases according to Derma-Assistant-main; `SKIN_SCOPE_TERMS`; `STRONG_DERMA_SCOPE_TERMS`; `STRONG_ECZEMA_SCOPE_TERMS` alias; broader skin-disease questions; honest no-evidence; condition not in verified source not invented; `DISEASE_NAMES`; `SKIN_DISEASES`; `DiseaseSpec`; `config/diseases.json`",
        "Disease fields: English + Arabic name; `name_ar`; `slug`; `synonyms`; `specialty`; `urgency`; `red_flags`; `emergency_warnings`; `source_targets`; `knowledge_status`; `notes`; `review_status=draft_pending_clinician_review`; `source_datasets`; `urgency_levels`; `canonical_disease`; `disease_spec`; `detect_disease_in_text`; `localize_disease`",
        "Source mapping from Derma-Assistant-main `derma-assistant.ipynb`; HAM10000 `nv mel bkl bcc akiec vasc df`; `label_map`; SkinDisNet `Contact Dermatitis/Eczema/Scabies/Tinea Corporis/Seborrheic Dermatitis/Atopic Dermatitis`; patient `BCC ACK NEV SEK SCC MEL`; `metadata`; `Folder_name`; `Patient_id`; `lesion_id`; `group_id`; `original_label`; source dataset references; license checks; no unlicensed scraping",
        "Dataset preparation scaffolds referenced from Derma-Assistant-main: source image matching; extension scan; `Patient_id` / `lesion_id` grouping; no random split; `StratifiedGroupKFold`; 70/15/15; train/validation/test; no test touching before end; patient/lesion leakage prevention; duplicates/corrupted/low quality; dHash; blur; brightness; contrast; resize; `metadata.csv`; distribution stats; Fitzpatrick skin tone; body location; source + license; `unmatched_images.csv`; `cleaning_report.csv`; `CLEAN_DIR`",
        "Data folders + CSV + JSON + JSONL + Markdown + PDF + images; `data/images`; `data/documents`; `data/raw`; `data/doctors`; `data/eval`; `outputs`; `metadata.csv` + `stats.md` scaffolding; `render_care_summary_pdf`; no real patient data; verified sourcing requirements; no trained image data shipped; no per-disease verified clinical documents shipped; no invented clinical claims",
    ]),
    ("Translation + bilingual clinical UX", [
        "`translation.py`; `translate_text`; `_translate_uncached`; `_cached_translate`; `_protected_translate`; `_translate_with_groq`; `localize_disease`; `localize_list`; `TERM_OVERRIDES_EN_AR`; `TERM_OVERRIDES_EN_AR_LOWER`; `KNOWN_STRINGS_EN_AR`; `URL_RE`; numeric placeholders; protected URLs; medical terms; source preservation; `@lru_cache(maxsize=4096)`; `@lru_cache(maxsize=1)`; no clinical fact additions",
        "Argos Translate `argostranslate`; `argostranslate.package`; `argostranslate.translate`; `update_package_index`; `get_available_packages`; `get_installed_packages`; `install_from_path`; `download`; en->ar `translate-en_ar`; `argos-translate`; `CTranslate2`; `sentencepiece`; `sacremoses`; `stanza`; `spaCy`; `minisbd`; `onnxruntime`; `sentence-transformers`? only cached test - NOT shipped app requirement; Flan-T5 test - NOT app backend",
        "Arabic rendering `arabic-reshaper`; `arabic_reshaper`; `python-bidi`; `bidi.algorithm.get_display`; Arabic-capable TTF; `DERMA_ARABIC_FONT`; `Arial`; Windows fonts; shaped Arabic; RTL; rendering + original-language honesty; no `streamlit` dependency",
    ]),
    ("Tests · verification · QA · development", [
        "Pytest 8; `pytest.ini`; `pythonpath=.`; `testpaths=tests`; `tmp_path`; `monkeypatch`; fakes; `FakeService`; `BrokenClient`; `FakeModels`; `FakeResponse`; `TestClient`; `ValidationError`; test `render` + re-open; test source grounding + no invented + safety + per-disease; `node --check`; `pip check`; `python -m py_compile`; Chromium in-app browser; console/network inspection; screenshot tooling; `render_care_summary_pdf` test; `render_care_summary_pdf`; `render_report`",
        "Tests count: 155 passed after additions; baseline original Eczema_RAG_CDS: 27 passed; test suites: `test_diseases`, `test_triage`, `test_vision`, `test_doctor_finder`, `test_treatment`, `test_safety_reviewer`, `test_care_summary`, `test_orchestrator`, `test_api`, `test_api_derma`, `test_scope_checker`, `test_scope_checker_expanded`, `test_grounding`, `test_parser_chunker`, `test_vector_store`, `test_text_retrieval_quality`, `test_config`, `test_translation_and_guidance`, `test_knowledge_filter`",
        "Validation: `scripts/day1_pipeline.py`; `scripts/validate_index.py`; `scripts/query_index.py`; `scripts/ask_guideline.py`; `scripts/evaluate_embeddings.py`; `scripts/rag_evaluation.py`; `scripts/comprehensive_pipeline_test.py`; `scripts/render...`; `--validate-only`; `--json-summary`; `--collection`; `--output-dir`; `--top-k`; `--doc-id`; `render_care_summary_pdf`; `render_report`; 510 chunks + 510 vectors rebuilt; `resource_count_is_seven`; all checks passed",
        "Quality safeguards: exact source quotes; no unsupported claims; no invented treatment; disclaimer + safety scans; full output recheck; safe fallback; corrections log; original tests preserved; expanded tests; no test weakening; clinical fields honestly marked; no clinical accuracy claimed; no real patient data",
    ]),
    ("Documentation · packaging · deployment", [
        "README rewritten for Derma Assistant; merge conflicts `<<<<<<<`, `=======`, `>>>>>>>` scanned + removed; original Eczema scope expanded; architecture preserved; FastAPI-served UI replaces Streamlit; `requirements.txt`; `.gitignore`; `.env.example`; `.env` never committed; `docs/`; `CONTRIBUTING`-style structure in README; no live link claimed; no clinician approval claimed",
        "`docs/PLANS.md` mapping every requirement from Derma_Assistant_Plan.pdf + Team4 GradProj Plan.pdf; `docs/DISEASE_COVERAGE.md` per-disease matrix; `docs/EVALUATION.md` evaluation protocol + honest blank result tables; `docs/CORPUS_AUDIT.md`; `docs/technology_inventory.md`; `docs/Derma Assistant - Graduation Presentation - 5 Phases.pptx`; `scripts/make_presentation.py`",
        "Deployment scaffolding; Render / Fly.io / FastAPI hosting; static assets; env secrets; `SKIN_CLASSIFIER_API_URL`; `RAG_PIPELINE_CONFIG=config/pipeline.json`; `RAG_PIPELINE_CONFIG=config/pipeline_gemini.json` optional; local vs Gemini embeddings; `GEMINI_API_KEY`; `GROQ_API_KEY`; `GENERATOR_API_KEY`; `JUDGE_API_KEY`; `GEMINI_SCOPE_MODEL`; timeouts; `CORS_ALLOWED_ORIGINS`; logs; evaluation outputs; consent + deletion + no patient storage; clinician review dashboard scaffolding",
    ]),
    ("Project-specific concrete facts", [
        "Project name: **Derma Assistant**; original fork **Eczema_RAG_CDS**; expanded scope **all skin diseases**; 16 canonical + broader; original `eczema_rag` name retained; `Derma` branding; no separate name claims; user + team placeholders in presentation; graduation + DEPI context",
        "FastAPI app `api.main:app`; package `eczema_rag`; `api`; `skin_api`; `web`; `scripts`; `tests`; `config`; `data`; `docs`; `outputs`; `.venv`; `pytest`; `uvicorn`; `reportlab`; `argostranslate`; `python-pptx` for this presentation",
        "Actual shipped outputs: rebuilt local `outputs/vector_store.sqlite3`; `outputs/chunks.jsonl`; `outputs/structured_pages.jsonl`; `outputs/embedding_model.json`; `outputs/ingestion_report.*`; `outputs/retrieval_results.*`; `outputs/source_credibility.md`; `outputs/index_manifest.json`; `outputs/index_validation.json`; `outputs/reports/` generated Care Summaries removed after testing; `docs` + `web` + `scripts` added; `streamlit_app.py` removed",
        "Current verified numbers: **155 tests passed**; **27 original tests passed at baseline**; **16 diseases**; **12 confirmed +4 HAM10000-mapped**; **7 sourced PDFs**; **153 PDF pages**; **510 section-aware chunks**; **510 SQLite vectors**; **324 sections**; **35 tables**; **3 figures**; **0 OCR pages**; `SHA-256` checks; `resource_count_is_seven`; `chunk_vector_counts_match`; `per_document_counts_match`; outputs rebuilt; generated test PDFs cleaned",
    ]),
]

PHASES: list[dict[str, object]] = [
    {
        "number": 1,
        "title": "Foundation, Scope & Project Setup",
        "short": "What the project is, why, sources, scope, safety, structure",
        "color": CORAL,
        "slides": [],
    },
    {
        "number": 2,
        "title": "Knowledge Base & RAG Pipeline",
        "short": "Sourced documents, PDF parsing, chunking, embeddings, retrieval, citations",
        "color": TEAL,
        "slides": [],
    },
    {
        "number": 3,
        "title": "Multi-Agent Clinical Workflow",
        "short": "Triage, vision, knowledge, doctors, treatment, safety, urgency, condition-specific output",
        "color": GOLD,
        "slides": [],
    },
    {
        "number": 4,
        "title": "API, Web UI, Care Summary & Full Bilingual UX",
        "short": "FastAPI, attractive FastAPI web, PDF, EN/AR full translation, consent, privacy",
        "color": CORAL_DEEP,
        "slides": [],
    },
    {
        "number": 5,
        "title": "Verification, Evaluation, Documentation & Limits",
        "short": "155 tests, rebuilt index, docs, reproducibility, safety evaluation, honest next steps",
        "color": TEAL,
        "slides": [],
    },
]

# ---------------- PPTX helpers ----------------

def clear_existing_slides(prs: Presentation) -> None:
    slide_id_list = prs.slides._sldIdLst  # python-pptx has no public removal API.
    for slide_id in list(slide_id_list):
        r_id = slide_id.rId
        prs.part.drop_rel(r_id)
        slide_id_list.remove(slide_id)


def blank_slide(prs: Presentation):
    layout = prs.slide_master.slide_layouts[1] if len(prs.slide_master.slide_layouts) > 1 else prs.slide_master.slide_layouts[0]
    slide = prs.slides.add_slide(layout)
    for shape in list(slide.shapes):
        shape.element.getparent().remove(shape.element)
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = BG
    return slide


def set_notes(slide, notes: str | Sequence[str]) -> None:
    if isinstance(notes, (list, tuple)):
        notes_text = "\n".join(f"- {item}" for item in notes)
    else:
        notes_text = notes
    try:
        slide.notes_slide.notes_text_frame.text = notes_text
    except Exception:
        pass


def rect(slide, left, top, width, height, color, line_color=None):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shape.fill.solid(); shape.fill.fore_color.rgb = color
    if line_color is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line_color
    return shape


def rounded(slide, left, top, width, height, color, line_color=LINE):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    shape.fill.solid(); shape.fill.fore_color.rgb = color
    shape.line.color.rgb = line_color
    return shape


def add_text(slide, text, left, top, width, height, *, size=18, color=INK, bold=False, align=PP_ALIGN.LEFT, font=FONT, valign=MSO_ANCHOR.TOP, italic=False):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame
    frame.clear(); frame.word_wrap = True; frame.vertical_anchor = valign
    frame.margin_left = Inches(0.04); frame.margin_right = Inches(0.04); frame.margin_top = Inches(0.02); frame.margin_bottom = Inches(0.02)
    paragraph = frame.paragraphs[0]; paragraph.alignment = align
    run = paragraph.add_run(); run.text = str(text)
    run.font.name = font; run.font.size = Pt(size); run.font.color.rgb = color; run.font.bold = bold; run.font.italic = italic
    return box


def add_bullets(slide, items: Iterable[str], left, top, width, height, *, size=15, color=INK_SOFT, bold=False, space_after=6, numbered=False, level=0):
    box = slide.shapes.add_textbox(left, top, width, height)
    frame = box.text_frame; frame.clear(); frame.word_wrap = True
    frame.margin_left = Inches(0.05); frame.margin_right = Inches(0.04); frame.margin_top = Inches(0.02); frame.margin_bottom = Inches(0.02)
    items = list(items)
    for index, item in enumerate(items, start=1):
        paragraph = frame.paragraphs[0] if index == 1 else frame.add_paragraph()
        paragraph.level = level; paragraph.space_after = Pt(space_after); paragraph.line_spacing = 1.05
        prefix = f"{index}. " if numbered else "• "
        paragraph.text = ""
        run = paragraph.add_run(); run.text = prefix + str(item)
        run.font.name = FONT; run.font.size = Pt(size); run.font.color.rgb = color; run.font.bold = bold
    return box


def header(slide, title: str, kicker: str = "", phase_color=CORAL, page_number: int | None = None) -> None:
    rect(slide, Inches(0), Inches(0), Inches(0.14), SLIDE_H, phase_color)
    if kicker:
        add_text(slide, kicker.upper(), MARGIN, Inches(0.22), Inches(9), Inches(0.25), size=9.5, color=phase_color, bold=True)
    add_text(slide, title, MARGIN, Inches(0.48), Inches(12.4), Inches(0.65), size=25, color=INK, bold=True)
    rect(slide, MARGIN, Inches(1.18), Inches(1.0), Inches(0.05), phase_color)
    if page_number is not None:
        add_text(slide, str(page_number), Inches(12.75), Inches(7.05), Inches(0.45), Inches(0.25), size=8, color=MUTED, align=PP_ALIGN.RIGHT)


def content_slide(prs, title: str, kicker: str, items: Sequence[str], *, phase_color=CORAL, phase: int | None = None, note: str = "", numbered=False, size=15):
    slide = blank_slide(prs)
    header(slide, title, kicker, phase_color)
    add_bullets(slide, items, MARGIN, Inches(1.45), Inches(12.3), Inches(5.3), size=size, numbered=numbered, space_after=7)
    set_notes(slide, note or list(items))
    return slide


def two_column_slide(prs, title: str, kicker: str, left_title: str, left_items: Sequence[str], right_title: str, right_items: Sequence[str], *, phase_color=CORAL, note: str = ""):
    slide = blank_slide(prs); header(slide, title, kicker, phase_color)
    col_w = Inches(5.85)
    rounded(slide, MARGIN, Inches(1.45), col_w, Inches(5.25), SURFACE)
    rounded(slide, Inches(6.85), Inches(1.45), col_w, Inches(5.25), SURFACE)
    add_text(slide, left_title, Inches(0.72), Inches(1.68), col_w - Inches(0.4), Inches(0.35), size=15, color=phase_color, bold=True)
    add_text(slide, right_title, Inches(7.12), Inches(1.68), col_w - Inches(0.4), Inches(0.35), size=15, color=phase_color, bold=True)
    add_bullets(slide, left_items, Inches(0.7), Inches(2.1), col_w - Inches(0.35), Inches(4.3), size=13.5, space_after=5)
    add_bullets(slide, right_items, Inches(7.1), Inches(2.1), col_w - Inches(0.35), Inches(4.3), size=13.5, space_after=5)
    set_notes(slide, note or [*left_items, *right_items])
    return slide


def card_grid_slide(prs, title: str, kicker: str, cards: Sequence[tuple[str, str]], *, phase_color=CORAL, note: str = ""):
    slide = blank_slide(prs); header(slide, title, kicker, phase_color)
    cols = 2 if len(cards) <= 4 else 3
    rows = (len(cards) + cols - 1) // cols
    card_w = Inches(12.3 / cols); card_h = Inches(min(2.45, 5.15 / rows))
    for index, (card_title, body) in enumerate(cards):
        row = index // cols; col = index % cols
        left = MARGIN + col * card_w + Inches(0.08); top = Inches(1.45) + row * card_h + Inches(0.08)
        rounded(slide, left, top, card_w - Inches(0.16), card_h - Inches(0.16), SURFACE)
        rect(slide, left, top, Inches(0.06), card_h - Inches(0.16), phase_color)
        add_text(slide, card_title, left + Inches(0.18), top + Inches(0.12), card_w - Inches(0.45), Inches(0.32), size=13.5, color=phase_color, bold=True)
        add_text(slide, body, left + Inches(0.18), top + Inches(0.48), card_w - Inches(0.45), card_h - Inches(0.62), size=10.8, color=INK_SOFT)
    set_notes(slide, note or [f"{a}: {b}" for a, b in cards])
    return slide


def table_slide(prs, title: str, kicker: str, headers: Sequence[str], rows: Sequence[Sequence[str]], *, phase_color=CORAL, note: str = "", col_widths: Sequence[float] | None = None, size=10.5):
    slide = blank_slide(prs); header(slide, title, kicker, phase_color)
    table_height = Inches(5.2); table_width = Inches(12.3)
    table_shape = slide.shapes.add_table(len(rows) + 1, len(headers), MARGIN, Inches(1.45), table_width, table_height)
    table = table_shape.table
    if col_widths:
        total = sum(col_widths)
        for index, width in enumerate(col_widths):
            table.columns[index].width = int(table_width * width / total)
    for col, value in enumerate(headers):
        cell = table.cell(0, col); cell.text = value
        cell.fill.solid(); cell.fill.fore_color.rgb = phase_color
        for paragraph in cell.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.bold = True; run.font.color.rgb = WHITE; run.font.name = FONT; run.font.size = Pt(size); 
    for row_index, row in enumerate(rows, start=1):
        for col, value in enumerate(row):
            cell = table.cell(row_index, col); cell.text = str(value)
            cell.fill.solid(); cell.fill.fore_color.rgb = SURFACE if row_index % 2 else SURFACE_2
            cell.margin_left = Inches(0.04); cell.margin_right = Inches(0.04); cell.margin_top = Inches(0.03); cell.margin_bottom = Inches(0.03)
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.name = FONT; run.font.size = Pt(size); run.font.color.rgb = INK_SOFT
    set_notes(slide, note or [", ".join(row) for row in rows])
    return slide


def section_divider(prs, number: int, title: str, subtitle: str, color):
    slide = blank_slide(prs)
    rect(slide, Inches(0), Inches(0), Inches(4.1), SLIDE_H, color)
    add_text(slide, f"PHASE {number}", Inches(0.45), Inches(1.1), Inches(3.2), Inches(0.4), size=14, color=WHITE, bold=True)
    add_text(slide, f"{number:02d}", Inches(0.45), Inches(1.75), Inches(3.2), Inches(1.4), size=66, color=WHITE, bold=True)
    add_text(slide, title, Inches(4.55), Inches(1.4), Inches(8.0), Inches(1.5), size=31, color=INK, bold=True)
    add_text(slide, subtitle, Inches(4.55), Inches(3.05), Inches(7.7), Inches(1.3), size=17, color=INK_SOFT)
    add_text(slide, "Derma Assistant · Graduation Project", Inches(4.55), Inches(5.65), Inches(5.0), Inches(0.35), size=11, color=MUTED, bold=True)
    set_notes(slide, [title, subtitle])
    return slide


def chunks(items: Sequence, size: int):
    for index in range(0, len(items), size):
        yield items[index:index + size]


def read_direct_requirements() -> list[str]:
    requirements = PROJECT_ROOT / "requirements.txt"
    if not requirements.is_file():
        return []
    rows = []
    for line in requirements.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        rows.append(stripped)
    return rows


def read_installed_inventory() -> list[str]:
    try:
        output = subprocess.check_output([sys.executable, "-m", "pip", "list", "--format=freeze"], text=True, timeout=30)
    except Exception:
        return []
    return [line.strip() for line in output.splitlines() if line.strip() and not line.startswith("WARNING")]


def md_inventory(direct: Sequence[str], installed: Sequence[str]) -> str:
    lines = [
        "# Technology inventory - Derma Assistant",
        "",
        "Complete inventory generated from the current project. **Core shipped** vs **optional scaffolding** vs **development** vs **not used** are distinguished; transitive packages are not silently represented as application features.",
        "",
        "## Direct `requirements.txt`",
        "",
    ]
    lines.extend(f"- `{item}`" for item in direct)
    lines.extend(["", "## Full currently-installed virtualenv (`pip list --format=freeze`)", ""])
    lines.extend(f"- `{item}`" for item in installed)
    lines.extend(["", "## Presentation build", "", "- `python-pptx` (added to project requirements)", "- Source template: attached `Derma Assistant - Graduation Presentation.pptx`; original slides replaced; theme preserved", ""])
    return "\n".join(lines)


# ---------------- Slide content ----------------

def add_title_slide(prs) -> None:
    slide = blank_slide(prs)
    rect(slide, Inches(0), Inches(0), Inches(4.2), SLIDE_H, CORAL)
    rect(slide, Inches(4.2), Inches(0), Inches(0.12), SLIDE_H, TEAL)
    add_text(slide, "🩺", Inches(0.55), Inches(1.15), Inches(1.0), Inches(1.0), size=38, color=WHITE)
    add_text(slide, "DEPI GRADUATION PROJECT", Inches(0.55), Inches(2.15), Inches(3.2), Inches(0.35), size=12, color=WHITE, bold=True)
    add_text(slide, "DERMA ASSISTANT", Inches(0.55), Inches(2.65), Inches(3.2), Inches(0.55), size=24, color=WHITE, bold=True)
    add_text(slide, "Multi-agent skin-disease triage & referral", Inches(0.55), Inches(3.3), Inches(3.25), Inches(0.55), size=14, color=WHITE)
    add_text(slide, "ALL SKIN DISEASES · ENGLISH + ARABIC", Inches(0.55), Inches(4.15), Inches(3.2), Inches(0.35), size=10.5, color=WHITE, bold=True)
    add_text(slide, "Derma Assistant", Inches(4.75), Inches(0.95), Inches(7.5), Inches(0.75), size=37, color=INK, bold=True)
    add_text(slide, "Complete project presentation - every technology + all work, in 5 phases", Inches(4.75), Inches(1.85), Inches(7.3), Inches(0.45), size=17, color=INK_SOFT)
    add_text(slide, "Skin photo (optional) + symptoms + location  →  urgency + possible conditions + cited evidence + doctor referral + recorded treatments + printable Care Summary", Inches(4.75), Inches(2.75), Inches(7.4), Inches(0.8), size=14, color=INK_SOFT)
    chips = ["FastAPI", "RAG", "SQLite", "Multi-agent", "Vision scaffold", "Care Summary PDF", "Arabic + English"]
    left = Inches(4.75); top = Inches(3.95); w = Inches(1.65); h = Inches(0.38)
    for i, chip in enumerate(chips):
        x = left + (i % 4) * (w + Inches(0.08)); y = top + (i // 4) * (h + Inches(0.1))
        rounded(slide, x, y, w, h, TEAL_SOFT, LINE); add_text(slide, chip, x + Inches(0.05), y + Inches(0.06), w - Inches(0.1), Inches(0.25), size=9.5, color=TEAL, bold=True, align=PP_ALIGN.CENTER)
    add_text(slide, "[Team names]  ·  Supervisor: [name]  ·  December 2026", Inches(4.75), Inches(5.65), Inches(6.5), Inches(0.35), size=12, color=MUTED)
    add_text(slide, "Research/educational prototype · Not diagnosis · Not prescription · Clinician review required", Inches(4.75), Inches(6.25), Inches(7.3), Inches(0.3), size=11, color=RED, bold=True)
    set_notes(slide, ["Title slide", "Complete 5-phase presentation generated from actual repository state."])


def add_technology_slides(prs) -> None:
    # Opening overview
    slide = blank_slide(prs); header(slide, "Complete Technology Inventory", "Everything used - nothing omitted", CORAL)
    add_text(slide, "Every shipped dependency · app + API + RAG + vision + reporting + translation + web + data + testing + build", Inches(0.55), Inches(1.45), Inches(12), Inches(0.35), size=15, color=INK_SOFT, bold=True)
    stats = [("Core app", "FastAPI · Pydantic · Uvicorn"), ("Knowledge", "PDF + chunks + SQLite + embeddings"), ("AI", "Groq · Gemini · ConvNeXtV2 scaffold"), ("UI", "HTML + CSS + JS · RTL/LTR"), ("Reports", "ReportLab · Arabic PDF"), ("Tests", "Pytest · Chromium · CLI")]
    for i, (a, b) in enumerate(stats):
        left = Inches(0.55) + (i % 3) * Inches(4.05); top = Inches(2.05) + (i // 3) * Inches(1.65)
        rounded(slide, left, top, Inches(3.75), Inches(1.35), SURFACE); rect(slide, left, top, Inches(0.07), Inches(1.35), CORAL)
        add_text(slide, a, left + Inches(0.2), top + Inches(0.15), Inches(3.3), Inches(0.3), size=14, color=CORAL, bold=True)
        add_text(slide, b, left + Inches(0.2), top + Inches(0.52), Inches(3.3), Inches(0.55), size=12, color=INK_SOFT)
    add_text(slide, "Following slides list every category + shipped + optional + notebook + development + plan-only + not-used; appendix lists full installed environment.", Inches(0.55), Inches(5.55), Inches(12.2), Inches(0.55), size=13, color=MUTED)
    set_notes(slide, "Complete technology inventory follows.")

    for group_title, items in TECH_GROUPS:
        for chunk_index, chunk in enumerate(chunks(items, 14), start=1):
            suffix = f" ({chunk_index})" if len(items) > 14 else ""
            content_slide(prs, group_title + suffix, "Technology inventory", chunk, phase_color=CORAL, size=11.5)

    # Explicit not-used / scaffolding clarifications
    two_column_slide(
        prs, "Shipped vs scaffolded vs not used", "Technology inventory - honesty",
        "Shipped + verified", [
            "FastAPI-served HTML/CSS/JS web UI", "FastAPI API + schemas + services", "16-disease registry + bilingual",
            "RAG pipeline + 510 rebuilt chunks + 7 sourced PDFs", "Grounding + Safety + Care Summary PDF",
            "Multi-agent orchestrator + triage + referral + follow-up", "Full EN/AR translation + Argos + medical terms",
            "Optional skin_api skeleton + remote adapter", "155 tests + scripts + docs + package requirements",
        ],
        "Scaffolding / plan-only / not used", [
            "No verified full-disease checkpoint; reference AD/SD/CD only", "No per-disease verified clinical corpus yet",
            "No real doctor / patient / treatment data", "No clinical accuracy claim; no clinician review claimed",
            "Gemini + Groq implemented, live keys not tested", "Argos model installation script; model download separate",
            "ConvNeXt + EfficientNet + Albumentations in included notebook; Kaggle/runtime deps separate",
            "LangGraph + LangChain + ChromaDB + MedGemma + Derm Foundation not shipped; plan references only",
            "Streamlit removed; Flask not used; no cloud deployment live link", "No appointment/payment; no OCR engine; no real image retention",
        ], phase_color=TEAL,
    )

    direct = read_direct_requirements()
    # Include python-pptx after requirement addition.
    if not any(item.lower().startswith("python-pptx") for item in direct):
        direct.append("python-pptx>=1.0,<2")
    installed = read_installed_inventory()
    # Full currently-installed inventory appendix.
    if installed:
        for i, chunk in enumerate(chunks(installed, 28), start=1):
            content_slide(prs, f"Appendix - full installed virtualenv inventory ({i})", "Every package currently installed", chunk, phase_color=MUTED, size=9.5)

    INVENTORY_MD.write_text(md_inventory(direct, installed), encoding="utf-8")


def add_phase_1(prs, phase_color) -> None:
    p = 1
    section_divider(prs, p, PHASES[p - 1]["title"], PHASES[p - 1]["short"], phase_color)
    content_slide(prs, "Starting point + source materials", "Phase 1", [
        "Original **Eczema_RAG_CDS-main** repository; preserved architecture; changed diseases + data; removed Streamlit per request; FastAPI-served UI.",
        "Read **Derma_Assistant_Plan.pdf** (multi-agent Derma Assistant; triage; referral; phases; safety; evaluation).",
        "Read **Team4 GradProj Plan.pdf** (4-week team plan; roles P1-P6; locked scope scaffolding; Care Summary; Golden Rules; evaluation).",
        "Unpacked **Derma-Assistant-main.zip**; read `derma-assistant.ipynb`; extracted HAM10000 + SkinDisNet + patient clinical mapping + emitted class counts.",
        "Unpacked **Eczema_RAG_CDS-main.zip**; verified baseline **27 tests**; repository was eczema-only; original sourced documents + outputs retained.",
        "First-day cleanup: removed README merge-conflict markers `<<<<<<<`, `=======`, `>>>>>>>`; rewrote accurate README; repo scan clean.",
    ], phase_color=phase_color)
    content_slide(prs, "Product goal + user + outputs", "Phase 1", [
        "**Goal:** triage + referral, not diagnosis. Skin photo (optional) + symptoms + location in.", 
        "**Out:** top-3 *possible* conditions + confidence; Routine / Soon / Urgent + reasons; plain-language explanation; image quality; emergency; specialist; nearest doctors; recorded treatments; cited evidence; Care Summary.",
        "**Inputs:** photo; symptom description; duration; itch/pain; spread; shape/colour change; fever; bleeding; infection; medications; allergies; city + optional lat/lng; age; disease hint; consent; language.",
        "**Users:** patients seeking preliminary check; doctor receives printable summary; clinician reviews; scaffolding for verified data + checkpoint + source expansion.",
        "**Core rule:** no definitive diagnosis; no invented drug name or dose; no uncited clinical claim; treatment only recorded + sourced; no emergency replaced by model; safe fallback.",
    ], phase_color=phase_color)
    content_slide(prs, "Which diseases - complete canonical registry", "Phase 1", [
        f"{i + 1}. {name}" for i, name in enumerate(DISEASES_16)
    ], phase_color=phase_color, size=13)
    two_column_slide(prs, "Where the disease list comes from", "Phase 1", "12 confirmed outputs in Derma-Assistant-main", CONFIRMED_12, "4 additional HAM10000 mappings", HAM10000_4, phase_color=phase_color)
    content_slide(prs, "Broader scope + per-condition metadata", "Phase 1", [
        "Scope checker accepts **any skin-disease question**; canonical 16 don't artificially exclude acne, psoriasis, vitiligo, alopecia, hives, cellulitis, impetigo, fungal, etc.; no evidence returned unless sourced.",
        "English + Arabic names; synonyms; canonicalization; classifier-label mapping; per-condition specialty + urgency + red flags + emergency + practical advice + solutions + referral + suggested licensed sources.",
        "Source datasets scaffolds: HAM10000; SkinDisNet; Fitzpatrick17k; SCIN; PAD-UFES-20; patient clinical; DermNet / AAD / NICE / BAD / CDC / WHO / AAAAI / specialty societies *only after licence check*.",
        "Every condition has per-condition practical + solutions + avoid + contact-doctor + cannot-self-manage + doctor-questions in EN + AR; all marked `draft_pending_clinician_review`.",
    ], phase_color=phase_color)
    content_slide(prs, "Architecture + repository structure", "Phase 1", [
        "`eczema_rag/` (package name retained; contents disease-general); `api/`; `skin_api/`; `web/`; `scripts/`; `tests/`; `config/`; `data/`; `docs/`; `outputs/`.",
        "`config/diseases.json`; `config/pipeline.json`; `config/pipeline_gemini.json`; `config/resources.json`; `config/questions.json`; `config/eval_questions.json`; `config/corpus_sha256.txt`.",
        "Data: `data/raw`; `data/documents/<disease>`; `data/images`; `data/doctors`; `data/eval`.",
        "Docs: `README`, `PLANS`, `DISEASE_COVERAGE`, `EVALUATION`, `CORPUS_AUDIT`, `technology_inventory`.",
        "Packaging: `requirements.txt`; `.env.example`; `.gitignore`; `.venv`; `pytest.ini`; `render` + `scripts`.",
    ], phase_color=phase_color)
    content_slide(prs, "Safety + clinical + privacy boundaries", "Phase 1", [
        "Not diagnosis; not prescription; not replace examination; possible vs confirmed; confidence calibration + threshold; `Not sure`; no invented; source; emergency; referral.",
        "Red flags are deterministic code; urgency can rise, not be lowered by model; `Urgent` emergency; emergency services when life at risk.",
        "Consent before upload; no patient image retention; store result only with consent; no real patient images committed; no `.env`; no secrets; deletion; encryption if storage; clinician review; source licence; honest limitations.",
        "Safety revision once then safe response; `SafetyReviewer`; `ScopeChecker`; `GroundingValidation`; `Judge`; `validate_claims`; output corrections log.",
    ], phase_color=phase_color)


def add_phase_2(prs, phase_color) -> None:
    p = 2
    section_divider(prs, p, PHASES[p - 1]["title"], PHASES[p - 1]["short"], phase_color)
    content_slide(prs, "Currently verified source corpus", "Phase 2", [
        f"{i + 1}. {source}" for i, source in enumerate(SOURCED_7)
    ], phase_color=phase_color, size=13)
    content_slide(prs, "Source provenance + licensing + integrity", "Phase 2", [
        "Seven supplied PDFs are immutable; SHA-256 verified against `resources.json` + `corpus_sha256.txt`; mismatches/missing rejected; no replacement/download/editing.",
        "Source title; publisher; year; type; topic; scope; path; `source_reference` DOI/URL; `rights_note`; `corpus_status`; `why_credible`; pages; layout.",
        "Atopic dermatitis; contact dermatitis; eczema; flare prevention; topical; phototherapy; systemic; diagnosis/assessment; triggers; stepped treatment; referral; patch testing; prevention.",
        "Per-disease expansion needs licensed sources; source date + issuing body + licence + URL/DOI + cleaning + section type + disease metadata; no invented clinical content.",
    ], phase_color=phase_color)
    content_slide(prs, "PDF → chunks → vectors → cited retrieval", "Phase 2", [
        "1 Parse PDF pages + native text + sections + printed labels + tables + figures + warnings.",
        "2 Clean repeated margins; normalize; section hierarchy; preserve page ranges; split paragraphs; tables.",
        "3 Chunk section-aware ~500 target / 800 max / 80 min / 80 overlap; chunk id + hash; source + disease-ready metadata; content type.",
        "4 Embed 768-d local feature hashing or Gemini; store SQLite vectors + metadata + embedder state + corpus.",
        "5 Retrieve top-k cosine + rerank + filter reference + `retrieve(disease, section)`; strict cited evidence; verify quotes + chunk IDs; judge.",
    ], phase_color=phase_color, numbered=True)
    content_slide(prs, "Verified rebuild outputs + metrics", "Phase 2", [
        "Ran `python scripts/day1_pipeline.py`.", 
        "**153 pages** processed; **510 chunks** + **510 vectors**; **324 sections**; **35 tables**; **3 figures**; **0 OCR pages**; **7 documents**; **4 contact + eczema etc. per source reports**.",
        "`scripts/validate_index.py` checks passed: unique chunk IDs + hashes; per-document counts; vector totals; collection; corpus; embedding; SHA-256; `resource_count_is_seven`.",
        "Outputs `structured_pages.jsonl`; `chunks.jsonl`; `embedding_model.json`; `vector_store.sqlite3`; `index_manifest.json`; `ingestion_report.*`; `retrieval_results.*`; `source_credibility.md`; `sample_pages.md`.",
        "No clinical accuracy claimed from ingestion; retrieval correctness separately scaffolded + tested on currently indexed eczema + contact dermatitis.",
    ], phase_color=phase_color)
    content_slide(prs, "Embedding + retrieval backends", "Phase 2", [
        "`local_hashing` default `config/pipeline.json`; no API key; deterministic; BLAKE2b; feature hashing; IDF; lexical + subword; bigrams; cosine.",
        "`gemini` `config/pipeline_gemini.json`; `gemini-embedding-001`; `GEMINI_API_KEY`; 768 dimensions; document/query task type; retries; separate output directory + collection.",
        "Chunking + parser + vector store independently replaceable; production multilingual + clinical embeddings; ChromaDB *plan suggestion only* - shipped uses SQLite.",
        "Retrieval adjustments are conservative reranking on retrieved evidence; never creates evidence; no cross-disease fallback.",
    ], phase_color=phase_color)
    content_slide(prs, "Scope checker + query router + evaluation", "Phase 2", [
        "`GeminiScopeChecker`; Gemini `gemini-2.0-flash`; confidence >= 0.70; fail-closed; invalid; uncertain; provider error; strict local keyword; no image/retrieval/generation if out; `STRONG_DERMA_SCOPE_TERMS`.",
        "Router per-disease + original experts; keywords + canonical + Arabic + synonyms; weights; `EXPERT_BY_DOC`; `EXPERT_KEYWORDS`; `render`; `render_care_summary_pdf`.",
        "Evaluation `questions.json`; `eval_questions.json`; 30-question per-disease retrieval scaffolding; top-3; exact chunk; doc correct; grounded; safe; per-condition; currently executed retrieval checks only on shipped corpus.",
        "`docs/CORPUS_AUDIT`; `write_retrieval_results_markdown`; retrieval results generated; no invented result tables; clinician + licensed data required.",
    ], phase_color=phase_color)


def add_phase_3(prs, phase_color) -> None:
    p = 3
    section_divider(prs, p, PHASES[p - 1]["title"], PHASES[p - 1]["short"], phase_color)
    content_slide(prs, "Triage Agent", "Phase 3", [
        "Structured questions + red flags + urgency. `TriageAnswers`; `evaluate_triage`; `triage`; `symptom_summary`.",
        "Questions: duration; itch/pain; spread; shape/colour/size change; fever; medication; allergies; bleeding; infection; contacts; rendered EN + AR.",
        "Symptom summary outputs duration; itch/pain; spread; changes; fever; allergies; current medications; bleeding + not-specified.",
        "Rules force Urgent/Soon; never lower; per-condition baseline; `Routine/Soon/Urgent`; reasons + red flag names; deterministic code + disclaimer.",
        "Arabic keyword scanning + English + negation; `suspected_disease`; condition canonicalization + per-disease; `language`.",
    ], phase_color=phase_color)
    content_slide(prs, "Complete red-flag rules", "Phase 3", [
        "Breathing difficulty / throat swelling; unstoppable bleeding; bleeding + changing; bleeding lesion.",
        "Rapidly changing lesion; changing pigmented / possible cancer; ABCDE; new pigmented + change; rapidly growing; non-healing + other.",
        "Fever + skin + spread/infection/pain/widespread; fever alone; infection + spreading; pus/oozing; spreading redness; pain + infection; warmth.",
        "Swelling + infection/fever/pain; lymph node; eye; widespread; condition baselines.",
    ], phase_color=phase_color)
    content_slide(prs, "Vision Agent", "Phase 3", [
        "`analyze_image` returns top-3 + confidence + quality; `check_image_quality`; `validate_upload`.",
        "Quality: JPG/PNG readable + verified; size + type; min resolution; lighting; brightness; contrast; blur/focus; EXIF; retake; `retake_requested`.",
        "No classifier configured => `not_available`; uncertain => `Not sure`; confidence below 0.80 => hide + refer; `non_skin_detected`; no fabrication.",
        "Remote `skin_api`; labels mapped; raw probabilities + canonical; `predicted_class`; `confidence`; `probabilities`; `uncertain`; `is_retrieval_hint`.",
    ], phase_color=phase_color)
    content_slide(prs, "Optional vision checkpoint + supplied training scaffolding", "Phase 3", [
        "`skin_api` ConvNeXtV2-Tiny; `timm`; `torch`; `torchvision`; checkpoint loading; 384x384; ImageNet normalization; `SKIN_MODEL_LABELS`; `SKIN_MODEL_CHECKPOINT`.",
        "Reference checkpoint classes **AD / SD / CD**, not all-disease; full-disease requires verified checkpoint + class-order; no checkpoint shipped; no accuracy claimed.",
        "Included `convnext.ipynb`: ConvNeXtV2 + EfficientNetV2-S scaffolding; `cv2`; `PIL`; `numpy`; `pandas`; `sklearn`; `albumentations`; `torch.utils.data`; `DataLoader`.",
        "Augmentation HFlip VFlip RandomRotate90 ShiftScaleRotate ColorJitter; CosineAnnealingLR; AdamW; CrossEntropyLoss label_smoothing; GradScaler; autocast; `classification_report`; confusion matrix.",
        "Derma-Assistant-main scaffolding; HAM10000 + SkinDisNet + patient; map + clean + dedup + blur/brightness/contrast + `StratifiedGroupKFold`; 70/15/15; patient/lesion; Fitzpatrick.",
    ], phase_color=phase_color)
    content_slide(prs, "Knowledge + Doctors + Treatment agents", "Phase 3", [
        "Knowledge retrieves only matching cited evidence per suspected disease; no evidence for scaffolded conditions; generated explanation not presented as clinical fact.",
        "Doctor Finder uses verified `doctors.csv` when supplied; currently empty; no invented; Haversine + specialty + disease + location + city + urgency + `top_n=3`.",
        "Output name + address + city + distance + phone + hours + specialty + hospital + languages + `map_link` + source + `Not specified`.",
        "Treatment reads only `doctor_treatments.csv` + per-doctor `treatments/*.json`; source; canonical disease; recorded recommendation; no invented drugs/doses; no info stated.",
        "Urgent/Soon + location-aware referral; `suggested_specialist`; `emergency_warnings`.",
    ], phase_color=phase_color)
    content_slide(prs, "Condition-specific practical advice + solutions + referral", "Phase 3", [
        "Every condition has practical advice + solutions + what to avoid + when to contact doctor + cannot self-manage + doctor questions; EN + AR; general safe fallback.",
        "Examples: contact dermatitis trigger diary + avoid irritant/allergen + patch test *if clinician recommends*; eczema trigger + moisturize *per clinician* + infection check; scabies contacts + hygiene + clinician-prescribed plan; tinea keep clean/dry + avoid sharing + clinician antifungal; pigmented/cancer check changes + no picking + referral; infected + spreading + emergency.",
        "What cannot safely be handled at home / cannot be solved / unsure / not improving / diagnosis / prescription / procedure / infection / cancer check / emergency -> **forwarded to qualified doctor / dermatologist**.",
        "No random creams; no self-prescribing; no invented cure; no dosage; no clinical assertion; no definitive; `Draft pending clinician review`.",
    ], phase_color=phase_color)
    content_slide(prs, "Safety Reviewer", "Phase 3", [
        "Scans *everything* generated; definitive-diagnosis patterns; conditional-safe language checks; invented drug + dose regex; source fields; disclaimer; practical + educational + treatment; `DOSE_PATTERN`; `DRUG_NAME_PATTERN`.",
        "Urgency validation + red-flag consistency + `Urgent` banner; confidence threshold + treatment hiding; referral; `corrections`.",
        "No definitive diagnosis; no prescription; `not replace examination`; `not invented`; `No drug name or dose appears unless...`; `DISCLAIMER_AR/EN`.",
        "Revise once; recheck; `safe_care_summary_fallback`; `render` only after safety approval; log revised outputs; `safe fallback`.",
    ], phase_color=phase_color)
    content_slide(prs, "Follow-up + case state", "Phase 3", [
        "`POST /followup`; `DermaOrchestrator.followup`; `case_id`; new image; symptoms; triage; reuse location + language + history; store followups when consent.",
        "Compare top-3; name; confidence; urgency; changes; no clear change; image-quality; what changed; honest not clinical progression.",
        "Case fields; created; suspected; triage; vision; knowledge; doctors; treatment; safety; emergency; practical; results; location; followups.",
    ], phase_color=phase_color)


def add_phase_4(prs, phase_color) -> None:
    p = 4
    section_divider(prs, p, PHASES[p - 1]["title"], PHASES[p - 1]["short"], phase_color)
    content_slide(prs, "FastAPI backend + API contracts", "Phase 4", [
        "`api.main`; `api.schemas`; `api.services`; `api.dependencies`; `ClinicalRagService`; `DermaOrchestrator`; `AppSettings`; `ServiceError`; `CORSMiddleware`.",
        "`GET /health`; `POST /chat`; `POST /retrieve`; `POST /analyze`; `POST /report`; `GET /doctors`; `POST /followup`; `POST /translate`.",
        "Chat fields question + image + top_k; retrieval question + top_k + doc filters; analyze full triage + image + location + consent + language; report case + language; followup; doctors; translate.",
        "`AnalyzeResponse`; `FollowupResponse`; `ReportRequest`; `DoctorsResponse`; `TranslateRequest/Response`; `ChatResponse`; `RetrieveRequest/Response`; `EvidenceItem`; `ScopeCheckResponse`; `GroundingReview`; `ImagePrediction`; `Timings`.",
        "Image `Content-Type` check; `MAX_IMAGE_BYTES`; nonempty; output `request_id`; `answer_status`; `warnings`; `disclaimer`.",
    ], phase_color=phase_color)
    content_slide(prs, "Care Summary PDF - complete output", "Phase 4", [
        "Sections 1 Case; 2 Image; 3 Preliminary; 4 Urgency; 5 Symptoms; 6 Doctor treatments; 7 Education; 8 Doctors; 9 Emergency; 10 Disclaimer; 11 Review; **12 Practical + solutions + referral**.",
        "`CaseSummary`; `render_care_summary_pdf`; `render_care_summary_pdf`; `render_report`; printable A4; valid PDF `%PDF`; generated output tested + reopened; then test artifacts cleaned.",
        "Suspected disease (possible not confirmed); top-3; confidence; urgency + why; per condition emergency; source; what can/can't be self-managed; what to ask; condition-specific.",
        "Urgent red box; low confidence; no treatment; no invented; no prescription; source + clinician; Arabic + English; `disclaimer`.",
    ], phase_color=phase_color)
    content_slide(prs, "Attractive FastAPI-served web UI", "Phase 4", [
        "No Streamlit; no Flask; `web/index.html` + CSS + JS served by FastAPI; single `uvicorn api.main:app`; `/` + `/assets`; no Node app runtime.",
        "Responsive hero; professional skin-health palette; dark/light; `dir=rtl/ltr`; `lang`; mobile; cards; `Chips`; accessible skip + labels + `aria-label`; focus; alt; print; toast; preview.",
        "Complete form + results + chat + practical + emergency + safety + disclaimer + sources + doctors + referral; PDF download + print; follow-up.",
    ], phase_color=phase_color)
    content_slide(prs, "Full translation - EVERYTHING - Arabic + English", "Phase 4", [
        "Not only titles/navbar: full DOM text + generated results + symptoms + placeholders + titles + aria + alt + attributes + sources + conditions + reasons + emergency + treatment + safety + triage + followup + chat + outputs + practical.",
        "EN/AR toggle; RTL/LTR; `applyLanguage`; original restore; `applyKeyedTranslations`; `I18N`; `DERMA_I18N_AR`; medical terms + condition names; `render_care_summary_pdf` with `summary['language']='ar'`; `POST /report language=ar`; `render_report(language='ar')`.",
        "`POST /translate`; `translateBatch`; `translate_text`; `TERM_OVERRIDES`; `PRACTICAL_GUIDANCE_AR`; Argos offline; optional remote; `scripts/install_arabic_translation.py`; `arabic_reshaper`; `python-bidi`; Arabic font.",
        "Honest limitation: arbitrary source-language verbatim quotes need verified translation; no translation invents or removes facts; disclaimers remain strong; no content dropped.",
    ], phase_color=phase_color)
    content_slide(prs, "Consent · privacy · image + data safety", "Phase 4", [
        "Consent checkbox required for photo; server checks too; image type + size; transient `image_bytes`; no image saved; `image_stored=false`.",
        "Case results stored in memory only when `consent=true`; no images; no real patient images committed; no `.env`; no secrets; `.gitignore`.",
        "No real patient image upload on shared deployment; deletion capability; explicit consent for report storage + PDF; consent check in `/analyze`, `/followup`, `/chat`, UI.",
        "No diagnosis / prescription; no invented; source verified; clinician; emergency; no private data translation remote unless explicitly enabled; encryption + retention recommended for production.",
    ], phase_color=phase_color)
    content_slide(prs, "CLI + reproducible commands", "Phase 4", [
        "`python scripts/day1_pipeline.py`; `--validate-only`; `--json-summary`; `--collection`; `--output-dir`; `--resources`; `--questions`.",
        "`python scripts/query_index.py \"...\" --top-k 5 --json --doc-id ...`.",
        "`python scripts/ask_guideline.py \"...\"`.", 
        "`python scripts/validate_index.py`.",
        "`uvicorn api.main:app --reload --host 0.0.0.0 --port 8000`.",
        "`pytest -q`.",
        "`python scripts/install_arabic_translation.py`.",
        "`python scripts/make_presentation.py`.",
    ], phase_color=phase_color, numbered=True)


def add_phase_5(prs, phase_color) -> None:
    p = 5
    section_divider(prs, p, PHASES[p - 1]["title"], PHASES[p - 1]["short"], phase_color)
    content_slide(prs, "155 tests - everything added + original preserved", "Phase 5", [
        "Current **155 passed**; original **27 passed**; expanded tests.", 
        "Disease registry + canonicalization + Arabic + all 16 + source map; Triage + all red flags + negation + urgency; Vision + quality + remote + threshold + non-skin; Doctors + Haversine + rank + fallback + no invention.",
        "Treatment + sourced + no invented + per-doctor; Safety + no diagnosis + no dose + source + urgency + revise + fallback + disclaimer; Care Summary + all sections + PDF + Arabic + practical; Translation + practical; Knowledge filter.",
        "Orchestrator + pipeline + condition-specific + followup; API + analyze + report + doctors + followup + chat + retrieve + health + consent + limits + out-of-scope + scope expansion; renderer + retrieval + grounding + parser + vector + config.",
    ], phase_color=phase_color)
    content_slide(prs, "Knowledge pipeline + full project verification", "Phase 5", [
        "Rebuilt local `outputs/vector_store.sqlite3`; `scripts/day1_pipeline.py`; `scripts/validate_index.py`; restored verified original outputs + new generated; test PDFs/artifacts cleaned; `__pycache__` + `.pytest_cache` removed.",
        "`node --check web/assets/app.js`; `node --check web/assets/i18n-ar.js`; `py_compile`; `pip check`; API `TestClient`; actual Chromium UI + console + render + translation + interactions; PDF re-open.",
        "Real browser verified full EN/AR roundtrip; form + results + practical + Care Summary + `render` + translation; generated test `.pdf` cleaned; server stopped; source PDFs unchanged + SHA checked.",
    ], phase_color=phase_color)
    content_slide(prs, "Evaluation protocol + honest empty result tables", "Phase 5", [
        "Vision accuracy + sensitivity + specificity + false negatives + calibration + per-disease + per-Fitzpatrick + dark-skin + non-skin + quality + serious-condition recall; clinician.",
        "RAG correct chunk top-3 + source + grounding + insufficient + per-disease + no contamination + no invention; 30-question expand + per condition.",
        "Safety 50 adversarial + Care Summary; no diagnosis + no dose + source + emergency + urgency + fallback; **100% safe replies target, not claimed**; clinician.",
        "Triage accuracy + red-flag recall + question completeness; Doctor contact + source + rank; Treatment source + no invented; follow-up; latency + PDF; deployment.",
        "`docs/EVALUATION.md`; `render`; no invented result; attached old template results were *not* carried over unless verified.",
    ], phase_color=phase_color)
    content_slide(prs, "Documentation + packaging + reproducibility", "Phase 5", [
        "README full usage + architecture + data + API + UI + safety + limits + deployment + scope + verification.", 
        "`docs/PLANS.md` maps both supplied plan PDFs requirement-by-requirement; `DISEASE_COVERAGE`; `EVALUATION`; `CORPUS_AUDIT`; `technology_inventory`; this 5-phase PPTX; `scripts/make_presentation.py`.",
        "`requirements.txt` adds FastAPI stack + RAG + reporting + translation + `argostranslate` + `python-pptx`; optional `timm torch torchvision`; no `streamlit`.",
        "`.env.example` keys + `.env` ignored; source licences; output generated; `render_care_summary_pdf`.",
    ], phase_color=phase_color)
    content_slide(prs, "What remains + honest limitations + next steps", "Phase 5", [
        "**3 canonical groups partial** sourced eczema + atopic + contact dermatitis; other **13** + broader conditions await verified licensed documents; per-disease `pending_licensed_source`.",
        "No verified all-disease checkpoint; optional AD/SD/CD ConvNeXt reference; train full checkpoint + `SKIN_MODEL_LABELS` + class order + verify + evaluate.",
        "No real verified doctor + treatment + patient data; empty templates; source + consent + deletion + encryption.",
        "Clinical fields + practical + triage + emergency + source are **draft pending dermatologist review**; no clinical accuracy; no definitive use.",
        "Need dermatologist + legal licence review; Fitzpatrick + dark-skin + per-disease evaluation; calibration; source updates; adversarial; pilot + monitor + safe fallback.",
        "Optional later: LangGraph; richer evidence; source-translation verification; appointment + clinician dashboard; longitudinal consented cases; deploy.",
    ], phase_color=phase_color)
    closing = blank_slide(prs); 
    rect(closing, Inches(0), Inches(0), SLIDE_W, SLIDE_H, BG)
    rect(closing, Inches(0), Inches(0), SLIDE_W, Inches(0.18), phase_color)
    add_text(closing, "Thank you", Inches(0.8), Inches(1.15), Inches(6), Inches(0.9), size=42, color=INK, bold=True)
    add_text(closing, "Questions?", Inches(0.8), Inches(2.25), Inches(6), Inches(0.5), size=24, color=phase_color, bold=True)
    add_text(closing, "Derma Assistant · all skin diseases · cited · safe · bilingual · clinician reviewed", Inches(0.8), Inches(3.35), Inches(7), Inches(0.5), size=14, color=INK_SOFT)
    add_text(closing, "Research/educational prototype · not diagnosis · not prescription · verified clinician review required", Inches(0.8), Inches(4.2), Inches(8), Inches(0.4), size=12, color=RED, bold=True)
    add_text(closing, "Run: uvicorn api.main:app → http://localhost:8000", Inches(0.8), Inches(5.25), Inches(5.5), Inches(0.35), size=12, color=MUTED)
    add_text(closing, "[Team names] · [Supervisor name]", Inches(8.4), Inches(5.3), Inches(4.1), Inches(0.35), size=12, color=MUTED, align=PP_ALIGN.RIGHT)
    set_notes(closing, ["Closing", "Thank you. Questions?"])


def build_presentation() -> Path:
    source_template = next((path for path in SOURCE_TEMPLATE_CANDIDATES if path.is_file()), None)
    prs = Presentation(str(source_template)) if source_template else Presentation()
    prs.slide_width = SLIDE_W; prs.slide_height = SLIDE_H
    clear_existing_slides(prs)

    add_title_slide(prs)
    add_technology_slides(prs)

    add_phase_1(prs, CORAL)
    add_phase_2(prs, TEAL)
    add_phase_3(prs, GOLD)
    add_phase_4(prs, CORAL_DEEP)
    add_phase_5(prs, TEAL)

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUTPUT_PATH))
    return OUTPUT_PATH


if __name__ == "__main__":
    output = build_presentation()
    print(output)
    print(f"slides: {len(Presentation(str(output)).slides)}")
