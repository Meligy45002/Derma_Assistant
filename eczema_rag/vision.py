"""Vision Agent: image-quality checks + pluggable skin classifier.

Returns top-3 candidate conditions with confidence, overall confidence, and
image quality. Without a trained checkpoint or a reachable classifier service,
it returns ``not_available`` and a "not sure, please see a doctor" message; it
never invents a diagnosis. A classifier result is always only a retrieval hint,
never a confirmed diagnosis.

Confidence threshold: below it, the result is marked uncertain and per the
project rules the treatment section is hidden and the user is referred to a
doctor. Non-skin image detection is attempted when a classifier is available;
otherwise ``non_skin_detected`` is None (unknown), never silently "skin".
"""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps

from .diseases import canonicalize_classifier_label

# Confidence threshold: below it the answer is "Not sure, please see a doctor".
CONFIDENCE_THRESHOLD = float(os.getenv("MODEL_CONFIDENCE_THRESHOLD", os.getenv("VISION_CONFIDENCE_THRESHOLD", "0.80")))

MAX_IMAGE_BYTES = int(os.getenv("MAX_IMAGE_BYTES", str(5 * 1024 * 1024)))
ALLOWED_IMAGE_TYPES = frozenset(os.getenv("ALLOWED_IMAGE_MIME_TYPES", "image/jpeg,image/png").split(","))

# Quality thresholds (mirroring the Derma-Assistant-main image-cleaning checks,
# calibrated for user photos rather than dataset hygiene).
MIN_SIDE = int(os.getenv("IMAGE_MIN_SIDE", "150"))
BLUR_MIN = float(os.getenv("IMAGE_BLUR_MIN", "15.0"))
BRIGHT_RANGE = (float(os.getenv("IMAGE_BRIGHT_MIN", "20")), float(os.getenv("IMAGE_BRIGHT_MAX", "235")))
CONTRAST_MIN = float(os.getenv("IMAGE_CONTRAST_MIN", "10.0"))


@dataclass(slots=True)
class ImageQuality:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    width: int = 0
    height: int = 0
    brightness: float = 0.0
    contrast: float = 0.0
    sharpness: float = 0.0
    retake_requested: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "reasons": list(self.reasons),
            "width": self.width,
            "height": self.height,
            "brightness": round(self.brightness, 2),
            "contrast": round(self.contrast, 2),
            "sharpness": round(self.sharpness, 2),
            "retake_requested": self.retake_requested,
            "summary": "Good" if self.ok else "Retake photo requested",
        }


@dataclass(slots=True)
class CandidateCondition:
    label: str                      # raw label as returned by the classifier
    canonical_disease: str | None   # canonical registry name when mappable
    confidence: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "canonical_disease": self.canonical_disease,
            "name": self.canonical_disease or self.label,
            "confidence": round(self.confidence, 4),
        }


@dataclass(slots=True)
class VisionResult:
    status: str                      # not_available | available | uncertain
    top3: list[CandidateCondition] = field(default_factory=list)
    confidence: float | None = None
    quality: ImageQuality = field(default_factory=lambda: ImageQuality(ok=True))
    message: str = ""
    non_skin_detected: bool | None = None   # None = unknown
    confidence_threshold: float = CONFIDENCE_THRESHOLD
    source: str = "none"             # none | remote_classifier | local_checkpoint
    raw_probabilities: dict[str, float] = field(default_factory=dict)

    @property
    def above_threshold(self) -> bool:
        return bool(self.top3) and (self.confidence or 0.0) >= self.confidence_threshold and self.status == "available"

    @property
    def suspected_disease(self) -> str | None:
        if not self.top3:
            return None
        return self.top3[0].canonical_disease or self.top3[0].label

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "top3": [item.to_dict() for item in self.top3],
            "confidence": self.confidence,
            "quality": self.quality.to_dict(),
            "message": self.message,
            "non_skin_detected": self.non_skin_detected,
            "confidence_threshold": self.confidence_threshold,
            "above_threshold": self.above_threshold,
            "suspected_disease": self.suspected_disease,
            "source": self.source,
            "raw_probabilities": {key: round(value, 4) for key, value in self.raw_probabilities.items()},
            "disclaimer": "AI image output is a research retrieval hint, not a confirmed diagnosis or substitute for a qualified clinician.",
        }


