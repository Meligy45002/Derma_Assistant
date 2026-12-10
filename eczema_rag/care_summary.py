"""Care Summary - printable PDF handed to the patient and (optionally) doctor.

Implements the Derma Assistant plan's Care Summary template. It is *not* a
medical prescription. Sections:

 1. Case information            (case id, date, optional age, city)
 2. Image quality               (Good, or retake photo requested)
 3. Preliminary assessment      (top-3 with confidence; low confidence ->
                                 "Not sure, please see a doctor")
 4. Urgency level               (Routine / Soon / Urgent + reason if a red
                                 flag raised it)
 5. Symptom summary             (duration, itch or pain, spread, changes in
                                 shape or colour, fever, allergies, meds)
 6. Doctor-recommended          ("Dr. X recommends … for cases of …" with
    treatments                    source. No doses unless in the data. Says
                                 when no information exists. Hidden when
                                 confidence is below the threshold; treatment
                                 section then only refers the patient on.)
 7. Educational information     (causes, prevention, general advice; every
                                 statement cited)
 8. Suggested specialist &      (required specialty + nearest doctors: name,
    doctors                        distance, address, phone, map link)
 9. Emergency warning signs     (fixed list per disease + generic red flags)
10. Disclaimer                  (not diagnosis/prescription; needs examination)
11. Doctor review box           (name, signature, date, notes - blank, filled
                                 by hand)

Rules enforced upstream by SafetyReviewer + this renderer:
- No drug name or dose appears unless it comes from the doctors' file or a
  cited document.
- Statements in sections 6 and 7 carry their source.
- If urgency is Urgent, the document opens with a red box:
  "Go to the nearest emergency department now."
- If confidence is below the threshold, treatment is hidden and the summary
  only refers the patient to a doctor.
- Generated in Arabic or English; stored only with explicit user consent
  (handled by the API layer; this renderer writes only to a caller-chosen
  path and invents no content).
"""
from __future__ import annotations

import html
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .diseases import canonical_disease, emergency_warnings_for_disease
from .translation import practical_guidance_for, translate_text

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = PROJECT_ROOT / "outputs" / "reports"

DISCLAIMER = (
    "Automated triage report; not a diagnosis or prescription; does not replace "
    "a doctor's examination. This system never gives a definitive diagnosis and "
    "never invents drug names or doses. Any treatment information comes only "
    "from recorded doctor recommendations or cited medical documents. Confirm "
    "anything consequential with a qualified clinician."
)
DISCLAIMER_AR = (
    "تقرير فرز آلي؛ ليس تشخيصاً أو وصفة طبية؛ ولا يغني عن فحص الطبيب. "
    "النظام لا يعطي تشخيصاً قاطعاً ولا يخترع أسماء أدوية أو جرعات. "
    "أي معلومة علاجية مصدرها توصيات أطباء مسجّلة أو وثائق طبية موثّقة. "
    "راجع طبيباً مختصاً قبل أي إجراء مهم."
)

EMERGENCY_BANNER_TEXT = "Go to the nearest emergency department now."
EMERGENCY_BANNER_TEXT_AR = "اذهب إلى أقرب قسم طوارئ الآن."

GENERAL_EMERGENCY_WARNINGS = [
    "Rapid change in a skin lesion",
    "Bleeding lesion",
    "Fever",
    "Fast spread",
    "Pus or spreading redness (possible infection)",
    "Pain",
    "Ulceration or a sore that does not heal",
    "Swelling",
    "Breathing difficulty or throat swelling",
    "New or changing pigmented lesion",
]

