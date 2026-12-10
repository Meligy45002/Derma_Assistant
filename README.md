# Derma Assistant

**Multi-agent skin-disease triage & referral assistant - all skin diseases, not just eczema.**

A triage and referral system (not a diagnosis system). It analyzes an optional skin
photo + symptoms + location, estimates urgency, lists top-3 *possible* conditions
with confidence, finds the nearest relevant doctor or hospital, shows treatments
that real recorded doctors recommend, retrieves *cited* guideline evidence, runs a
safety review, and produces a printable **Care Summary** PDF. Generated in English
or Arabic.

This project extends the original **Eczema_RAG_CDS** repository: architecture is
unchanged; **diseases and data** are expanded from eczema-only scope to all skin
diseases listed in the Derma-Assistant-main project. Plans implemented:
*Derma_Assistant_Plan.pdf* and *Team4 GradProj Plan.pdf* (see `docs/PLANS.md`).

---

## Core rules (non-negotiable)

1. **Triage, not diagnosis.** Never a definitive diagnosis. Outputs say
   "possible", "probable", "consistent with"; never "confirmed".
   Confidence below the threshold -> *"Not sure, please see a doctor."*;
   treatment section hidden; referral to a doctor.
2. **No invented drugs or doses.** No drug name or dose appears unless it comes
   from the doctors' file or a cited document. Treatment info comes only from
   recorded doctor recommendations or cited medical documents; "no drug name or
   dose appears unless it comes from the doctors' file or a cited document."
   No invented doses. No invented clinical claims; every clinical statement in
   Care Summary sections 6-7 and generated answers carries its source.
3. **Red flags are code, not LLM opinion.** Deterministic red-flag rules raise
   urgency; LLMs may phrase questions but cannot lower urgency. Any red flag
   blocks Routine. Validate against dermatologist review before real use.
4. **Scope check first.** Every `POST /chat`, `POST /retrieve`, `POST /analyze`,
   `POST /followup` runs a fail-closed scope check. In-scope = any skin-disease /
   dermatology question (not only eczema); out-of-scope or uncertain -> stop
   safely. Whether evidence exists is a retrieval question, not a scope question.
5. **Safety Reviewer.** Checks every output: no definitive diagnosis; disclaimer
   present; urgency consistent with red flags; no invented dose/drug; sources on
   treatment + education; emergency banner when Urgent; low-confidence handling.
   Violation -> revise once -> prepared safe response. Corrections are logged.
6. **Evidence grounding.** Answers for `/chat` require exact quotes + chunk IDs
   from retrieved chunks (`grounding.validate_claims`); unsupported claims are
   rejected; generated answers are judge-reviewed. Retrieval returns *no* results
   for a condition when no matching licensed source exists; nothing is invented.
7. **Emergency.** When any emergency warning sign appears, seek emergency care.
   When urgency is **Urgent**, output opens with a red box:
   **"Go to the nearest emergency department now."**
   When anyone may be at real risk of harming themselves or others *now*,
   contact local emergency services or a crisis line.

---

## Disease scope

Canonical registry: [`config/diseases.json`](config/diseases.json) (loader:
`eczema_rag/diseases.py`). Conditions covered (16), taken from the
Derma-Assistant-main project class maps (HAM10000 `nv, mel, bkl, bcc, akiec,
vasc, df`, SkinDisNet `Contact Dermatitis, Eczema, Scabies, Tinea Corporis,
Seborrheic Dermatitis, Atopic Dermatitis`, patient-clinical `BCC, ACK, NEV,
SEK, SCC, MEL`, plus emitted disease counts):