NOT_SURE_MESSAGE = "Not sure; please see a doctor."
RETAKE_MESSAGE = "Image quality is insufficient; please retake the photo in good lighting and focus."
NO_CLASSIFIER_MESSAGE = (
    "No trained skin-image classifier is configured; image analysis is not available. "
    "Not sure; please see a doctor."
)


def check_image_quality(image_bytes: bytes) -> ImageQuality:
    """Lighting / focus / size checks before any analysis (also used standalone)."""
    reasons: list[str] = []
    try:
        with Image.open(io.BytesIO(image_bytes)) as raw:
            raw.verify()
        with Image.open(io.BytesIO(image_bytes)) as raw:
            image = ImageOps.exif_transpose(raw).convert("RGB")
    except Exception:
        return ImageQuality(ok=False, reasons=["corrupted_or_unreadable_image"], retake_requested=True)

    width, height = image.size
    if min(width, height) < MIN_SIDE:
        reasons.append("resolution_too_low")
    if len(image_bytes) == 0:
        reasons.append("empty_image")

    gray_full = np.asarray(image.convert("L").resize((256, 256), Image.BILINEAR), dtype=np.float32)
    brightness = float(gray_full.mean())
    contrast = float(gray_full.std())
    lap = (
        4 * gray_full[1:-1, 1:-1]
        - gray_full[:-2, 1:-1] - gray_full[2:, 1:-1]
        - gray_full[1:-1, :-2] - gray_full[1:-1, 2:]
    )
    sharpness = float(lap.var())

    if sharpness < BLUR_MIN:
        reasons.append("blurry_focus")
    if brightness < BRIGHT_RANGE[0]:
        reasons.append("too_dark")
    elif brightness > BRIGHT_RANGE[1]:
        reasons.append("too_bright")
    if contrast < CONTRAST_MIN:
        reasons.append("low_contrast")

    return ImageQuality(
        ok=not reasons,
        reasons=reasons,
        width=width,
        height=height,
        brightness=brightness,
        contrast=contrast,
        sharpness=sharpness,
        retake_requested=bool(reasons),
    )


def _read_image_bytes(image: bytes | str | Path) -> bytes:
    if isinstance(image, (str, Path)):
        return Path(image).read_bytes()
    return image


def analyze_image(
    image: bytes | str | Path,
    top_n: int = 3,
    classifier_url: str | None = None,
    checkpoint_path: str | None = None,
    timeout_seconds: float = 20.0,
) -> VisionResult:
    """Analyze a skin image.

    Order per plan: check image quality (lighting, focus) before analysis; if
    quality is poor, request a retake. Quality problems never block returning
    quality info; they only mark the photo. Classifier output, when available,
    is top-N probabilities; confidence below the threshold returns
    "Not sure, please see a doctor" and hides treatment downstream.
    """
    image_bytes = _read_image_bytes(image)
    quality = check_image_quality(image_bytes)

    if not quality.ok:
        # Still run classification if a classifier is configured, but flag retake.
        pass

    classifier_url = classifier_url if classifier_url is not None else (
        os.getenv("SKIN_CLASSIFIER_API_URL") or os.getenv("SKIN_MODEL_API_URL") or ""
    )
    checkpoint_path = checkpoint_path or os.getenv("SKIN_MODEL_CHECKPOINT") or ""

    if classifier_url.strip():
        return _analyze_with_remote_classifier(image_bytes, quality, classifier_url.strip(), top_n, timeout_seconds)

    if checkpoint_path.strip() and Path(checkpoint_path).is_file():
        # A local checkpoint inside skin_api is loaded by the separately running
        # service; this agent prefers SKIN_CLASSIFIER_API_URL. Keep an explicit
        # unavailable result rather than pretending.
        return VisionResult(
            status="not_available",
            quality=quality,
            message=(
                "A local checkpoint path was provided but no local inference is wired in this agent; "
                "start skin_api and set SKIN_CLASSIFIER_API_URL. Not sure; please see a doctor."
            ),
            non_skin_detected=None,
            source="none",
        )

    message = NO_CLASSIFIER_MESSAGE
    if not quality.ok:
        message = RETAKE_MESSAGE + " " + message
    return VisionResult(
        status="not_available",
        top3=[],
        confidence=None,
        quality=quality,
        message=message,
        non_skin_detected=None,
        source="none",
    )


