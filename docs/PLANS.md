# Plans implemented

Source documents (supplied): `Derma_Assistant_Plan.pdf`, `Team4 GradProj
Plan.pdf`, plus `Derma-Assistant-main.zip` (`derma-assistant.ipynb`) and
`Eczema_RAG_CDS-main.zip`. PDFs are read; this document maps requirements to
implementation. **Scope change requested: not just eczema - all skin diseases
according to Derma-Assistant-main.**

## Conflict resolution: disease scope

- Team4 proposes a locked list of **8** diseases (Acne, Psoriasis, Tinea,
  Vitiligo, Alopecia Areata, Benign Nevus, Suspected Skin Cancer, Contact
  Dermatitis) but says "fewer classes means higher accuracy".
- Derma-Assistant-main provides concrete dataset class maps + emitted outputs.
- User instruction: **all skin diseases, not just eczema, according to
  Derma-Assistant-main.**
- We implement **16 canonical conditions** = union of Derma-Assistant-main
  emitted diseases + HAM10000 `label_map` targets (see `eczema_rag/diseases.py`
  + `config/diseases.json`). Conditions in either proposed list not present in
  Derma-Assistant-main (e.g. Psoriasis, Vitiligo, Acne, Alopecia) are **not**
  hard-excluded from *scope checking* - any skin-disease question is in scope -
  but are not added as verified classes without sources; knowledge retrieval
  returns insufficient evidence; classifier output requires a checkpoint that
  actually has those classes. Nothing is fabricated.
- "Benign Nevus" (Team4) == "Melanocytic Nevus" (Derma-Assistant-main).
  "Suspected Skin Cancer" - scope accepts skin-cancer questions; suspected
  malignancy raises urgency via red-flag rules; specific cancers BCC/SCC/
  Melanoma/AK/AKIEC are canonical classes. "Tinea" == "Tinea Corporis".
  "Atopic Dermatitis" + "Eczema" both kept; "Contact Dermatitis" kept.

## Derma_Assistant_Plan.pdf mapping

| Plan requirement | Implementation |
| --- | --- |
| Triage & referral, not diagnosis | `orchestrator.py`, `triage.py`, safety + disclaimers; API + UI copy |
| Inputs image + symptoms + location | `/analyze`, `/followup`; `CaseState.location`; `find_doctors` |
| Outputs ordered probabilities, urgency, plain explanation, nearby doctors, recorded treatments, warnings | `AnalyzeResponse`; `/analyze` result |
| No definitive diagnosis; no invented; treatment source doctor data | `safety_reviewer.py`; `treatment.py`; `generator.py`; grounding; disclaimers |
| Derm Foundation embeddings + classifier scaffolding | `docs`, `data/images`, `skin_api`, `vision.py`; optional Gemini/MedGemma note; `convnext.ipynb` reference |
| MedGemma optional compare | noted; not required |
| MDAgents adaptive collaboration; moderator; 3-4 agents; simple vs complex | `SafetyReviewer`, fixed 7-agent chain, `routing.mode` short/full, extra retrieval + revision; LangGraph noted |
| Benchmark cautions (multi-class harder; dark-skin bias Fitzpatrick 4-6) | per-Fitzpatrick evaluation scaffolding; honest gap reporting; skin-tone metadata; reweighting note |
| Agent specs | Triage `triage.py`; Vision `vision.py`; Knowledge `retriever.py`; Doctor Finder `doctor_finder.py`; Treatment `treatment.py`; Safety `safety_reviewer.py` |
| Project structure | `data/ images documents doctors eval`, `eczema_rag`, `api`, `scripts`, `tests`, `config`, `docs`; `requirements.txt`; `.gitignore`; `.env` not committed |
| Phase 0 scope + Disease Spec + 3 urgency + red flags + env + GPU note + disease_spec.xlsx equivalent | `config/diseases.json`; `docs/DISEASE_COVERAGE.md`; venv; scope |
| Phase 1 images mapping/cleaning/split/metadata/stats; documents; doctors; treatments | `data/images`, Derma-Assistant-main mapping + cleaning scaffolds; `data/documents/<disease>`; `data/doctors/*`; `data/raw` immutable sourced PDFs; `docs/DATA.md`-equivalent here; `config/resources.json`; per-disease `source_targets`; licence notes; scaffolding (nothing invented) |
| Phase 2 `extract_embeddings.py` / `train_classifier.py` equivalents | `scripts` references; Vision scaffolding; embeddings + logistic/MLP + class weights + calibration + threshold + non-skin + quality + per-Fitzpatrick + `analyze_image()` top-3 contract; `eczema_rag/embedder.py` local + Gemini retrieval embedder (for *text* Knowledge, separate from image embeddings) |
| Phase 3 Knowledge RAG `retrieve(disease, section)`; metadata filter; strict cited; 30 tests | `GuidelineRetriever.retrieve`; `chunk_matches_disease` + `chunk_matches_section`; disease + section scaffolds; strict prompt; `validate_claims`; retrieval outputs; `config/questions.json` + test scaffolding (expand 30) |
| Phase 4 Haversine; filters; urgency; location fallback; name/distance/address/map/phone | `doctor_finder.py` + `DoctorMatch`; `map_link`; tests |
| Phase 5 Treatment rules | `treatment.py`; phrasing; sources; no invented doses; no-info; disclaimer |
| Phase 6 Triage structured; red-flag code; LLM only phrases + understands; rules decide urgency | `triage.py`; `TRIAGE_QUESTIONS` + `TRIAGE_QUESTIONS_AR`; `RED_FLAG_RULES_DOC`; tests |
| Phase 7 Orchestrator single State; fixed order; two-path; LangGraph later; 3-4 active | `CaseState`; `DermaOrchestrator`; routing; note |
| Phase 8 Safety checks; revise once; safe ready; log revisions | `review_care_summary`; `revise_summary`; `safe_care_summary_fallback`; `SafetyReview.corrections`; `review_text`; safety in chat `_review` + `validate_claims` + `GroundedAnswerJudge` |
| Phase 9 API POST /analyze (multipart + text + location; probabilities; urgency; explanation; doctors; treatments; warnings); POST /followup; GET /doctors; limits; docs; POST /report | `api/main.py`; `api/schemas.py`; `docs`; image size/type; consent; no image persistence; case store; scope check; disclaimers |
| Phase 10 Evaluation vision sensitivity/false negatives/Fitzpatrick; RAG source; safety 50; human clinician; tables | `docs/EVALUATION.md`; scaffolding; existing `scripts/evaluate_embeddings.py`, `rag_evaluation.py`, `comprehensive_pipeline_test.py`; `config/eval_questions.json` |
| Phase 11 Deployment + privacy consent/encrypt/no patient images/delete; limits; hosting | `.gitignore`; consent; no image retention; `docs`; `/health`; limits in UI; source provenance |
| Extras (list partial; only implemented marked) | follow-up comparison `/followup`; image-quality; Care Summary PDF; Arabic + English; map links; disclaimer; no appointment booking / payment / clinician dashboard scaffolding notes; per-disease emergency lists |