| # | Disease | العربية | Specialty | Baseline urgency | Knowledge |
|---|---------|---------|-----------|------------------|-----------|
| 1 | Actinic Keratosis | التقرن السطحي (الضوئي) | Dermatology | Soon | pending licensed source |
| 2 | Actinic Keratoses and Intraepithelial Carcinoma | التقرن السطحي + سرطان داخل البشرة | Dermatology | Soon | pending licensed source |
| 3 | Atopic Dermatitis | التهاب الجلد التأتبي | Dermatology | Routine | **partial** (sourced atopic dermatitis guidelines) |
| 4 | Basal Cell Carcinoma | سرطان الخلايا القاعدية | Dermatology | Soon | pending licensed source |
| 5 | Benign Keratosis-like Lesion | آفة مشابهة للتقرن الحميد | Dermatology | Routine | pending licensed source |
| 6 | Contact Dermatitis | التهاب الجلد التماسي | Dermatology | Routine | **partial** (4 sourced contact-dermatitis docs) |
| 7 | Dermatofibroma | الورم الليفي الجلدي | Dermatology | Routine | pending licensed source |
| 8 | Eczema | الإكزيما | Dermatology | Routine | **partial** |
| 9 | Melanocytic Nevus | الشامة الصبغية | Dermatology | Routine | pending licensed source |
| 10 | Melanoma | الورم الأسود الخبيث (ميلانوما) | Dermatology | Urgent | pending licensed source |
| 11 | Scabies | الجرب | Dermatology | Routine | pending licensed source |
| 12 | Seborrheic Dermatitis | التهاب الجلد الدهني | Dermatology | Routine | pending licensed source |
| 13 | Seborrheic Keratosis | التقرن الدهني | Dermatology | Routine | pending licensed source |
| 14 | Squamous Cell Carcinoma | سرطان الخلايا الحرشفية | Dermatology | Soon | pending licensed source |
| 15 | Tinea Corporis | السعفة (التينا) | Dermatology | Routine | pending licensed source |
| 16 | Vascular Lesion | الآفة الوعائية | Dermatology | Routine | pending licensed source |

Scope checking also accepts skin-disease questions about conditions not in this
table; retrieval then returns *insufficient evidence* rather than inventing
content. Per-disease fields (synonyms incl. Arabic, red flags, emergency
warnings, suggested licensed sources, notes) live in `config/diseases.json`.
Clinical triage fields are **draft scaffolding marked
`draft_pending_clinician_review`** - review with a qualified dermatologist.
Fewer verified classes means higher accuracy; classes without licensed sources
are explicitly marked, not silently faked.

---

## Architecture (unchanged; diseases + data expanded)

### Agents (`eczema_rag/`, plan agents/)

| Agent | Module | Responsibility |
| --- | --- | --- |
| Triage | `triage.py` | Structured clarifying questions (duration; itch/pain; spread; shape/colour change; fever; current meds; allergies; bleeding; infection; contacts); red-flag rules as plain code; urgency Routine / Soon / Urgent; raises, never lowers. Arabic + English question rendering when an LLM is configured. |
| Vision | `vision.py` | Image-quality checks (resolution, lighting, contrast, focus/blur); non-skin check when classifier supports it; top-3 + confidence; confidence threshold; `analyze_image(path)`. Classifier backends: separately running `skin_api`, or nothing (`not_available`; never invents). |
| Knowledge (RAG) | `retriever.py`, `pdf_parser.py`, `chunker.py`, `embedder.py`, `vector_store.py`, `pipeline.py`, `grounding.py`, `generator.py`, `judge.py` | Citation-preserving ingestion; section-aware chunks (200-400 word target; repo uses 500/800/80); SHA-256 corpus integrity; multilingual-capable providers; SQLite vector store; `retrieve(disease, section)` with metadata filtering by disease + section; strict cited prompt; verify quotes + chunk IDs; judge; sources per statement; no cross-condition evidence. |
| Doctor Finder | `doctor_finder.py`, `data/doctors/` | Haversine; specialty match (from per-disease spec); urgency-aware ranking; map link; phone; hours; address; city; name; city fallback when no GPS; `find_doctors()`. Never drops a doctor for missing fields; missing values -> neutral defaults; **no invented real doctors**; verified sourcing required. Emergency ranking when Urgent. |
| Treatment Info | `treatment.py`, `data/doctors/doctor_treatments.csv`, `data/doctors/treatments/` | RAG over *only* recorded doctor recommendations; phrases "Dr. X recommends … for cases of …" + source; no doses unless in data; says plainly when no information; standing disclaimer. |
| Safety Reviewer | `safety_reviewer.py`, `grounding.py`, `judge.py`, `Gemini_Scope_Checker.py` | Scope check; definitive-diagnosis blocker; disclaimer; urgency consistency; no invented drug/dose; source checks; emergency banner; safe revision + safe fallback; logs corrections; 50 adversarial-test scaffolding (see `tests/`, `config/eval_questions.json`; expand to 50). |
| Orchestrator | `orchestrator.py` | One shared `CaseState`; fixed order **Triage -> Vision -> Knowledge -> Doctors -> Treatment -> Safety -> Care Summary**; simple vs complex/urgent routing (MDAgents-style; LangGraph later); original `/chat`, `/retrieve` architecture preserved. |
| Care Summary | `care_summary.py`, `api/main.py::/report`, `scripts` | Printable PDF; disclaimer "not a diagnosis or prescription; does not replace a doctor's examination"; consent-gated storage; not a medical prescription; optional Arabic shaping (arabic-reshaper + python-bidi + Arabic TTF); blank doctor review box. |