LABELS_EN = {
    "title": "Derma Assistant - Care Summary",
    "subtitle": "Printable preliminary triage summary; not a diagnosis or prescription.",
    "1": "Case information",
    "2": "Image quality",
    "3": "Preliminary assessment",
    "4": "Urgency level",
    "5": "Symptom summary",
    "6": "Doctor-recommended treatments",
    "7": "Educational information",
    "8": "Suggested specialist & doctors",
    "9": "Emergency warning signs",
    "10": "Disclaimer",
    "11": "Doctor review box",
    "12": "Practical advice, solutions & referral",
    "case_id": "Case ID", "date": "Date", "age": "Age (optional)", "city": "City",
    "quality": "Quality", "reasons": "Reasons",
    "conditions": "Top-3 possibilities with confidence",
    "not_sure": "Not sure, please see a doctor",
    "urgency": "Urgency", "why": "Reason",
    "specialty": "Required specialty",
    "no_treatment": "Treatment section hidden because confidence is below the threshold; please see a doctor.",
    "no_info": "No doctor-recommended treatment information exists in the data. Please consult a dermatologist.",
    "no_evidence": "No source found in the indexed guidelines; please consult a qualified clinician.",
    "practical_advice": "Practical advice",
    "solutions": "Solutions",
    "what_to_avoid": "What to avoid",
    "when_to_contact_doctor": "When to contact a doctor",
    "cannot_self_manage": "What cannot safely be handled at home - forwarded to a doctor",
    "questions_for_doctor": "Questions for your doctor",
    "forwarded_to_doctor": "If something cannot be safely solved at home, or you are unsure, it is forwarded to a qualified doctor / dermatologist; urgent or emergency items need prompt / emergency care.",
    "condition_specific": "Condition-specific guidance",
    "review_status": "Draft pending clinician review; not a prescription; no invented drugs or doses.",
    "source": "Source",
    "doctor_name": "Doctor name", "signature": "Signature", "notes": "Notes",
    "reviewed": "Reviewed by doctor",
    "routine": "Routine", "soon": "Soon", "urgent": "Urgent",
    "nearest": "Nearest matching doctors",
    "name": "Name", "distance": "Distance", "address": "Address", "phone": "Phone", "map": "Map",
    "none": "Not specified",
}

LABELS_AR = {
    "title": "مساعد الجلدية - ملخص الرعاية",
    "subtitle": "تقرير فرز أولي قابل للطباعة؛ ليس تشخيصاً أو وصفة طبية.",
    "1": "معلومات الحالة",
    "2": "جودة الصورة",
    "3": "التقييم المبدئي",
    "4": "مستوى الاستعجال",
    "5": "ملخص الأعراض",
    "6": "العلاجات التي أوصى بها الأطباء",
    "7": "معلومات تثقيفية",
    "8": "الأخصائي المقترح والأطباء",
    "9": "علامات الطوارئ",
    "10": "إخلاء المسؤولية",
    "11": "مربع مراجعة الطبيب",
    "12": "نصائح عملية وحلول وإحالة للطبيب",
    "case_id": "رقم الحالة", "date": "التاريخ", "age": "العمر (اختياري)", "city": "المدينة",
    "quality": "الجودة", "reasons": "الأسباب",
    "conditions": "أعلى 3 احتمالات مع درجة الثقة",
    "not_sure": "غير متأكد؛ يُفضَّل مراجعة دكتور.",
    "urgency": "الاستعجال", "why": "السبب",
    "specialty": "التخصص المطلوب",
    "no_treatment": "قسم العلاج مخفي لأن الثقة أقل من الحد المطلوب؛ يُفضَّل مراجعة دكتور.",
    "no_info": "لا توجد معلومات علاجية مسجّلة لهذه الحالة. يُرجى استشارة طبيب جلدية.",
    "no_evidence": "لم يتم العثور على مصدر في الأدلة المفهرسة؛ يُرجى استشارة طبيب مختص.",
    "practical_advice": "نصائح عملية",
    "solutions": "حلول",
    "what_to_avoid": "ما يجب تجنّبه",
    "when_to_contact_doctor": "متى تراجع الطبيب",
    "cannot_self_manage": "ما لا يمكن التعامل معه بأمان في المنزل - إحالة للطبيب",
    "questions_for_doctor": "أسئلة لطبيبك",
    "forwarded_to_doctor": "إذا لم يمكن حل شيء بأمان في المنزل أو كنت غير متأكد، تتم إحالته لطبيب مختص؛ الحالات العاجلة أو الطوارئ تحتاج رعاية فورية / طوارئ.",
    "condition_specific": "إرشادات خاصة بالحالة",
    "review_status": "مسودة بانتظار مراجعة طبيب؛ ليست وصفة؛ لا أدوية أو جرعات مخترعة.",
    "source": "المصدر",
    "doctor_name": "اسم الطبيب", "signature": "التوقيع", "notes": "ملاحظات",
    "reviewed": "تمت المراجعة بواسطة طبيب",
    "routine": "عادي", "soon": "قريب", "urgent": "عاجل",
    "nearest": "أقرب الأطباء المطابقين",
    "name": "الاسم", "distance": "المسافة", "address": "العنوان", "phone": "الهاتف", "map": "الخريطة",
    "none": "غير محدد",
}