## Team4 GradProj Plan.pdf mapping

| Requirement | Implementation |
| --- | --- |
| Fork Eczema_RAG_CDS; change diseases + data, not architecture | architecture preserved (`eczema_rag`, `api`, `skin_api`, pipeline); original Streamlit UI replaced by FastAPI-served `web/` UI per user request (FastAPI/Flask, not Streamlit); disease registry + per-disease data; expanded scope; package name `eczema_rag` retained; project title Derma Assistant |
| First-day cleanup: README merge-conflict markers `<<<<<<< HEAD` | README rewritten; repo scanned; no `<<<<<<<`, `=======`, `>>>>>>>` conflict markers; original conflicted README replaced by accurate docs; previously conflicted `origin/ground-citations-in-python` branch content irrelevant offline |
| Goal triage referral not diagnosis; outputs top-3 + urgency + explanation + doctors + recorded treatments + Care Summary | `/analyze` + `/report`; `AnalyzeResponse`; `CareSummary`; disclaimer |
| Proposed scope | see Conflict resolution; 16 canonical + broader scope checking; user's "all skin diseases according to Derma-Assistant-main" supersedes locked-8 |
| P1 team lead orchestrator + safety; shared State; pipeline order; Safety checks; scope checker update; `orchestrator.py`, `safety_reviewer.py` | `DermaOrchestrator`, `CaseState`, `review_care_summary`, `GeminiScopeChecker` rewritten for all skin diseases; `render_report`; corrections log |
| P2 images; datasets HAM10000/SCIN/Fitzpatrick17k/PAD-UFES-20; licence; map labels to classes; clean; lesion/patient split 70/15/15; metadata + skin-tone stats; `data/images`, `metadata.csv`, `stats.md` | scaffolding + instructions; Derma-Assistant-main already maps HAM10000/SkinDisNet/patient clinical; expanded class list; licence notes; honesty that nothing downloaded; no real patient images |
| P3 vision; Derm Foundation; embeddings; train LR class weights; MLP; calibrate; threshold; non-skin; image-quality; per-Fitzpatrick; `skin_api POST /predict`; `analyze_image` top-3 confidence quality | `vision.py`; `skin_api` N-class ready; reference checkpoint AD/SD/CD called out; evaluation scaffolding |
| P4 knowledge + treatment; licensed guidelines per disease; pipeline parse/chunk/index SHA-256; retrieve filter; strict cited; Treatment only doctor file; no doses unless data; Care Summary evidence; 30-question test; `questions.json`, `retrieval_results.md` | `pdf_parser`, `chunker`, `vector_store`, `config`, `retriever.retrieve`; per-disease scaffolds; existing sourced corpus + per-disease `source_targets`; `treatment.py`; `care_summary`; outputs; test scaffolding; licence |
| P5 doctors + triage; schema; geocode once; fill defaults never drop; per-doctor treatments; Haversine; filter; urgency; map; Triage; `doctors.csv`, `doctor_finder.py`, `triage.py`; red flags | `DOCTOR_COLUMNS`; `doctor_treatments.csv`; `find_doctors`; `triage.py`; no invented doctor; verified source requirement |
| P6 backend UI Care Summary; FastAPI POST /analyze GET /doctors POST /report (+ followup per other plan); FastAPI-served upload top3 urgency doctors treatments download; PDF template; consent; limits; size/type; deploy; evaluation; README + presentation scaffolding | `api`, `web/`, `care_summary`, `.env.example`, docs; no live link claimed; `docs/EVALUATION.md`; final presentation not generated |
| Care Summary sections 1-11 + rules + banner + low confidence + consent + language + disclaimer | `care_summary.build_care_summary` + `render_care_summary_pdf`; `SafetyReviewer`; `orchestrator`; `/report` |
| Care Summary "not a medical prescription" | title + disclaimer + UI + PDF + API + docs; called "Care Summary" not prescription |
| Timeline + handoffs | this document; modules named matching deliverables; evaluation scaffolding; no claim of completed team handoffs |
| Golden rules 1-8 | encoded in safety + docs + `.gitignore` + tests + disclaimers; clinician review requirements; no `.env`; no real patient images |
| Final evaluation table | `docs/EVALUATION.md`; scaffolding; no fabricated results |

