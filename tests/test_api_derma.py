"""API tests for Derma Assistant endpoints (+ expanded scope, consent, limits)."""
from __future__ import annotations

import io

from fastapi.testclient import TestClient
from PIL import Image

from api.dependencies import get_orchestrator, get_service
from api.main import app
from eczema_rag.orchestrator import CASE_STORE, DermaOrchestrator

client = TestClient(app)

_saved_overrides: dict = {}


def setup_function() -> None:
    CASE_STORE.clear()
    _saved_overrides.clear()
    _saved_overrides.update(app.dependency_overrides)
    app.dependency_overrides.pop(get_service, None)
    app.dependency_overrides.pop(get_orchestrator, None)


def teardown_function() -> None:
    app.dependency_overrides.clear()
    app.dependency_overrides.update(_saved_overrides)


def make_image_bytes(fmt="JPEG") -> bytes:
    array = __import__("numpy").random.default_rng(1).integers(0, 255, size=(300, 300, 3), dtype=__import__("numpy").uint8)
    image = Image.fromarray(array)
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def test_analyze_text_only_in_scope_contact_dermatitis() -> None:
    response = client.post("/analyze", data={"symptoms": "I think I have contact dermatitis; itchy rash from detergent", "duration": "2 days", "fever": "no"})
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["answer_status"] == "analyzed"
    assert payload["scope_check"]["in_scope"] is True
    assert payload["suspected_disease"] == "Contact Dermatitis"
    assert payload["urgency"] in {"Routine", "Soon", "Urgent"}
    assert payload["disclaimer"]
    assert payload["triage_questions"]
    assert payload["care_summary"]
    assert payload["case_id"]


def test_analyze_all_skin_disease_scope_not_just_eczema() -> None:
    for condition in ("melanoma", "psoriasis", "scabies", "tinea corporis", "acne", "vitiligo", "alopecia areata", "basal cell carcinoma", "actinic keratosis", "التهاب الجلد التأتبي"):
        response = client.post("/analyze", data={"symptoms": f"Question about {condition}; what are the symptoms?"})
        assert response.status_code == 200, condition
        payload = response.json()
        assert payload["scope_check"]["in_scope"] is True, condition
        assert payload["answer_status"] == "analyzed", condition


def test_analyze_out_of_scope_fails_closed() -> None:
    response = client.post("/analyze", data={"symptoms": "What is the current stock price of Tesla?"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["answer_status"] == "out_of_scope"
    assert payload["scope_check"]["in_scope"] is False
    assert payload["top3"] == []
    assert payload["treatments"] == []


def test_analyze_requires_content() -> None:
    response = client.post("/analyze", data={"symptoms": ""})
    assert response.status_code == 422


def test_analyze_image_requires_consent() -> None:
    response = client.post(
        "/analyze",
        data={"symptoms": "itchy rash"},
        files={"image": ("rash.jpg", make_image_bytes(), "image/jpeg")},
    )
    assert response.status_code == 422
    assert "consent" in response.json()["detail"].lower()


def test_analyze_image_consent_and_limits() -> None:
    ok = client.post(
        "/analyze",
        data={"symptoms": "itchy rash", "consent": "true"},
        files={"image": ("rash.jpg", make_image_bytes(), "image/jpeg")},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["image_provided"] is True
    assert ok.json()["image_stored"] is False

    bad_type = client.post(
        "/analyze",
        data={"symptoms": "itchy rash", "consent": "true"},
        files={"image": ("rash.gif", b"gif", "image/gif")},
    )
    assert bad_type.status_code == 415

    empty = client.post(
        "/analyze",
        data={"symptoms": "itchy rash", "consent": "true"},
        files={"image": ("rash.jpg", b"", "image/jpeg")},
    )
    assert empty.status_code in {400, 413}

    too_big = client.post(
        "/analyze",
        data={"symptoms": "itchy rash", "consent": "true"},
        files={"image": ("rash.jpg", b"x" * (settings_max_bytes() + 10), "image/jpeg")},
    )
    assert too_big.status_code == 413


def settings_max_bytes() -> int:
    from api.main import settings

    return int(settings.max_image_bytes)


def test_report_requires_consent_and_stored_case() -> None:
    missing = client.post("/report", json={"case_id": "NOPE", "language": "en"})
    assert missing.status_code == 404

    analyzed = client.post("/analyze", data={"symptoms": "contact dermatitis; itchy rash", "consent": "true"})
    case_id = analyzed.json()["case_id"]
    report = client.post("/report", json={"case_id": case_id, "language": "en"})
    assert report.status_code == 200, report.text
    assert report.headers["content-type"].startswith("application/pdf")
    assert report.content.startswith(b"%PDF")
    assert len(report.content) > 1000


def test_report_language_arabic() -> None:
    analyzed = client.post("/analyze", data={"symptoms": "eczema; itchy dry skin", "consent": "true", "language": "ar"})
    case_id = analyzed.json()["case_id"]
    report = client.post("/report", json={"case_id": case_id, "language": "ar"})
    assert report.status_code == 200
    assert report.content.startswith(b"%PDF")


def test_doctors_endpoint() -> None:
    response = client.get("/doctors", params={"disease": "Contact Dermatitis", "specialty": "Dermatology", "city": "Cairo", "urgency": "Soon", "top_k": 3})
    assert response.status_code == 200
    payload = response.json()
    assert payload["matches"] == []
    assert payload["total_doctors"] == 0
    assert payload["location_provided"] is True
    assert payload["specialty"] == "Dermatology"

    bad_urgency = client.get("/doctors", params={"urgency": "whenever"})
    assert bad_urgency.status_code == 422


def test_followup() -> None:
    first = client.post("/analyze", data={"symptoms": "contact dermatitis; itchy rash", "consent": "true"})
    case_id = first.json()["case_id"]
    followup = client.post("/followup", data={"case_id": case_id, "symptoms": "contact dermatitis; fever; spreading redness", "fever": "yes", "spread": "yes"})
    assert followup.status_code == 200, followup.text
    payload = followup.json()
    assert payload["followup_of"] == case_id
    assert payload["comparison"]["changes"]

    unknown = client.post("/followup", data={"case_id": "NOPE", "symptoms": "x"})
    assert unknown.status_code == 404


def test_health_expanded_scope() -> None:
    response = client.get("/health")
    # health needs real collection; it may 503 if missing; check app route exists instead
    assert response.status_code in {200, 503}
    if response.status_code == 200:
        assert response.json().get("scope") == "all_skin_diseases"


def test_chat_and_retrieve_still_registered() -> None:
    paths = {route.path for route in app.routes}
    for path in ("/chat", "/retrieve", "/health", "/analyze", "/report", "/doctors", "/followup"):
        assert path in paths, path