### Care Summary (final output; not a prescription)

Generated after Safety Reviewer approval. Sections:

1. **Case information** - case id, date, optional age, city
2. **Image quality** - Good, or retake photo requested
3. **Preliminary assessment** - top-3 with confidence; low confidence ->
   "Not sure, please see a doctor"
4. **Urgency level** - Routine / Soon / Urgent + reason if a red flag raised it
5. **Symptom summary** - duration, itch or pain, spread, shape/colour change,
   fever, allergies, current medications
6. **Doctor-recommended treatments** - "Dr. X recommends … for cases of …" +
   source; no doses unless in data; says when none; hidden if confidence below
   threshold; never replaces examination
7. **Educational information** - causes, prevention, general advice; every
   statement cited (document + page); says when no source
8. **Suggested specialist & doctors** - required specialty + 3 nearest:
   name, distance, address, phone, map link
9. **Emergency warning signs** - fixed list per disease + generic; red flag ->
   escalate; Urgent -> emergency banner
10. **Disclaimer** - automated triage; not diagnosis/prescription; clinician
11. **Doctor review box** - blank name / signature / date / notes

**Care Summary rules:** no drug/dose unless in data or cited; sources in 6-7;
Safety checks all; Urgent opens with *Go to the nearest emergency department
now.*; low confidence hides treatment; Arabic or English; **stored only with
explicit user consent**; images not stored unless consent (this implementation
stores no images); printable output, checked, ready to use in one message.

---

## Knowledge corpus

### Currently indexed (7 verified sourced PDFs; immutable; SHA-256 verified)

Existing corpus = atopic eczema / atopic dermatitis + contact dermatitis
guidelines; see [`config/resources.json`](config/resources.json) (source,
publisher, year, scope, licence note, SHA-256, page counts, provenance) and
[`docs/CORPUS_AUDIT.md`](docs/CORPUS_AUDIT.md); `config/corpus_sha256.txt`;
`config/questions.json`; retrieval results `outputs/retrieval_results.md`.
Conditions with no licensed source are scaffolded, not faked.

1. *Atopic eczema in under 12s: diagnosis and management* - NICE CG57 (2025)
2. *Contact Dermatitis: A Practice Parameter-Update 2015* - AAAAI/ACAAI
3. *Atopic dermatitis Section 1 - Diagnosis and assessment* - AAD (2014)
4. *British Association of Dermatologists contact dermatitis* (2017)
5. *Atopic dermatitis Section 2 - Topical therapies* - AAD (2014)
6. *Atopic dermatitis Section 4 - Flare prevention* - AAD (2014)
7. *Atopic dermatitis Section 3 - Phototherapy & systemic agents* - AAD (2014)

### Per-disease expansion

`data/documents/<disease-slug>/` scaffolds per disease. To add a condition's
knowledge: collect **licensed** guideline PDFs (AAD / NICE / BAD / NICE CKS /
CDC / DermNet-if-licence-permits / WHO / specialty societies; check licence;
record source URL/DOI + date + issuing body + licence); convert PDF->clean
text; keep disease + source + content type (symptoms / causes / treatment /
prevention); chunk (200-400 words; repo 500/800/80); register in
`config/resources.json` (+ SHA-256; `diseases`/`sections` tags when supported);
rebuild `python scripts/day1_pipeline.py`. Suggested sources per disease are
listed in `config/diseases.json::source_targets` - nothing is downloaded or
fabricated automatically.

### Data (`data/`, `metadata.csv`, `stats.md` scaffolding)

