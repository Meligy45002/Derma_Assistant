"""Doctor Finder tests - Haversine, filters, urgency ranking, fallbacks, no invention."""
from __future__ import annotations

from eczema_rag.doctor_finder import (
    DOCTOR_COLUMNS,
    Doctor,
    find_doctors,
    haversine_km,
    load_doctors,
    map_link_for,
    specialty_match,
)


def test_haversine_zero_and_known_distance() -> None:
    assert haversine_km(30.0, 31.0, 30.0, 31.0) == 0
    # 1 degree latitude ~ 111.19 km
    assert haversine_km(30.0, 31.0, 31.0, 31.0) == __import__("pytest").approx(111.19, abs=0.5)
    # symmetric
    a = haversine_km(30.04, 31.23, 30.05, 31.24)
    b = haversine_km(30.05, 31.24, 30.04, 31.23)
    assert a == __import__("pytest").approx(b, rel=1e-9)


def test_specialty_match() -> None:
    assert specialty_match("Dermatology", "Dermatology")
    assert specialty_match("Dermatology", "dermatologist")
    assert specialty_match("Dermatology", "skin doctor")
    assert specialty_match("Pediatric Dermatology", "Dermatology")
    assert not specialty_match("Cardiology", "Dermatology")
    assert specialty_match("Dermatology", "")


def test_find_doctors_empty_pool_honest() -> None:
    result = find_doctors(specialty="Dermatology", city="Cairo", doctors=[])
    assert result["matches"] == []
    assert result["total_doctors"] == 0
    assert result["location_provided"] is True
    assert any("No verified doctor records" in note for note in result["location_notes"])


def test_find_doctors_specialty_distance_and_outputs() -> None:
    pool = [
        Doctor(name="Dr. Near Skin", specialty="Dermatology", hospital_or_clinic="Clinic A", address="1 St", city="Cairo", latitude=30.0, longitude=31.0, phone="123", hours="9-5", languages=["Arabic", "English"], source="verified"),
        Doctor(name="Dr. Far Skin", specialty="Dermatology", hospital_or_clinic="Clinic B", address="2 St", city="Cairo", latitude=30.5, longitude=31.5, phone="456", source="verified"),
        Doctor(name="Dr. Heart", specialty="Cardiology", hospital_or_clinic="Hospital", address="3 St", city="Cairo", latitude=30.01, longitude=31.01, source="verified"),
    ]
    result = find_doctors(specialty="Dermatology", latitude=30.0, longitude=31.0, urgency="Routine", top_n=3, doctors=pool)
    matches = result["matches"]
    assert matches, result
    assert matches[0]["name"] == "Dr. Near Skin"
    names = [match["name"] for match in matches]
    assert "Dr. Heart" not in names or len(names) == len(pool)  # only fall back when no specialty match
    # exact specialty pool exists -> heart excluded
    assert "Dr. Heart" not in names
    match = matches[0]
    for key in ("name", "distance_km", "address", "phone", "map_link", "hours", "languages", "city", "specialty", "hospital_or_clinic"):
        assert key in match
    assert match["distance_km"] == 0
    assert match["map_link"].startswith("https://www.google.com/maps")


def test_find_doctors_specialty_filter_prefers_dermatology() -> None:
    pool = [
        Doctor(name="Dr. Heart", specialty="Cardiology"),
        Doctor(name="Dr. Skin", specialty="Dermatology", latitude=30, longitude=31),
    ]
    result = find_doctors(specialty="Dermatology", latitude=30, longitude=31, doctors=pool)
    assert result["matches"][0]["name"] == "Dr. Skin"


def test_find_doctors_urgent_prefers_emergency_hospital() -> None:
    pool = [
        Doctor(name="Dr. Clinic", specialty="Dermatology", hospital_or_clinic="Clinic", latitude=30.0, longitude=31.0, has_emergency=False),
        Doctor(name="Dr. Hospital", specialty="Dermatology", hospital_or_clinic="General Hospital", latitude=30.02, longitude=31.02, has_emergency=True),
    ]
    result = find_doctors(specialty="Dermatology", latitude=30.0, longitude=31.0, urgency="Urgent", top_n=1, doctors=pool)
    assert result["matches"][0]["name"] == "Dr. Hospital"


def test_find_doctors_city_fallback_without_gps() -> None:
    pool = [
        Doctor(name="Dr. A", specialty="Dermatology", city="Giza", address="x"),
        Doctor(name="Dr. B", specialty="Dermatology", city="Cairo", address="y"),
    ]
    result = find_doctors(specialty="Dermatology", city="Cairo", urgency="Routine", top_n=1, doctors=pool)
    assert result["matches"][0]["name"] == "Dr. B"
    assert any("city" in note.casefold() for note in result["location_notes"])


def test_find_doctors_no_location_still_returns() -> None:
    pool = [Doctor(name="Dr. B", specialty="Dermatology"), Doctor(name="Dr. A", specialty="Dermatology")]
    result = find_doctors(specialty="Dermatology", doctors=pool, top_n=3)
    assert len(result["matches"]) == 2
    assert any("No location" in note or "location" in note.casefold() for note in result["location_notes"])


def test_find_doctors_disease_filter() -> None:
    pool = [
        Doctor(name="Dr. A", specialty="Dermatology", diseases_treated=["Contact Dermatitis"]),
        Doctor(name="Dr. B", specialty="Dermatology", diseases_treated=["Melanoma"]),
    ]
    result = find_doctors(specialty="Dermatology", disease="Contact Dermatitis", doctors=pool)
    assert result["matches"][0]["name"] == "Dr. A"


def test_missing_fields_filled_never_dropped(tmp_path) -> None:
    csv_path = tmp_path / "doctors.csv"
    csv_path.write_text("name\nDr. Only Name\nAnother\n", encoding="utf-8")
    doctors = load_doctors(csv_path)
    assert len(doctors) == 2
    for doctor in doctors:
        assert doctor.specialty == "Dermatology"
        assert doctor.phone == "Not specified"
        assert doctor.hospital_or_clinic == "Not specified"
        assert doctor.languages == ["Not specified"]
        assert doctor.hours == "Not specified"


def test_doctor_columns_schema() -> None:
    for column in ("name", "specialty", "hospital_or_clinic", "address", "city", "latitude", "longitude", "phone", "hours", "price_optional", "languages", "diseases_treated", "has_emergency", "map_link", "source", "notes"):
        # accept either map_link_override or map_link in schema; our column set uses map_link_override
        if column == "map_link":
            assert "map_link_override" in DOCTOR_COLUMNS
        else:
            assert column in DOCTOR_COLUMNS, column


def test_map_link_address_fallback() -> None:
    doctor = Doctor(name="Dr. X", address="1 Main St", city="Cairo")
    link = map_link_for(doctor)
    assert link.startswith("https://www.google.com/maps/search/?api=1&query=")
    assert "Dr.%20X" in link or "Dr.+X" in link
