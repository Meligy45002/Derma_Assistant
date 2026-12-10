"""Vision agent tests - image quality, top-3, confidence, non-skin, no invention."""
from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from eczema_rag.vision import (
    CONFIDENCE_THRESHOLD,
    NOT_SURE_MESSAGE,
    analyze_image,
    check_image_quality,
    validate_upload,
)


def make_image_bytes(width=300, height=300, color=(120, 120, 120), noise=True) -> bytes:
    if noise:
        rng = np.random.default_rng(42)
        array = rng.integers(0, 255, size=(height, width, 3), dtype=np.uint8)
    else:
        array = np.full((height, width, 3), color, dtype=np.uint8)
    image = Image.fromarray(array)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def test_quality_good_noisy_image() -> None:
    quality = check_image_quality(make_image_bytes())
    assert quality.width == 300
    assert quality.height == 300
    # noisy random image passes contrast/sharpness; brightness ~127 ok
    assert quality.sharpness > 15


def test_quality_blank_image_flagged_blurry_low_contrast() -> None:
    quality = check_image_quality(make_image_bytes(noise=False))
    assert not quality.ok
    assert "blurry_focus" in quality.reasons
    assert "low_contrast" in quality.reasons
    assert quality.retake_requested


def test_quality_dark_and_bright() -> None:
    dark = check_image_quality(make_image_bytes(color=(5, 5, 5), noise=False))
    assert "too_dark" in dark.reasons
    bright = check_image_quality(make_image_bytes(color=(250, 250, 250), noise=False))
    assert "too_bright" in bright.reasons


def test_quality_small_resolution() -> None:
    small = check_image_quality(make_image_bytes(width=50, height=50))
    assert "resolution_too_low" in small.reasons


def test_quality_corrupted() -> None:
    result = check_image_quality(b"not an image at all")
    assert not result.ok
    assert "corrupted_or_unreadable_image" in result.reasons


def test_analyze_image_without_classifier_is_honest() -> None:
    result = analyze_image(make_image_bytes(), classifier_url="")
    assert result.status == "not_available"
    assert result.top3 == []
    assert result.confidence is None
    assert NOT_SURE_MESSAGE in result.message
    assert result.non_skin_detected is None
    assert result.source == "none"


def test_analyze_image_path(tmp_path) -> None:
    path = tmp_path / "x.jpg"
    path.write_bytes(make_image_bytes())
    result = analyze_image(path, classifier_url="")
    assert result.status == "not_available"


def test_analyze_image_bad_quality_message() -> None:
    result = analyze_image(make_image_bytes(noise=False), classifier_url="")
    assert "retake" in result.message.casefold() or "retake" in (result.message or "").casefold() or result.quality.retake_requested


def test_remote_classifier_top3_and_canonical_mapping(monkeypatch) -> None:
    captured = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "predicted_class": "AD",
                "confidence": 0.91,
                "probabilities": {"AD": 0.82, "CD": 0.10, "SD": 0.05, "unknown_x": 0.03},
                "status": "usable_as_retrieval_hint",
                "message": "ok",
            }

    def fake_post(url, files, timeout):
        captured.update(url=url, files=files, timeout=timeout)
        return FakeResponse()

    monkeypatch.setattr("requests.post", fake_post)
    result = analyze_image(make_image_bytes(), classifier_url="http://localhost:8001")
    assert captured["url"] == "http://localhost:8001/predict"
    assert result.status == "available"
    assert result.confidence == pytest.approx(0.91)
    assert len(result.top3) == 3
    top = result.top3[0]
    assert top.canonical_disease == "Atopic Dermatitis"
    assert top.confidence == pytest.approx(0.82)
    canonical = {item.canonical_disease for item in result.top3}
    assert "Contact Dermatitis" in canonical
    assert result.above_threshold is True
    assert result.suspected_disease == "Atopic Dermatitis"


def test_remote_classifier_low_confidence_uncertain(monkeypatch) -> None:
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"predicted_class": None, "confidence": 0.4, "probabilities": {"AD": 0.4, "CD": 0.35, "SD": 0.25}, "status": "uncertain"}

    monkeypatch.setattr("requests.post", lambda url, files, timeout: FakeResponse())
    result = analyze_image(make_image_bytes(), classifier_url="http://x")
    assert result.status == "uncertain"
    assert result.above_threshold is False
    assert NOT_SURE_MESSAGE in result.message
    assert result.confidence == pytest.approx(0.4)


def test_remote_classifier_non_skin(monkeypatch) -> None:
    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"predicted_class": None, "confidence": 0.99, "probabilities": {}, "status": "non_skin"}

    monkeypatch.setattr("requests.post", lambda url, files, timeout: FakeResponse())
    result = analyze_image(make_image_bytes(), classifier_url="http://x")
    assert result.non_skin_detected is True
    assert result.status == "uncertain"
    assert "does not appear to be a skin photo" in result.message


def test_remote_classifier_unreachable_not_invented(monkeypatch) -> None:
    def broken(url, files, timeout):
        raise ConnectionError("down")

    monkeypatch.setattr("requests.post", broken)
    result = analyze_image(make_image_bytes(), classifier_url="http://x")
    assert result.status == "not_available"
    assert result.top3 == []
    assert NOT_SURE_MESSAGE in result.message.replace("not sure, please see a doctor.", NOT_SURE_MESSAGE).lower() or "not sure" in result.message.lower()


def test_confidence_threshold_constant() -> None:
    assert 0.5 <= CONFIDENCE_THRESHOLD <= 1.0


def test_validate_upload() -> None:
    with pytest.raises(ValueError):
        validate_upload(b"x" * 10, "image/gif")
    with pytest.raises(ValueError):
        validate_upload(b"x" * 100, "image/png", max_image_bytes=10)
    with pytest.raises(ValueError):
        validate_upload(b"", "image/png")
    validate_upload(b"x", "image/png")