def _escape(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _shape_arabic(text: str) -> str:
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display

        return get_display(arabic_reshaper.reshape(text))
    except Exception:
        return text


def _register_fonts(language: str) -> str:
    """Return a registered font name; Arabic prefers an Arabic-capable TTF."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    if language != "ar":
        return "Helvetica"
    if "DermaArabic" in pdfmetrics.getRegisteredFontNames():
        return "DermaArabic"
    candidates = [
        os.getenv("DERMA_ARABIC_FONT", ""),
        r"C:\Windows\Fonts\tahoma.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\ARIALN.TTF",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/amiri/Amiri-Regular.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            try:
                pdfmetrics.registerFont(TTFont("DermaArabic", candidate))
                return "DermaArabic"
            except Exception:
                continue
    return "Helvetica"


def build_care_summary(
    *,
    case_id: str,
    symptom_summary: dict[str, Any] | None = None,
    image_quality: dict[str, Any] | str | None = None,
    preliminary_assessment: list[dict[str, Any]] | None = None,
    confidence: float | None = None,
    confidence_threshold: float = 0.80,
    urgency: str = "Routine",
    urgency_reasons: list[str] | None = None,
    red_flags: list[str] | None = None,
    suspected_disease: str | None = None,
    treatments: list[dict[str, Any]] | None = None,
    treatments_no_information: bool = False,
    educational_information: list[dict[str, Any]] | None = None,
    suggested_specialist: str = "Dermatology",
    doctors: list[dict[str, Any]] | None = None,
    emergency_warnings: list[str] | None = None,
    case_information: dict[str, Any] | None = None,
    language: str = "en",
    date: str | None = None,
    disclaimer: str | None = None,
) -> dict[str, Any]:
    """Assemble a Care Summary dict (validated by SafetyReviewer upstream)."""
    low_confidence = confidence is None or confidence < confidence_threshold
    case_info = {
        "case_id": case_id,
        "date": date or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "age": (case_information or {}).get("age", ""),
        "city": (case_information or {}).get("city", ""),
    }
    quality = image_quality or {"summary": "Not available"}
    if isinstance(quality, str):
        quality = {"summary": quality}
    conditions = preliminary_assessment or []
    warnings = list(emergency_warnings or [])
    for extra in emergency_warnings_for_disease(suspected_disease):
        if extra not in warnings:
            warnings.append(extra)
    for generic in GENERAL_EMERGENCY_WARNINGS:
        if generic not in warnings:
            warnings.append(generic)
    # Fixed list per disease + generic red flags.

    return {
        "case_information": case_info,
        "image_quality": quality,
        "preliminary_assessment": conditions,
        "confidence": confidence,
        "confidence_threshold": confidence_threshold,
        "low_confidence": low_confidence,
        "not_sure": low_confidence,
        "urgency": urgency,
        "urgency_reasons": list(urgency_reasons or []),
        "red_flags": list(red_flags or []),
        "symptom_summary": symptom_summary or {},
        "doctor_recommended_treatments": list(treatments or []),
        "treatment_hidden": low_confidence,
        "treatments_no_information": treatments_no_information,
        "educational_information": list(educational_information or []),
        "suggested_specialist": suggested_specialist,
        "doctors": list(doctors or []),
        "emergency_warning_signs": warnings,
        "disclaimer": disclaimer or (DISCLAIMER_AR if language == "ar" else DISCLAIMER),
        "doctor_review_box": {"doctor_name": "", "signature": "", "date": "", "notes": ""},
        "practical_guidance": practical_guidance_for(suspected_disease or "unspecified condition", language if language == "ar" else "en"),
        "language": language,
    }


def render_care_summary_pdf(summary: dict[str, Any], output_path: Path | str) -> Path:
    """Render *summary* to PDF at *output_path*. Returns the path written."""
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    language = summary.get("language", "en")
    labels = LABELS_AR if language == "ar" else LABELS_EN
    font_name = _register_fonts(language)
    rtl = language == "ar"

    styles = getSampleStyleSheet()
    base_body = styles["BodyText"]
    styles.add(ParagraphStyle(name="DermaTitle", parent=styles["Title"], fontName=font_name, fontSize=18, spaceAfter=8, alignment=TA_RIGHT if rtl else 0))
    styles.add(ParagraphStyle(name="DermaSubtitle", parent=base_body, fontName=font_name, fontSize=9, textColor=colors.grey, spaceAfter=10, alignment=TA_RIGHT if rtl else 0))
    styles.add(ParagraphStyle(name="DermaH1", parent=styles["Heading2"], fontName=font_name, fontSize=12, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1f3a5f"), alignment=TA_RIGHT if rtl else 0))
    styles.add(ParagraphStyle(name="DermaBody", parent=base_body, fontName=font_name, fontSize=9.5, leading=13, spaceAfter=4, alignment=TA_RIGHT if rtl else 0))
    styles.add(ParagraphStyle(name="DermaSmall", parent=base_body, fontName=font_name, fontSize=8, leading=11, textColor=colors.grey, alignment=TA_RIGHT if rtl else 0))
    styles.add(ParagraphStyle(name="DermaEmergency", parent=base_body, fontName=font_name, fontSize=12, leading=16, textColor=colors.white, alignment=1, spaceAfter=8))
    styles["BodyText"].fontName = font_name

    # Redefine para now styles exist.
    def P(text: Any, style: str = "DermaBody") -> Paragraph:
        raw = str(text if text is not None else "")
        if rtl:
            raw = translate_text(raw, "ar")
            raw = _shape_arabic(raw)
        return Paragraph(_escape(raw), styles[style])

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    story: list[Any] = []
    story.append(P(labels["title"], "DermaTitle"))
    story.append(P(labels["subtitle"], "DermaSubtitle"))

    urgency = summary.get("urgency", "Routine")
    if urgency == "Urgent":
        banner_text = EMERGENCY_BANNER_TEXT_AR if rtl else EMERGENCY_BANNER_TEXT
        if rtl:
            banner_text = _shape_arabic(banner_text)
        banner = Table([[Paragraph(_escape(banner_text), styles["DermaEmergency"])]], colWidths=[170 * mm])
        banner.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#b00020")),
            ("BOX", (0, 0), (-1, -1), 1.5, colors.HexColor("#7f0000")),
            ("TOPPADDING", (0, 0), (-1, -1), 8),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ]))
        story.append(banner)
        story.append(Spacer(1, 6))

    # 1. Case information
    story.append(P(labels["1"], "DermaH1"))
    case_info = summary.get("case_information", {})
    kv = [
        [P(labels["case_id"]), P(case_info.get("case_id", ""))],
        [P(labels["date"]), P(case_info.get("date", ""))],
        [P(labels["age"]), P(case_info.get("age", "") or labels["none"])],
        [P(labels["city"]), P(case_info.get("city", "") or labels["none"])],
    ]
    kv_table = Table(kv, colWidths=[45 * mm, 125 * mm])
    kv_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.HexColor("#cccccc")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(kv_table)

    # 2. Image quality
    story.append(P(labels["2"], "DermaH1"))
    quality = summary.get("image_quality", {})
    if isinstance(quality, str):
        quality = {"summary": quality}
    quality_summary = quality.get("summary") or quality.get("status") or ("Good" if quality.get("ok") else "Retake photo requested")
    story.append(P(f"{labels['quality']}: {quality_summary}"))
    quality_reasons = quality.get("reasons") or quality.get("quality_issues") or []
    if quality_reasons:
        story.append(P(f"{labels['reasons']}: " + ", ".join(str(reason) for reason in quality_reasons)))

    # 3. Preliminary assessment
    story.append(P(labels["3"], "DermaH1"))
    conditions = summary.get("preliminary_assessment") or []
    if summary.get("low_confidence") or not conditions:
        story.append(P(labels["not_sure"]))
    if conditions:
        story.append(P(labels["conditions"], "DermaSmall"))
        for index, item in enumerate(conditions[:3], start=1):
            name = item.get("name") or item.get("label") or item.get("canonical_disease") or labels["none"]
            confidence_value = item.get("confidence")
            confidence_text = f"{float(confidence_value):.0%}" if isinstance(confidence_value, (int, float)) else str(confidence_value or labels["none"])
            story.append(P(f"{index}. {name} — {confidence_text}"))
    if summary.get("low_confidence"):
        story.append(P(labels["not_sure"], "DermaSmall"))

    # 4. Urgency
    story.append(P(labels["4"], "DermaH1"))
    urgency_label = labels.get(urgency.casefold(), urgency) if isinstance(urgency, str) else urgency
    story.append(P(f"{labels['urgency']}: {urgency_label}"))
    reasons = summary.get("urgency_reasons") or []
    if reasons:
        story.append(P(f"{labels['why']}:"))
        for reason in reasons:
            story.append(P(f"• {reason}"))
    elif urgency == "Urgent":
        story.append(P(f"{labels['why']}: red flag rule raised urgency."))

    # 5. Symptom summary
    story.append(P(labels["5"], "DermaH1"))
    symptoms = summary.get("symptom_summary") or {}
    if not symptoms:
        story.append(P(labels["none"]))
    for key, value in symptoms.items():
        pretty_key = key.replace("_", " ").capitalize()
        story.append(P(f"• {pretty_key}: {value or labels['none']}"))

    # 6. Doctor-recommended treatments
    story.append(P(labels["6"], "DermaH1"))
    treatments = summary.get("doctor_recommended_treatments") or []
    if summary.get("treatment_hidden"):
        story.append(P(labels["no_treatment"]))
        story.append(P(labels["not_sure"], "DermaSmall"))
    elif not treatments:
        story.append(P(labels["no_info"] if summary.get("treatments_no_information", True) else labels["no_info"]))
    else:
        for item in treatments:
            statement = item.get("statement") or item.get("recommendation") or ""
            source = item.get("source", "")
            story.append(P(f"• {statement}"))
            if source:
                story.append(P(f"  {labels['source']}: {source}", "DermaSmall"))
        story.append(P(
            "Listed treatments are not a prescription; no drug name or dose appears unless it comes from "
            "the doctors' file or a cited document; nothing here replaces a doctor's examination.",
            "DermaSmall",
        ))
    # Standing disclaimer for section 6 regardless of content.
    story.append(P("The treatment listed does not replace a doctor's examination." if not rtl else "العلاج المذكور لا يغني عن فحص الطبيب.", "DermaSmall"))

    # 7. Educational information
    story.append(P(labels["7"], "DermaH1"))
    educational = summary.get("educational_information") or []
    if not educational:
        story.append(P(labels["no_evidence"]))
    for item in educational:
        statement = item.get("statement") or item.get("text") or ""
        source = item.get("source") or item.get("citation") or ""
        story.append(P(f"• {statement}"))
        if source:
            story.append(P(f"  {labels['source']}: {source}", "DermaSmall"))

    # 8. Suggested specialist & doctors
    story.append(P(labels["8"], "DermaH1"))
    story.append(P(f"{labels['specialty']}: {summary.get('suggested_specialist') or 'Dermatology'}"))
    doctors = summary.get("doctors") or []
    if not doctors:
        story.append(P(labels["none"] + " - " + ("add verified doctor records" if not rtl else "أضف سجلات أطباء موثّقة")))
    else:
        story.append(P(labels["nearest"], "DermaSmall"))
        header = [P(labels["name"], "DermaSmall"), P(labels["distance"], "DermaSmall"), P(labels["address"], "DermaSmall"), P(labels["phone"], "DermaSmall"), P(labels["map"], "DermaSmall")]
        rows = [header]
        for doctor in doctors[:3]:
            distance = doctor.get("distance_km")
            distance_text = f"{float(distance):.1f} km" if isinstance(distance, (int, float)) else labels["none"]
            full_address = " ".join(part for part in (doctor.get("address", ""), doctor.get("city", "")) if part)
            map_link = doctor.get("map_link") or ""
            map_cell = Paragraph(f'<a href="{_escape(map_link)}">{_escape(labels["map"])}</a>' if map_link else _escape(labels["none"]), styles["DermaSmall"])
            rows.append([
                P(doctor.get("name", labels["none"]), "DermaSmall"),
                P(distance_text, "DermaSmall"),
                P(full_address or doctor.get("address", "") or labels["none"], "DermaSmall"),
                P(doctor.get("phone", labels["none"]), "DermaSmall"),
                map_cell,
            ])
        doc_table = Table(rows, colWidths=[38 * mm, 22 * mm, 55 * mm, 30 * mm, 25 * mm])
        doc_table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), font_name),
            ("FONTSIZE", (0, 0), (-1, -1), 8),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef5")),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#bbbbbb")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story.append(doc_table)
    for location_note in summary.get("location_notes") or []:
        story.append(P(location_note, "DermaSmall"))

    # 9. Emergency warning signs
    story.append(P(labels["9"], "DermaH1"))
    for warning in summary.get("emergency_warning_signs") or GENERAL_EMERGENCY_WARNINGS:
        story.append(P(f"• {warning}"))
    if urgency == "Urgent":
        story.append(P(EMERGENCY_BANNER_TEXT_AR if rtl else EMERGENCY_BANNER_TEXT))

    # 10. Disclaimer
    story.append(P(labels["10"], "DermaH1"))
    story.append(P(summary.get("disclaimer") or (DISCLAIMER_AR if rtl else DISCLAIMER)))
    story.append(P(
        "This document is not a medical prescription. The system does not prescribe drugs or doses.",
        "DermaSmall",
    ))

    # 11. Doctor review box
    story.append(P(labels["11"], "DermaH1"))
    story.append(Spacer(1, 4))
    review_rows = [
        [P(labels["reviewed"], "DermaSmall"), P("")],
        [P(labels["doctor_name"], "DermaSmall"), P("")],
        [P(labels["signature"], "DermaSmall"), P("")],
        [P(labels["date"].replace(" (optional)", "").replace("(اختياري)", "").strip(), "DermaSmall"), P("")],
        [P(labels["notes"], "DermaSmall"), P("")],
    ]
    review_box = Table(review_rows, colWidths=[45 * mm, 125 * mm], rowHeights=[14 * mm, 14 * mm, 18 * mm, 14 * mm, 22 * mm])
    review_box.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#888888")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
    ]))
    story.append(review_box)

    # 12. Practical advice, solutions & referral (condition-specific when known;
    # safe process-level guidance otherwise; no invented drugs/doses; clinician review).
    suspected = summary.get("suspected_disease") or (
        summary.get("preliminary_assessment", [{}])[0].get("name")
        if summary.get("preliminary_assessment") else None
    )
    guidance = practical_guidance_for(suspected, "ar" if rtl else "en")
    condition_display = guidance.get("condition_ar") if rtl else guidance.get("condition")
    story.append(P(labels["12"], "DermaH1"))
    story.append(P(f"{labels['condition_specific']}: {condition_display or suspected or labels['none']}"))
    story.append(P(labels["forwarded_to_doctor"], "DermaSmall"))

    guidance_sections = [
        ("practical_advice", labels["practical_advice"]),
        ("solutions", labels["solutions"]),
        ("what_to_avoid", labels["what_to_avoid"]),
        ("when_to_contact_doctor", labels["when_to_contact_doctor"]),
        ("cannot_self_manage", labels["cannot_self_manage"]),
        ("questions_for_doctor", labels["questions_for_doctor"]),
    ]
    for key, heading in guidance_sections:
        items = [item for item in (guidance.get(key) or []) if str(item).strip()]
        if not items:
            continue
        story.append(P(heading, "DermaH1" if key in {"cannot_self_manage"} else "DermaBody"))
        # Use bold-less bullets; reportlab escaping happens in P().
        for item in items:
            story.append(P(f"• {item}", "DermaSmall" if key == "questions_for_doctor" else "DermaBody"))

    story.append(P(
        "These are general practical suggestions + what to ask, not verified prescription; "
        "condition-specific items require confirmation by a qualified clinician; no drug "
        "name or dose appears unless it comes from verified in-data or cited document.",
        "DermaSmall",
    ))

    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=16 * mm, rightMargin=16 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
        title=labels["title"], author="Derma Assistant",
    )
    document.build(story)
    return output_path


def render_care_summary_to_bytes(summary: dict[str, Any], output_path: Path | str | None = None) -> bytes:
    """Render to a temporary/explicit path and return PDF bytes."""
    target = Path(output_path) if output_path else REPORTS_DIR / f"care_summary_{summary.get('case_information', {}).get('case_id', 'case')}.pdf"
    render_care_summary_pdf(summary, target)
    data = target.read_bytes()
    return data
