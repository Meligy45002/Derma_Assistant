"""Treatment Info Agent: what real doctors recommend - and nothing else.

RAG over the doctors' treatment file only (``data/doctors/doctor_treatments.csv``
plus any per-doctor JSON files in ``data/doctors/treatments/``). Output form:
"Dr. X recommends … for cases of …" with its source. No doses, drugs, or
regimens are invented; no doses are shown unless written in the data. When no
information exists, output says so explicitly. Every output carries the standing
disclaimer that listed treatments do not replace a doctor's examination.
"""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .diseases import canonical_disease

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TREATMENTS_CSV = PROJECT_ROOT / "data" / "doctors" / "doctor_treatments.csv"
DEFAULT_TREATMENTS_DIR = PROJECT_ROOT / "data" / "doctors" / "treatments"

DISCLAIMER = (
    "Treatments listed are only those recorded in the doctors' data with sources; "
    "nothing here replaces a doctor's examination. No drug name or dose appears "
    "unless it comes from the doctors' file or a cited document. Consult a "
    "qualified dermatologist before starting, stopping, or changing any treatment."
)

TREATMENT_COLUMNS = ["doctor_name", "disease", "recommendation", "source", "notes"]

DISEASE_KEYS = ("disease", "condition", "for", "for_cases_of", "for_disease")
RECOMMENDATION_KEYS = ("recommendation", "recommends", "treatment", "advice", "recommended_treatment", "what")
SOURCE_KEYS = ("source", "citation", "reference", "evidence")
DOCTOR_KEYS = ("doctor_name", "doctor", "name", "physician")


@dataclass(slots=True)
class TreatmentItem:
    doctor_name: str
    disease: str
    recommendation: str
    source: str
    notes: str = ""
    canonical_disease: str | None = None

    @property
    def statement(self) -> str:
        disease_phrase = self.disease or "the relevant condition"
        recommendation = self.recommendation.strip()
        if recommendation.lower().startswith(("dr.", "doctor ", "dr ", "prof.")):
            base = recommendation
        else:
            who = self.doctor_name or "The treating doctor"
            base = f"{who} recommends {recommendation} for cases of {disease_phrase}."
        source = f" [source: {self.source}]" if self.source else ""
        return base + source

    def to_dict(self) -> dict[str, Any]:
        return {
            "doctor_name": self.doctor_name,
            "disease": self.disease,
            "canonical_disease": self.canonical_disease,
            "recommendation": self.recommendation,
            "source": self.source,
            "notes": self.notes,
            "statement": self.statement,
        }


@dataclass(slots=True)
class TreatmentResult:
    disease: str
    canonical_disease: str | None
    items: list[TreatmentItem] = field(default_factory=list)
    statement: str = ""
    disclaimer: str = DISCLAIMER
    no_information: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "disease": self.disease,
            "canonical_disease": self.canonical_disease,
            "items": [item.to_dict() for item in self.items],
            "statement": self.statement,
            "disclaimer": self.disclaimer,
            "no_information": self.no_information,
        }


def _pick(row: dict[str, Any], keys: tuple[str, ...]) -> str:
    for key in keys:
        value = row.get(key)
        if value is not None and str(value).strip():
            return str(value).strip()
    return ""


def _load_csv_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        return [dict(row) for row in csv.DictReader(stream)]


def _load_json_per_doctor(directory: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not directory.is_dir():
        return rows
    for file in sorted(directory.glob("*.json")):
        try:
            payload = json.loads(file.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        if isinstance(payload, list):
            for item in payload:
                if isinstance(item, dict):
                    rows.append(item)
            continue
        if not isinstance(payload, dict):
            continue
        doctor_name = _pick(payload, DOCTOR_KEYS) or file.stem
        recommendations = payload.get("recommendations") or payload.get("treatments") or payload.get("items") or []
        if isinstance(recommendations, dict):
            recommendations = [recommendations]
        for rec in recommendations:
            if not isinstance(rec, dict):
                continue
            merged = {"doctor_name": doctor_name, **rec}
            if "source" not in merged or not merged["source"]:
                merged["source"] = _pick(payload, SOURCE_KEYS) or f"per-doctor file {file.name}"
            rows.append(merged)
    return rows


def load_treatment_rows(
    csv_path: Path | str | None = None,
    treatments_dir: Path | str | None = None,
) -> list[dict[str, Any]]:
    csv_file = Path(csv_path) if csv_path else DEFAULT_TREATMENTS_CSV
    directory = Path(treatments_dir) if treatments_dir else DEFAULT_TREATMENTS_DIR
    return _load_csv_rows(csv_file) + _load_json_per_doctor(directory)


def recommend_treatments(
    disease: str,
    top_k: int = 5,
    path: Path | str | None = None,
    treatments_dir: Path | str | None = None,
) -> TreatmentResult:
    canonical = canonical_disease(disease) or disease
    rows = load_treatment_rows(csv_path=path, treatments_dir=treatments_dir)
    target = (canonical or disease or "").casefold()

    matches: list[TreatmentItem] = []
    for row in rows:
        recommendation = _pick(row, RECOMMENDATION_KEYS)
        if not recommendation:
            continue
        source_value = _pick(row, SOURCE_KEYS)
        if not source_value:
            # Every treatment output must carry its source; unsourced rows are
            # treated as no information rather than unsupported claims.
            continue
        raw_disease = _pick(row, DISEASE_KEYS)
        canonical_row = canonical_disease(raw_disease) or raw_disease
        matches_disease = (
            not raw_disease
            or target in raw_disease.casefold()
            or raw_disease.casefold() in target
            or (canonical_row or "").casefold() == target
        )
        if not matches_disease:
            continue
        matches.append(
            TreatmentItem(
                doctor_name=_pick(row, DOCTOR_KEYS) or "The treating doctor",
                disease=raw_disease or canonical or disease,
                recommendation=recommendation,
                source=source_value,
                notes=_pick(row, ("notes", "note", "comment")) or "",
                canonical_disease=canonical_disease(raw_disease),
            )
        )

    selected = matches[: max(1, top_k)]
    if selected:
        statement = "\n".join(f"- {item.statement}" for item in selected)
        no_information = False
    else:
        pretty = canonical or disease or "this condition"
        statement = (
            f"No doctor-recommended treatment information exists in the data for {pretty}. "
            "Please consult a qualified dermatologist."
        )
        no_information = True

    return TreatmentResult(
        disease=disease,
        canonical_disease=canonical_disease(disease),
        items=selected,
        statement=statement,
        no_information=no_information,
    )