def _analyze_with_remote_classifier(
    image_bytes: bytes,
    quality: ImageQuality,
    base_url: str,
    top_n: int,
    timeout_seconds: float,
) -> VisionResult:
    import requests

    filename = "image.jpg"
    mime = "image/jpeg"
    url = base_url.rstrip("/") + "/predict"
    try:
        response = requests.post(
            url,
            files={"file": (filename, image_bytes, mime)},
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        payload = response.json()
    except Exception as exc:
        return VisionResult(
            status="not_available",
            quality=quality,
            message=f"The skin classifier service is unavailable; not sure, please see a doctor. ({type(exc).__name__})",
            non_skin_detected=None,
            source="remote_classifier",
        )

    raw_probabilities = {
        str(label): float(value)
        for label, value in (payload.get("probabilities") or {}).items()
    }
    total = sum(raw_probabilities.values())
    if total > 0 and not 0.98 <= total <= 1.02:
        raw_probabilities = {key: value / total for key, value in raw_probabilities.items()}

    ranked = sorted(raw_probabilities.items(), key=lambda item: item[1], reverse=True)
    top: list[CandidateCondition] = []
    for label, probability in ranked:
        canonical = canonicalize_classifier_label(label)
        top.append(CandidateCondition(label=label, canonical_disease=canonical, confidence=probability))
        if len(top) >= max(1, top_n):
            break

    predicted_class = payload.get("predicted_class")
    service_status = str(payload.get("status", "uncertain"))
    service_confidence = payload.get("confidence")
    confidence = float(service_confidence) if service_confidence is not None else (top[0].confidence if top else None)

    # If the service already applies its threshold it reports predicted_class=None;
    # respect that. Otherwise apply ours.
    service_says_uncertain = service_status != "usable_as_retrieval_hint" and predicted_class is None and bool(raw_probabilities)
    uncertain = (
        not top
        or (confidence or 0.0) < CONFIDENCE_THRESHOLD
        or service_says_uncertain
        or service_status == "uncertain"
    )
    status = "uncertain" if uncertain else "available"

    non_skin_detected: bool | None = None
    for key in ("non_skin_detected", "is_not_skin", "not_skin"):
        if key in payload:
            non_skin_detected = bool(payload[key])
            break
    if payload.get("status") in {"non_skin", "not_skin"}:
        non_skin_detected = True

    message_parts: list[str] = []
    if uncertain:
        message_parts.append(NOT_SURE_MESSAGE)
    else:
        message_parts.append("Top-3 are retrieval hints, not a confirmed diagnosis.")
    if not quality.ok:
        message_parts.append(RETAKE_MESSAGE + (" Quality issues: " + ", ".join(quality.reasons) if quality.reasons else ""))
    if non_skin_detected:
        message_parts.append("The uploaded image does not appear to be a skin photo.")
    message = " ".join(message_parts)

    return VisionResult(
        status=status,
        top3=top,
        confidence=round(confidence, 4) if confidence is not None else None,
        quality=quality,
        message=message,
        non_skin_detected=non_skin_detected,
        source="remote_classifier",
        raw_probabilities=raw_probabilities,
    )


def validate_upload(image_bytes: bytes, mime_type: str | None, max_image_bytes: int | None = None) -> None:
    """Shared image upload validation (size/type); raises ValueError."""
    limit = max_image_bytes or MAX_IMAGE_BYTES
    if mime_type is not None and mime_type not in ALLOWED_IMAGE_TYPES:
        raise ValueError("Unsupported image type. Upload a JPG, JPEG, or PNG image.")
    if len(image_bytes) > limit:
        raise ValueError("Image exceeds the configured maximum size.")
    if not image_bytes:
        raise ValueError("The uploaded image is empty.")