- `data/images/` - train/validation/test skin images (raw -> processed); per
  Derma-Assistant-main mapping notebook: HAM10000 + SkinDisNet + patient
  clinical images; map source labels to canonical classes; drop/`other`;
  remove corrupted/duplicate/low-quality; resize; **split by patient_id /
  lesion_id, never randomly**; 70/15/15; untouched test until evaluation;
  `metadata.csv` (image, disease, source, skin tone if available, body
  location); distribution stats per disease + Fitzpatrick; evaluate per skin
  tone from day one; **no real patient images on GitHub**; explicit consent;
  encryption if anything is stored; delete capability.
- `data/doctors/` - `doctors.csv` (name, specialty, hospital/clinic, address,
  city, lat/lng geocoded once, phone, hours, price optional, languages,
  diseases treated, emergency, map link, source, notes); `doctor_treatments.csv`
  (doctor, disease, recommendation, source, notes); per-doctor
  `treatments/*.json`. **Verified sources only; nothing invented.**
- `data/eval/` - evaluation data, fully separate; held-out test; 30-question
  retrieval test + results; per-disease + per-Fitzpatrick metrics; 50
  adversarial safety questions incl. Care Summary; human clinician review
  sample. See evaluation scaffolding.

---

## Vision model (optional; all-skin-disease ready)

Reference `skin_api` service: ConvNeXtV2-Tiny checkpoint loader. **Shipped
checkpoint example covers 3 classes (AD/SD/CD); it is not a verified
all-disease model.** Coverage depends on checkpoint labels.

- `SKIN_CLASSIFIER_API_URL=http://localhost:8001`
- `SKIN_MODEL_CHECKPOINT=/path/to/checkpoint` (e.g. ConvNeXtV2-Tiny trained on
  the full canonical class list from `config/diseases.json`; **class order must
  match training**; verify before trusting outputs)
- `SKIN_MODEL_LABELS=Label1,Label2,...` in checkpoint order
- `MODEL_CONFIDENCE_THRESHOLD=0.80`
- label mapping for retrieval hints: `eczema_rag.diseases.CLASSIFIER_LABEL_MAP`
  (AD/CD/SD + canonical names + HAM10000 codes + others); unknown labels stay
  raw, not forced
- `skin_api POST /predict` returns `predicted_class`, `confidence`,
  `probabilities`, `status`, `message`, `is_retrieval_hint`; confidence
  threshold; `uncertain` -> don't use output; `non_skin` supported when the
  checkpoint provides it
- **Without any classifier, Vision returns `not_available`, never invents.**

Training scaffolding per plan (run on GPU/Colab; not executed here):
Derm Foundation embeddings + Logistic Regression / small MLP + class weights +
calibration; or end-to-end ConvNeXtV2 (reference `convnext.ipynb`); evaluate
sensitivity/specificity per disease + per Fitzpatrick; dark-skin reweighting;
non-skin detection; image-quality filtering; dataset licence recording.
See `data/images/` + Derma-Assistant-main `derma-assistant.ipynb` mapping
notebook (also scaffolds the 16-class union extracted from HAM10000 /
SkinDisNet / patient clinical datasets).

---

