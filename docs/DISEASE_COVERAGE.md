# Per-disease coverage

Canonical list + metadata: `config/diseases.json`. Loader: `eczema_rag/diseases.py`.
Arabic name, English name, synonyms (+Arabic), required specialty, baseline
urgency (Routine / Soon / Urgent), red flags, emergency warnings, suggested
licensed sources, knowledge status. `review_status=draft_pending_clinician_review`.

**Scope checking** accepts any skin-disease question; **retrieval** returns
nothing when no licensed source exists. **Knowledge status** below reflects
what ships in this repo, not what a future verified deployment can add.

## Source of the list (Derma-Assistant-main)

Cell `label_map` in `derma-assistant.ipynb` maps HAM10000 `nv, mel, bkl, bcc,
akiec, vasc, df`, patient-clinical `NEV, MEL, BCC, ACK, SEK, SCC`, plus
`SkinDisNet` classes; emitted counts list the 12 confirmed outputs. Union (16):

Confirmed outputs (12): Actinic Keratosis; Atopic Dermatitis; Basal Cell
Carcinoma; Contact Dermatitis; Eczema; Melanocytic Nevus; Melanoma; Scabies;
Seborrheic Dermatitis; Seborrheic Keratosis; Squamous Cell Carcinoma; Tinea
Corporis.

Mapped additions (4, HAM10000 `label_map`, not emitted in that run's printed
counts because HAM10000 image matching failed there): Actinic Keratoses and
Intraepithelial Carcinoma (`akiec`); Benign Keratosis-like Lesion (`bkl`);
Vascular Lesion (`vasc`); Dermatofibroma (`df`).

## Coverage matrix

| Disease | Source dataset label(s) | Knowledge corpus | Vision class | Triage | Specialty |
| --- | --- | --- | --- | --- | --- |
| Actinic Keratosis | HAM10000 `akiec`→(note) / patient `ACK`; printed output | pending | pending | yes | Dermatology |
| Actinic Keratoses and Intraepithelial Carcinoma | HAM10000 `akiec` | pending | pending | yes | Dermatology |
| Atopic Dermatitis | SkinDisNet `Atopic Dermatitis`, `Eczema`; atopic PDFs | partial (sourced atopic dermatitis guidelines; atopic-under-12 NICE; AAD sections; flare prevention; phototherapy/systemic) | pending | yes | Dermatology |
| Basal Cell Carcinoma | HAM10000 `bcc`; patient `BCC`; printed output | pending | pending | yes | Dermatology |
| Benign Keratosis-like Lesion | HAM10000 `bkl` | pending | pending | yes | Dermatology |
| Contact Dermatitis | SkinDisNet `Contact Dermatitis`; printed output; contact PDFs | partial (JTF 2015; BAD 2017; atopic trigger/flare docs mention; contact dermatitis specific) | pending | yes | Dermatology |
| Dermatofibroma | HAM10000 `df` | pending | pending | yes | Dermatology |
| Eczema | SkinDisNet `Eczema`; printed output; `Eczema_RAG_CDS` scope | partial | pending | yes | Dermatology |
| Melanocytic Nevus | HAM10000 `nv`; patient `NEV`; printed output | pending | pending | yes | Dermatology |
| Melanoma | HAM10000 `mel`; patient `MEL`; printed output | pending | pending | yes | Dermatology (skin cancer) |
| Scabies | SkinDisNet `Scabies`; printed output | pending | pending | yes | Dermatology |
| Seborrheic Dermatitis | SkinDisNet `Seborrheic Dermatitis`; printed output | pending | pending | yes | Dermatology |
| Seborrheic Keratosis | patient `SEK`; printed output | pending | pending | yes | Dermatology |
| Squamous Cell Carcinoma | patient `SCC`; printed output | pending | pending | yes | Dermatology (skin cancer) |
| Tinea Corporis | SkinDisNet `Tinea Corporis`; printed output | pending | pending | yes | Dermatology |
| Vascular Lesion | HAM10000 `vasc` | pending | pending | yes | Dermatology |

### `Atopic Dermatitis` `akiec` note

HAM10000 `akiec` maps to *Actinic Keratoses and Intraepithelial Carcinoma* in
Derma-Assistant-main; patient-clinical `ACK` maps to *Actinic Keratosis*. Both
canonical names are kept.

## Per-disease scaffolds created

- `data/documents/<slug>/README.md` per disease - licensed source targets +
  pipeline requirements; no fabricated medical content.
- `config/diseases.json` per disease `emergency_warnings`, `red_flags`,
  `symptoms`? (symptoms shown via triage; not fabricated per-disease clinical
  claims); `source_targets`.
- `triage` per-disease baseline + emergency lists; `care_summary` per-disease
  emergency section + specialty.
- `router` per-disease experts `disease_<slug>` + keyword/synonym routing.
- `retriever` per-disease metadata filtering (`chunk_matches_disease`).
- `scope checker` per-disease keywords + canonical names in prompt + fallback;
  broader skin scope incl. unlisted skin diseases.
- `vision` label canonicalization incl. HAM10000 + patient + canonical +
  SkinDisNet aliases; unknown labels not forced.
- `skin_api` N-class ready; reference 3-class checkpoint clearly marked.
