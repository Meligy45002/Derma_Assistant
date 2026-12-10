"""Doctor Finder: nearest relevant doctor / hospital, Haversine + filtering.

Data contract (``data/doctors/doctors.csv``), per the Derma Assistant plans:
    name, specialty, hospital_or_clinic, address, city, latitude, longitude,
    phone, hours, price_optional, languages, diseases_treated, has_emergency,
    map_link_override, source, notes

Rules:
- Haversine distance when coordinates are available.
- Specialty filter first, then distance ranking.
- Urgency-aware ranking: Urgent prefers nearest hospital/clinic with emergency
  capability; Soon prefers nearest matching specialist; Routine nearest match.
- If location is unavailable, ask for a city / fall back to city matching or an
  unsorted list rather than failing.
- Missing values are filled with neutral defaults; a doctor is never dropped
  for incomplete fields. No real doctor data is invented; ship an empty template
  and require verified sourcing (plan: collect from cooperating clinicians or
  permitted public sources; never scrape without permission).
"""
from __future__ import annotations

import csv
import math
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .diseases import canonical_disease, specialty_for_disease

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DOCTORS_PATH = PROJECT_ROOT / "data" / "doctors" / "doctors.csv"

DOCTOR_COLUMNS = [
    "name", "specialty", "hospital_or_clinic", "address", "city",
    "latitude", "longitude", "phone", "hours", "price_optional",
    "languages", "diseases_treated", "has_emergency", "map_link_override",
    "source", "notes",
]

SPECIALTY_ALIASES = {
    "dermatology": "dermatology",
    "dermatologist": "dermatology",
    "skin": "dermatology",
    "skin doctor": "dermatology",
    "dermatology and venereology": "dermatology",
    "dermatology, venereology": "dermatology",
    "pediatric dermatology": "pediatric dermatology",
    "paediatric dermatology": "pediatric dermatology",
    "children dermatology": "pediatric dermatology",
    "skin cancer": "skin cancer",
    "skin cancer surgery": "skin cancer",
    "dermatologic surgery": "dermatologic surgery",
    "dermatology surgery": "dermatologic surgery",
    "allergy": "allergy",
    "allergy and immunology": "allergy",
    "allergology": "allergy",
    "family medicine": "family medicine",
    "general practice": "family medicine",
    "gp": "family medicine",
    "جلدية": "dermatology",
    "طبيب جلدية": "dermatology",
    "دكتور جلدية": "dermatology",
}


def _norm(value: str) -> str:
    return " ".join((value or "").casefold().split())


def _split_list(value: str | None) -> list[str]:
    if not value:
        return []
    parts = [part.strip() for part in value.replace(";", ",").replace("|", ",").split(",")]
    return [part for part in parts if part]