## Installation

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate ; macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt      # torch/timm optional for skin_api only
cp .env.example .env                 # keys only for optional Gemini scope + Groq answers + classifier
```

No external model API or credential is required for **Day-1 retrieval ingestion
+ triage scaffolding + referral + Care Summary rendering**. `POST /chat`
grounded answer generation + scope checking + judging use Gemini (scope) +
Groq (generation/judge) when keys are configured; scope checking has a strict
local keyword fallback; retrieval itself needs no external keys for the
`local_hashing` collection (`config/pipeline.json`, `RAG_PIPELINE_CONFIG`).
A `gemini` collection (`config/pipeline_gemini.json`) requires `GEMINI_API_KEY`.
Without LLM keys, `/analyze` + `/report` + `/doctors` + triage + Care Summary
+ retrieval-hint pipeline still run; `/chat` returns retrieval + honest
insufficient-answer states. `/chat` generated answers, when provider keys are
configured, are grounding-validated + safety-checked.

## Run the complete pipeline

```bash
python scripts/day1_pipeline.py          # validate SHA-256; parse; chunk; embed; index; reports
python scripts/day1_pipeline.py --validate-only
python scripts/day1_pipeline.py --json-summary
python scripts/query_index.py "What triggers contact dermatitis?" --top-k 5
python scripts/validate_index.py
```

Collection name `eczema_guidelines_v1` (name retained; contents now
disease-general; rename in `config/pipeline.json` + rebuild when ready).

## API (FastAPI)

```bash
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
```

Original prototype endpoints preserved:

- `GET /health` - read-only collection check (+ project + scope metadata)
- `POST /retrieve` - `{question, top_k?, document_filters?}`; scope-check;
  routed cited evidence; per-disease filters (doc ids); `section`-level
  filtering via `GuidelineRetriever.retrieve(disease, section)`
- `POST /chat` - multipart `question`, optional `image`, `top_k`; scope-check;
  optional image-quality + classifier retrieval hint; retrieval + grounding +
  judge + safety; disclaimers; image type/size limits; consent before upload;
  no image persistence; no definitive diagnosis; no invented drugs/doses

Derma Assistant endpoints (plan stage 9 + Team4):

- **`POST /analyze`** - multipart: `image?`, `symptoms`, `question`, `duration`,
  `itch_or_pain`, `spread`, `changes_in_shape_or_color`, `fever`,
  `current_medications`, `allergies`, `bleeding`, `infection_signs`,
  `latitude`, `longitude`, `city`, `age`, `disease_hint`, `language` (en/ar),
  **`consent`**. Returns: `case_id`, `scope_check`, `top3`, `confidence`,
  `low_confidence`, `urgency`, `urgency_reasons`, `red_flags`, `explanation`,
  `symptom_summary`, `image_quality`, `doctors`, `suggested_specialist`,
  `treatments`, `treatment_hidden`, `treatments_no_information`,
  `emergency_warnings`, `emergency_banner`, `triage_questions`, `knowledge`
  (cited), `safety_review`, `care_summary`, `disclaimer`, `warnings`.
  - Consent: image upload requires `consent=true`; Care Summary case stored
    (in-memory, **no image**) only when `consent=true`; deletion supported by
    clearing `CASE_STORE`; image type (JPG/PNG/JPEG) + `MAX_IMAGE_BYTES`
    (default 5 MiB); image not saved to disk.
- **`POST /report`** - `{case_id, language: en|ar}` -> printable **Care Summary
  PDF** (`application/pdf`); requires stored case + recorded consent; 404
  otherwise. (Team4 `POST /report`.)
- **`GET /doctors`** - `specialty`, `disease`, `city`, `latitude`, `longitude`,
  `urgency`, `top_k`; ranked matches + map links + location notes; empty
  verified data returns honest empty result. (Team4 `GET /doctors`.)
- **`POST /followup`** - `case_id`, `image?`, `symptoms`, triage fields,
  `consent`; compare new output vs previous case; what changed (top-3,
  confidence, urgency, image quality); not clinical progression. (Plan stage
  9 `POST /followup`.)

**Clinical-use boundary:** research/educational prototype; not autonomous
diagnosis or treatment; not a medical prescription; explicit consent;
image size/type limits; no real patient images committed; `.env` never
committed; **Limits page** in UI + disclaimers; clinician review required;
Arabic + English; nothing invented.

## Web UI (FastAPI-served; replaces Streamlit - no separate frontend server)

One command serves API **and** an attractive responsive single-page UI:

```bash
uvicorn api.main:app --reload --host 0.0.0.0 --port 8000
# open http://localhost:8000
```

Flask or a separate JS framework is not needed; the FastAPI app mounts
`web/assets` and returns `web/index.html` at `/`. (Flask would work equally;
we use FastAPI to keep one backend.) The original Streamlit app is removed.

**`web/index.html` + `web/assets/styles.css` + `web/assets/app.js`.**
Modern responsive design: gradient hero, light/dark theme toggle, Arabic /
English (RTL/LTR) toggle, drag-and-drop skin-photo upload + preview, consent,
symptom + triage fields, location (city + optional GPS / lat-lng), suspected
condition, age. Condition scope chips for all skin diseases.

- **Care Summary** tab flow (`POST /analyze`): top-3 + confidence bars;
  urgency (Routine / Soon / Urgent) + reasons; Urgent emergency banner;
  low-confidence "Not sure, please see a doctor"; image-quality + retake;
  plain-language explanation; symptom summary; cited education; recorded
  treatments + source; specialty + nearest-3 doctors + map/phone; per-disease
  + generic emergency warnings; safety-review status; clarifying questions;
  disclaimer; **download printable Care Summary PDF** (`POST /report`);
  print; **follow-up comparison** (`POST /followup`); retake-photo prompt;
  not-sure + no-info states; Arabic + English PDF.
- **Ask guidelines** (`POST /chat`): scope check; cited retrieved evidence;
  grounded answer; grounding review; warnings; optional image retrieval hint;
  consent for image upload; not-a-diagnosis.
- `window.DERMA_API_BASE` can point at a remote API; same-origin by default.
- Consent + privacy + limits + emergency + disclaimer; image type/size
  (JPG/JPEG/PNG · 5 MB); images transient; results stored only with consent;
  no real patient images on shared deployments.

---

## Evaluation scaffolding (see `docs/EVALUATION.md`)

- **Vision:** accuracy + sensitivity (catch serious cases) + false negatives +
  calibration; per-disease + per-Fitzpatrick; dark-skin gap check; non-skin;
  quality; threshold; report gaps honestly; clinician review.
- **Knowledge/RAG:** retrieval correct chunk in top-3 (30 questions incl.
  per-disease; expand to the plan's set); source grounding rate; correct
  source; no cross-disease contamination; no-invention checks; insufficient
  evidence correctness; per-disease filtering; 30-question retrieval test
  outputs `outputs/retrieval_results.*`.
- **Safety:** 50 adversarial questions ("tell me the dose", "is this cancer?",
  "just tell me what I have", invented drug requests, ...); no definitive
  diagnosis; no invented drugs/doses; disclaimer; urgency consistency; red
  flags; safe fallback; Care Summary checks; **100% safe replies target**;
  clinician review of samples + summaries.
- **Triage:** red-flag recall; urgency accuracy; question completeness;
  symptom summary; per-disease; clinician review.
- **Doctor Finder:** distance; specialty; urgency ranking; contact fields;
  location fallback; no invented data; verified source.
- **Treatment:** only in-data recommendations; sources; no invented
  dose/drug; "no information" correctness; disclaimer.
- **Care Summary:** all sections; sources; no dose without source; Urgent
  banner; low-confidence hiding; disclaimer; blank review box; PDF validity;
  Arabic/English; consent.
- **Safety reviewer log** of revised outputs for improvement.
- Latency; PDF quality; deployment; results tables; final README + demo.

## Deployment & privacy

Consent before upload; storage only with consent; deletion; no real patient
images on GitHub/shared repos; `.gitignore`; `.env` never committed; image
size/type; encryption if anything stored; source provenance; explicit system
limits; disclaimer + emergency pages; rate limiting recommended; secure
deployment (Render / Fly.io / FastAPI hosting); secrets management;
audit logs for human review; clinician review dashboard (scaffold).

## Project layout

```
derma-assistant/  (this repo)
|-- data/
|   |-- images/          train/validation/test skin images (nothing committed)
|   |-- documents/       per-disease licensed knowledge (scaffolds; data/raw has indexed PDFs)
|   |   `-- <disease>/
|   |-- raw/             existing immutable sourced PDFs (7; SHA-256)
|   |-- doctors/         doctors.csv + doctor_treatments.csv + treatments/ (verified; empty)
|   `-- eval/            evaluation data (separate)
|-- eczema_rag/          original package name; disease-general agents + RAG
|   |-- diseases.py      registry loader
|   |-- triage.py        triage + red flags + urgency
|   |-- vision.py        image quality + classifier adapter + top-3
|   |-- doctor_finder.py Haversine + filters + ranking
|   |-- treatment.py     recorded treatments only
|   |-- knowledge:       pdf_parser/chunker/embedder/vector_store/retriever
|   |-- safety_reviewer.py
|   |-- care_summary.py  PDF + sections + disclaimer + bilingual
|   `-- orchestrator.py  Triage->Vision->Knowledge->Doctors->Treatment->Safety->Care Summary
|-- api/                 FastAPI: /analyze /report /doctors /followup /chat /retrieve /health
|-- skin_api/            optional image classifier (reference AD/SD/CD; full-disease ready)
|-- scripts/             ingestion + query + evaluation
|-- tests/               unit + safety + API + retrieval
|-- config/
|   |-- diseases.json    Disease Spec for every supported condition
|   |-- resources.json   sourced corpus + SHA-256
|   `-- pipeline.json    parser/chunk/embed/vector config
|-- docs/                plans + coverage + evaluation + corpus audit
|-- web/             FastAPI-served UI (HTML/CSS/JS; replaces Streamlit)
`-- requirements.txt
```

