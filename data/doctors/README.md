# Doctors & Hospitals

`doctors.csv` ships with **headers only**. No real doctor data is invented. Populate it with
verified records from cooperating clinicians or permitted public sources (never scrape a site
without permission); record `source` per row. Missing values are filled with neutral defaults
("Not specified" etc.) and **no doctor is dropped** for incomplete fields.

## `doctors.csv` columns

| Column | Meaning |
| --- | --- |
| `name` | Doctor name (or clinic name) |
| `specialty` | e.g. Dermatology, Pediatric Dermatology, Dermatologic Surgery, Skin Cancer, Allergy |
| `hospital_or_clinic` | Affiliation / clinic name |
| `address` | Street address |
| `city` | City |
| `latitude` / `longitude` | Coordinates (geocode once, cache; fill if known) |
| `phone` | Telephone |
| `hours` | Working hours |
| `price_optional` | Consultation price, optional |
| `languages` | Comma-separated languages |
| `diseases_treated` | Comma-separated diseases (canonical names from `config/diseases.json` preferred) |
| `has_emergency` | true/false - hospital has emergency capability (relevant for Urgent) |
| `map_link_override` | Optional explicit map link; otherwise generated from address/coordinates |
| `source` | Provenance of this row |
| `notes` | Free notes |

## `doctor_treatments.csv` (Treatment Agent source - only source of treatment claims)

| Column | Meaning |
| --- | --- |
| `doctor_name` | Matches `doctors.csv` name |
| `disease` | Condition the recommendation is for (canonical name preferred) |
| `recommendation` | What the doctor recommends, in their words; **no doses unless written in the data** |
| `source` | Citation: doctor + document + page/section if available |
| `notes` | Optional context |

Every treatment statement in outputs must be phrased as "Dr. X recommends … for cases of …"
with its `source`. If no information exists, outputs say so explicitly. Nothing here is medical
advice; every summary requires human clinician review.