def _to_float(value: str | float | int | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_bool(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if not value:
        return False
    return str(value).strip().casefold() in {"1", "true", "yes", "y", "on", "urgent", "hospital", "emergency"}


@dataclass(slots=True)
class Doctor:
    name: str = "Not specified"
    specialty: str = "Dermatology"
    hospital_or_clinic: str = "Not specified"
    address: str = ""
    city: str = ""
    latitude: float | None = None
    longitude: float | None = None
    phone: str = "Not specified"
    hours: str = "Not specified"
    price_optional: str = ""
    languages: list[str] = field(default_factory=list)
    diseases_treated: list[str] = field(default_factory=list)
    has_emergency: bool = False
    map_link_override: str = ""
    source: str = "Not specified"
    notes: str = ""

    @property
    def display_name(self) -> str:
        return self.name or "Not specified"


@dataclass(slots=True)
class DoctorMatch:
    name: str
    specialty: str
    hospital_or_clinic: str
    address: str
    city: str
    phone: str
    hours: str
    languages: list[str]
    distance_km: float | None
    map_link: str
    match_reasons: list[str]
    diseases_treated: list[str] = field(default_factory=list)
    has_emergency: bool = False
    source: str = "Not specified"
    price_optional: str = ""
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "specialty": self.specialty,
            "hospital_or_clinic": self.hospital_or_clinic,
            "address": self.address,
            "city": self.city,
            "phone": self.phone,
            "hours": self.hours,
            "price_optional": self.price_optional,
            "languages": list(self.languages),
            "diseases_treated": list(self.diseases_treated),
            "distance_km": round(self.distance_km, 2) if self.distance_km is not None else None,
            "map_link": self.map_link,
            "has_emergency": self.has_emergency,
            "match_reasons": list(self.match_reasons),
            "source": self.source,
            "notes": self.notes,
        }


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometres."""
    radius_km = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return radius_km * c


def load_doctors(path: Path | str | None = None) -> list[Doctor]:
    """Load doctors.csv; fill defaults; never drop a doctor for missing fields."""
    csv_path = Path(path) if path else DEFAULT_DOCTORS_PATH
    if not csv_path.is_file():
        return []
    doctors: list[Doctor] = []
    with csv_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        for raw in reader:
            if not any((value or "").strip() for value in raw.values()):
                continue
            name = (raw.get("name") or raw.get("doctor_name") or raw.get("full_name") or "").strip()
            specialty = (raw.get("specialty") or raw.get("speciality") or "").strip()
            hospital = (raw.get("hospital_or_clinic") or raw.get("hospital") or raw.get("clinic") or raw.get("hospital/clinic") or "").strip()
            address = (raw.get("address") or "").strip()
            city = (raw.get("city") or raw.get("location_city") or "").strip()
            phone = (raw.get("phone") or raw.get("telephone") or raw.get("tel") or "").strip()
            hours = (raw.get("hours") or raw.get("working_hours") or raw.get("hours_of_work") or "").strip()
            languages = _split_list(raw.get("languages") or raw.get("language"))
            diseases = _split_list(raw.get("diseases_treated") or raw.get("diseases") or raw.get("conditions_treated") or "")
            diseases = [canonical_disease(item) or item for item in diseases]
            doctors.append(
                Doctor(
                    name=name or "Not specified",
                    specialty=specialty or "Dermatology",
                    hospital_or_clinic=hospital or "Not specified",
                    address=address,
                    city=city,
                    latitude=_to_float(raw.get("latitude") or raw.get("lat")),
                    longitude=_to_float(raw.get("longitude") or raw.get("lng") or raw.get("long") or raw.get("lon")),
                    phone=phone or "Not specified",
                    hours=hours or "Not specified",
                    price_optional=(raw.get("price_optional") or raw.get("price") or raw.get("fee") or "").strip(),
                    languages=languages or ["Not specified"],
                    diseases_treated=diseases,
                    has_emergency=_to_bool(raw.get("has_emergency") or raw.get("emergency") or raw.get("emergency_department")),
                    map_link_override=(raw.get("map_link_override") or raw.get("map_link") or raw.get("map_url") or "").strip(),
                    source=(raw.get("source") or raw.get("data_source") or "Not specified").strip() or "Not specified",
                    notes=(raw.get("notes") or "").strip(),
                )
            )
    return doctors


def map_link_for(doctor: Doctor) -> str:
    if doctor.map_link_override:
        return doctor.map_link_override
    if doctor.latitude is not None and doctor.longitude is not None:
        return f"https://www.google.com/maps/search/?api=1&query={doctor.latitude},{doctor.longitude}"
    query_parts = [part for part in (doctor.name, doctor.address, doctor.city, doctor.hospital_or_clinic) if part and part != "Not specified"]
    if query_parts:
        from urllib.parse import quote_plus

        return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(" ".join(query_parts))
    return ""


def _normalize_specialty(value: str) -> str:
    normalized = _norm(value)
    return SPECIALTY_ALIASES.get(normalized, normalized)


def specialty_match(doctor_specialty: str, requested: str) -> bool:
    if not requested:
        return True
    requested_norm = _normalize_specialty(requested)
    offered_norm = _normalize_specialty(doctor_specialty)
    if not offered_norm:
        return False
    if requested_norm in offered_norm or offered_norm in requested_norm:
        return True
    # Dermatology is the shared baseline for all skin-disease referrals.
    return requested_norm == "dermatology" and "dermatology" in offered_norm


def find_doctors(
    specialty: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    city: str | None = None,
    urgency: str = "Routine",
    top_n: int = 3,
    disease: str | None = None,
    path: Path | str | None = None,
    doctors: list[Doctor] | None = None,
) -> dict[str, Any]:
    """Return ranked matches + location metadata. Never fails on missing fields."""
    pool = list(doctors) if doctors is not None else load_doctors(path)
    requested_specialty = (specialty or "").strip() or specialty_for_disease(disease, "Dermatology")
    has_location = latitude is not None and longitude is not None
    city_norm = _norm(city or "")

    notes: list[str] = []
    if not has_location:
        if city:
            notes.append("No GPS coordinates; results are filtered/ranked by city name.")
        else:
            notes.append("No location available; ask for a city or GPS location. Returning unsorted matches.")

    if not pool:
        notes.append("No verified doctor records are loaded; add verified entries to data/doctors/doctors.csv.")
        return {
            "matches": [],
            "specialty": requested_specialty,
            "location_notes": notes,
            "total_doctors": 0,
            "location_provided": has_location or bool(city),
        }

    canonical = canonical_disease(disease) if disease else None

    def disease_match(doctor: Doctor) -> bool:
        if not canonical and not disease:
            return True
        target = _norm(canonical or disease or "")
        for treated in doctor.diseases_treated:
            if _norm(treated) == target or _norm(treated) in target or target in _norm(treated):
                return True
        return False

    specialty_pool = [doctor for doctor in pool if specialty_match(doctor.specialty, requested_specialty)]
    scope_pool = specialty_pool or pool
    if not specialty_pool:
        notes.append(f"No exact specialty match for {requested_specialty!r}; returning nearest verified doctors instead.")

    disease_pool = [doctor for doctor in scope_pool if disease_match(doctor)]
    if disease_pool:
        scope_pool = disease_pool

    def distance_of(doctor: Doctor) -> float | None:
        if not has_location or doctor.latitude is None or doctor.longitude is None:
            return None
        return haversine_km(float(latitude), float(longitude), doctor.latitude, doctor.longitude)

    def rank_key(doctor: Doctor) -> tuple:
        distance = distance_of(doctor)
        city_miss = 1 if city_norm and _norm(doctor.city) != city_norm and city_norm not in _norm(doctor.city + " " + doctor.address) else 0
        distance_key = distance if distance is not None else float("inf")
        urgency_bonus = 0
        if urgency == "Urgent":
            # Urgent cases prefer nearest hospital/clinic with emergency
            # capability; emergency capability ranks first, distance breaks ties.
            urgency_bonus = 0 if doctor.has_emergency else 1
        elif urgency == "Soon":
            urgency_bonus = 0 if specialty_match(doctor.specialty, requested_specialty) else 1
        # City match can rescue when GPS is absent.
        if not has_location and city_norm:
            return (city_miss, urgency_bonus, _norm(doctor.name))
        return (urgency_bonus, distance_key, _norm(doctor.name))

    ranked = sorted(scope_pool, key=rank_key)
    if city_norm and not has_location:
        in_city = [doctor for doctor in ranked if _norm(doctor.city) == city_norm or city_norm in _norm(doctor.city + " " + doctor.address)]
        if in_city:
            ranked = in_city + [doctor for doctor in ranked if doctor not in in_city]

    matches: list[DoctorMatch] = []
    for doctor in ranked[: max(1, top_n)]:
        reasons: list[str] = []
        if specialty_match(doctor.specialty, requested_specialty):
            reasons.append(f"specialty match: {doctor.specialty}")
        distance = distance_of(doctor)
        if distance is not None:
            reasons.append(f"distance {distance:.1f} km")
        elif city_norm and (_norm(doctor.city) == city_norm or city_norm in _norm(doctor.city + " " + doctor.address)):
            reasons.append(f"city match: {doctor.city}")
        if urgency == "Urgent":
            if doctor.has_emergency:
                reasons.append("emergency capability")
            if doctor.hospital_or_clinic != "Not specified":
                reasons.append("hospital/clinic referral")
        if canonical and canonical in doctor.diseases_treated:
            reasons.append(f"lists {canonical}")
        matches.append(
            DoctorMatch(
                name=doctor.display_name,
                specialty=doctor.specialty,
                hospital_or_clinic=doctor.hospital_or_clinic,
                address=doctor.address,
                city=doctor.city,
                phone=doctor.phone,
                hours=doctor.hours,
                languages=list(doctor.languages),
                distance_km=distance,
                map_link=map_link_for(doctor),
                match_reasons=reasons,
                diseases_treated=list(doctor.diseases_treated),
                has_emergency=doctor.has_emergency,
                source=doctor.source,
                price_optional=doctor.price_optional,
                notes=doctor.notes,
            )
        )

    return {
        "matches": [match.to_dict() for match in matches],
        "specialty": requested_specialty,
        "location_notes": notes,
        "total_doctors": len(pool),
        "location_provided": has_location or bool(city),
    }