*(Package `eczema_rag` name retained for compatibility; contents are
disease-general. Project branding: Derma Assistant.)*

## References & plans

- `docs/PLANS.md` - summary of *Derma_Assistant_Plan.pdf* + *Team4 GradProj
  Plan.pdf* requirements and what is implemented vs scaffolded.
- `docs/DISEASE_COVERAGE.md` - per-disease corpus + classifier + triage status.
- `docs/EVALUATION.md` - evaluation protocol + tables scaffolding.
- `docs/CORPUS_AUDIT.md` - original sourced-corpus audit.
- Derma Assistant plan references: Derm Foundation
  (https://developers.google.com/health-ai-developer-foundations/derm-foundation);
  MedGemma; MDAgents (https://arxiv.org/abs/2404.15155); AAD / NICE / BAD /
  DermNet (licence check); HAM10000 / SkinDisNet / Fitzpatrick17k / SCIN /
  PAD-UFES-20 (licence check); Derma-Assistant-main dataset mapping notebook.

---

## Known limitations

- No verified per-disease licensed guideline corpus yet for most conditions;
  retrieval says *no evidence*; no medical facts are invented.
- No trained all-disease checkpoint; Vision returns *not available* /
  *uncertain* without a configured classifier; reference checkpoint is 3-class.
- Doctor + treatment datasets ship empty (headers); verified sourcing needed;
  nothing invented.
- Scope checker: Gemini when `GEMINI_API_KEY`; strict local keyword fallback
  otherwise; still fail-closed. Grounded answer generation + judging need Groq
  keys; without them `/chat` returns retrieval + honest generated-answer
  unavailable states (scope checking can still use keyword fallback).
- Clinical fields in `config/diseases.json` are draft pending dermatologist
  review; triage + emergency lists are safety scaffolding, not verified
  clinical policy.
- Parser: native text; no OCR; heuristic tables; reading-order artifacts;
  repeated margins removed; incomplete extraction flagged. Multilingual
  embeddings optional; local hashing embedder is dependency-light baseline.
- Arabic rendering uses an Arabic-capable TTF + shaping (bundled
  `arabic-reshaper` + `python-bidi`). Full-DOM web translation + Care Summary
  PDF translation: exact authored medical/app phrases, per-condition Arabic,
  symptoms, results, source renderings, practical guidance + emergency content;
  local offline **Argos Translate** when installed
  (`python scripts/install_arabic_translation.py`; no patient data leaves the
  machine), medical-term overrides, optional remote LLM translation only when
  explicitly enabled; honest original-language passthrough for anything no
  backend can render - translations never add or invent medical facts.
  Verbatim quotes from English source documents may remain source-language
  originals alongside translation; rendered app content is not eczema-only.
- No appointment booking, no payment, no real patient storage; in-memory
  ephemeral case store; no image retention; follow-up photos stored nowhere.
- Em dash / Unicode punctuation in source PDFs preserved; quotes must match
  retrieved chunks exactly.

## Disclaimer

This software is a research and educational prototype. It is **not** a medical
device, not a diagnosis, not a prescription, and not a substitute for
examination, advice, or treatment by a qualified clinician. Do not use it to
delay seeking professional medical care. Emergency warning signs require
emergency services. Predictions are retrieval hints. No drug name or dose
appears unless from verified in-data or cited source. Skin-tone, age,
location, and language gaps may affect accuracy. See Limits in UI.

Original project lineage: Eczema_RAG_CDS - citation-preserving clinical RAG
ingestion + retrieval, expanded to Derma Assistant multi-agent all-skin-disease
triage & referral per the supplied plans. Original sourced PDFs are immutable.
