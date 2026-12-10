"""Bilingual rendering helpers (English + Arabic), medical-term safe.

Translation order:
1. Exact medical / app term overrides (accuracy for dermatology terms).
2. Local offline translation when ``argostranslate`` + en->ar model are
   installed (no patient data sent anywhere; nothing is logged).
3. Strict known-string map (app-generated content that ships translated).
4. Original text - honesty over pretending a translation exists.

Remote LLM translation is *not* used by default; enabling it requires an
explicit ``TRANSLATION_PROVIDER=groq`` + ``TRANSLATION_ALLOW_REMOTE=true`` +
``GROQ_API_KEY``. Patient symptoms are not sent anywhere unless remote
translation is explicitly enabled; local offline translation is preferred.

No translation adds, removes, or invents medical facts; drug names, doses,
citations, URLs, chunk IDs are preserved. Disclaimers are translated, not
weakened. Install local model: ``python scripts/install_arabic_translation.py``.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Any

from .diseases import DISEASES, canonical_disease

# ---------------- Medical term + app phrase overrides ----------------

TERM_OVERRIDES_EN_AR: dict[str, str] = {
    # diseases (canonical names; per-disease name_ar takes precedence when registered)
    "Contact Dermatitis": "التهاب الجلد التماسي",
    "Atopic Dermatitis": "التهاب الجلد التأتبي",
    "Atopic Eczema": "إكزيما تأتبية",
    "Eczema": "إكزيما",
    "Dermatitis": "التهاب الجلد",
    "Melanoma": "الورم الأسود الخبيث (ميلانوما)",
    "Basal Cell Carcinoma": "سرطان الخلايا القاعدية",
    "Squamous Cell Carcinoma": "سرطان الخلايا الحرشفية",
    "Actinic Keratosis": "تقرن سطحي (تقرن ضوئي)",
    "Actinic Keratoses and Intraepithelial Carcinoma": "تقرن سطحي وسرطان خلايا سطحية داخل البشرة",
    "Seborrheic Keratosis": "تقرن دهني",
    "Benign Keratosis-like Lesion": "آفة مشابهة للتقرن الحميد",
    "Melanocytic Nevus": "شامة صبغية",
    "Dermatofibroma": "ورم ليفي جلدي",
    "Vascular Lesion": "آفة وعائية",
    "Scabies": "جرب",
    "Tinea Corporis": "سعفة جسم",
    "Seborrheic Dermatitis": "التهاب جلد دهني",
    # urgency + triage
    "Routine": "عادي",
    "Soon": "قريب",
    "Urgent": "عاجل",
    "Not sure, please see a doctor.": "غير متأكد؛ يُفضَّل مراجعة دكتور.",
    "Not sure, please see a doctor": "غير متأكد؛ يُفضَّل مراجعة دكتور",
    "Not sure": "غير متأكد",
    "Please see a doctor.": "يُرجى مراجعة طبيب.",
    "Consult a dermatologist.": "يُرجى استشارة طبيب جلدية.",
    "Consult a qualified dermatologist.": "يُرجى استشارة طبيب جلدية مختص.",
    "Consult a qualified clinician.": "يُرجى استشارة طبيب مختص.",
    "Consult a qualified clinician": "يُرجى استشارة طبيب مختص",
    "Duration": "المدة",
    "Itch or pain": "حكة أو ألم",
    "Itch or pain level": "شدة الحكة أو الألم",
    "Spread": "انتشار",
    "Spreading?": "هل ينتشر؟",
    "Spreading": "منتشر",
    "Spreading mentioned": "تم ذكر انتشار",
    "Changes in shape or color": "تغيّر الشكل أو اللون",
    "Changes in shape or colour": "تغيّر الشكل أو اللون",
    "Shape / colour change": "تغيّر الشكل / اللون",
    "Shape or colour change": "تغيّر الشكل أو اللون",
    "Change mentioned": "تم ذكر تغيّر",
    "Fever": "حمى",
    "Fever?": "هل توجد حمى؟",
    "Fever or chills": "حمى أو قشعريرة",
    "Fever mentioned": "تم ذكر حمى",
    "Chills": "قشعريرة",
    "Current medications": "الأدوية الحالية",
    "Current medications / treatments": "الأدوية / العلاجات الحالية",
    "Allergies": "الحساسية",
    "Bleeding": "نزيف",
    "Bleeding?": "هل يوجد نزيف؟",
    "Bleeding mentioned": "تم ذكر نزيف",
    "Infection signs": "علامات عدوى",
    "Pus, oozing, or spreading redness": "قيح أو إفراز أو احمرار متزايد",
    "Swelling": "تورم",
    "Pain": "ألم",
    "Mentioned in symptoms": "ذُكر في الأعراض",
    "Not specified": "غير محدد",
    "Not specified.": "غير محدد.",
    "Not available": "غير متاح",
    "Good": "جيد",
    "Retake photo requested": "يُطلب إعادة التصوير",
    "Image quality is insufficient; please retake the photo in good lighting and focus.": "جودة الصورة غير كافية؛ يُرجى إعادة التصوير في إضاءة جيدة ووضوح.",
    # safety + output
    "Go to the nearest emergency department now.": "اذهب إلى أقرب قسم طوارئ الآن.",
    "Automated triage report; not a diagnosis or prescription; does not replace a doctor's examination.": "تقرير فرز آلي؛ ليس تشخيصاً أو وصفة طبية؛ ولا يغني عن فحص الطبيب.",
    "This document is not a medical prescription. The system does not prescribe drugs or doses.": "هذا المستند ليس وصفة طبية. النظام لا يصف أدوية أو جرعات.",
    "No drug name or dose appears unless it comes from verified recorded data or a cited document.": "لا يظهر اسم دواء أو جرعة إلا إذا صدر عن بيانات مسجّلة موثّقة أو وثيقة موثّقة.",
    "No drug name or dose appears unless it comes from the doctors' file or a cited document.": "لا يظهر اسم دواء أو جرعة إلا إذا صدر عن ملف الطبيب أو وثيقة موثّقة.",
    "No drug name or dose appears unless it comes from the doctors' file or a cited document": "لا يظهر اسم دواء أو جرعة إلا إذا صدر عن ملف الطبيب أو وثيقة موثّقة",
    "Listed treatments are not a prescription; no drug name or dose appears unless it comes from the doctors' file or a cited document. Nothing here replaces a doctor's examination.": "العلاجات المذكورة ليست وصفة؛ لا يظهر اسم دواء أو جرعة إلا من ملف الطبيب أو وثيقة موثّقة. لا شيء هنا يغني عن فحص الطبيب.",
    "The treatment listed does not replace a doctor's examination.": "العلاج المذكور لا يغني عن فحص الطبيب.",
    "The treatment listed does not replace a doctor's examination": "العلاج المذكور لا يغني عن فحص الطبيب",
    "No doctor-recommended treatment information exists in the data. Please consult a dermatologist.": "لا توجد معلومات علاجية مسجّلة لهذه الحالة. يُرجى استشارة طبيب جلدية.",
    "No source found in the indexed guidelines; please consult a qualified clinician.": "لم يُعثر على مصدر في الأدلة المفهرسة؛ يُرجى استشارة طبيب مختص.",
    "Doctor name": "اسم الطبيب", "Signature": "التوقيع", "Date": "التاريخ", "Notes": "ملاحظات",
    "Reviewed by doctor": "تمت المراجعة بواسطة طبيب",
    "Source": "المصدر", "Sources": "المصادر", "Citation": "الاقتباس", "Citations": "الاقتباسات",
    "Suggested specialist & doctors": "الأخصائي المقترح والأطباء", "Required specialty": "التخصص المطلوب",
    "Dermatology": "الجلدية",
    "Practical advice": "نصائح عملية", "Solutions": "حلول", "What to avoid": "ما يجب تجنّبه",
    "When to contact a doctor": "متى تراجع الطبيب", "What cannot safely be handled at home": "ما لا يمكن التعامل معه بأمان في المنزل",
    "Questions for your doctor": "أسئلة لطبيبك", "Referral": "إحالة", "Doctor referral": "إحالة للطبيب",
}

# Register canonical disease names from config (name_ar takes precedence in localize_disease).
for _spec in DISEASES:
    TERM_OVERRIDES_EN_AR.setdefault(_spec.name, _spec.name_ar or _spec.name)

TERM_OVERRIDES_EN_AR_LOWER = {key.casefold(): value for key, value in TERM_OVERRIDES_EN_AR.items()}

# Common safe, non-prescriptive phrases shipped in both languages.
KNOWN_STRINGS_EN_AR = {
    **TERM_OVERRIDES_EN_AR,
    "Care Summary": "ملخص الرعاية",
    "Preliminary assessment": "التقييم المبدئي",
    "Case information": "معلومات الحالة",
    "Image quality": "جودة الصورة",
    "Urgency level": "مستوى الاستعجال",
    "Symptom summary": "ملخص الأعراض",
    "Doctor-recommended treatments": "العلاجات التي أوصى بها الأطباء",
    "Educational information": "معلومات تثقيفية",
    "Emergency warning signs": "علامات الطوارئ",
    "Disclaimer": "إخلاء المسؤولية",
    "Doctor review box": "مربع مراجعة الطبيب",
    "Age": "العمر", "Age (optional)": "العمر (اختياري)", "City": "المدينة",
    "Case ID": "رقم الحالة", "Case id": "رقم الحالة",
    "Symptoms & what happened": "الأعراض وما حدث",
    "Symptoms": "الأعراض", "Location": "الموقع",
    "Consent": "الموافقة",
    "Analyze": "تحليل", "Clear": "مسح", "Print": "طباعة",
    "Download printable Care Summary": "تنزيل ملخص الرعاية القابل للطباعة",
    "Ask a skin-disease question": "اطرح سؤالاً عن مرض جلدي",
}

# ---------------- Practical, condition-specific guidance (safe scaffolding) ----------------

COMMON_DOCTOR_ESCALATION_EN = [
    "Anything you are unsure about, or anything not improving as expected, needs checking by a qualified clinician.",
    "Any emergency warning sign needs emergency care; Urgent triage means go to the nearest emergency department now.",
]
COMMON_DOCTOR_ESCALATION_AR = [
    "أي شيء لست متأكداً منه أو لا يتحسن كما هو متوقع يحتاج فحص طبيب مختص.",
    "أي علامة طوارئ تحتاج رعاية طوارئ؛ الاستعجال العاجل يعني الذهاب إلى أقرب قسم طوارئ الآن.",
]

COMMON_QUESTIONS_EN = [
    "What is the most likely condition, and what else should be ruled out?",
    "What treatment plan is recommended for my case, and what are the alternatives?",
    "Which warning signs mean I should come back sooner or go to emergency?",
    "What can I safely do at home, and what should I avoid until I am seen?",
    "What follow-up or re-check is recommended, and when?",
]
COMMON_QUESTIONS_AR = [
    "ما الحالة الأرجح، وما الأشياء الأخرى التي يجب استبعادها؟",
    "ما خطة العلاج الموصى بها لحالتي، وما البدائل؟",
    "ما علامات التحذير التي تعني أن آعود أبكر أو أذهب للطوارئ؟",
    "ما الذي يمكنني فعله بأمان في المنزل، وما الذي يجب تجنّبه حتى الفحص؟",
    "ما المتابعة أو إعادة الفحص الموصى بها، ومتى؟",
]

# Condition-specific, non-prescriptive practical guidance. NOT medication advice;
# NOT a verified clinical protocol; rendered as "confirm with your clinician".
PRACTICAL_GUIDANCE_EN: dict[str, dict[str, list[str]]] = {}
PRACTICAL_GUIDANCE_AR: dict[str, dict[str, list[str]]] = {}


def _reg(condition: str, advice_en, solutions_en, avoid_en, doctor_en, advice_ar, solutions_ar, avoid_ar, doctor_ar, cannot_en=None, cannot_ar=None, questions_en=None, questions_ar=None):
    PRACTICAL_GUIDANCE_EN[condition] = {
        "practical_advice": list(advice_en),
        "solutions": list(solutions_en),
        "what_to_avoid": list(avoid_en),
        "when_to_contact_doctor": list(doctor_en) + COMMON_DOCTOR_ESCALATION_EN,
        "cannot_self_manage": list(cannot_en or []),
        "questions_for_doctor": list(questions_en or []) + COMMON_QUESTIONS_EN,
    }
    PRACTICAL_GUIDANCE_AR[condition] = {
        "practical_advice": list(advice_ar),
        "solutions": list(solutions_ar),
        "what_to_avoid": list(avoid_ar),
        "when_to_contact_doctor": list(doctor_ar) + COMMON_DOCTOR_ESCALATION_AR,
        "cannot_self_manage": list(cannot_ar or []),
        "questions_for_doctor": list(questions_ar or []) + COMMON_QUESTIONS_AR,
    }


INFLAMMATORY_TAIL_EN = ["Do not apply random creams, oils, or home remedies without checking; anything consequential needs a clinician."]
INFLAMMATORY_TAIL_AR = ["لا تستخدم كريمات أو زيوتاً أو علاجات منزلية عشوائية؛ أي إجراء مهم يحتاج طبيباً."]

_reg(
    "Contact Dermatitis",
    ["Keep a short diary of symptoms, timing, products, plants, metals, detergents, cosmetics, and work exposures.",
     "If you can safely identify and stop a trigger, remove it while seeking confirmation; wash gently and rinse if appropriate.",
     "Keep the area clean and dry where comfortable; avoid scratching, which can break skin and worsen infection risk.",
     "Ask a clinician whether patch testing is appropriate to identify an allergen.",
     "Use protective clothing/gloves or barrier measures only if suitable for the suspected trigger; confirm with a clinician."],
    ["Identify and avoid confirmed or suspected irritants/allergens once checked.",
     "Switch to simpler fragrance-free products *after* checking they are safe for your skin; confirm with your clinician.",
     "Follow any clinician-prescribed creams, shampoos, tablets, or procedures exactly; no drug or dose is invented here."],
    ["Known or suspected irritants/allergens; harsh soaps, fragrances, rubbing; picking or scratching."],
    ["Face/eyelids/genitals involved; swelling; blistering; infection; spreading; fever; worsening; not improving; work-related exposure; uncertain trigger.",
     "Breathing difficulty or throat swelling, or any emergency warning sign."],
    ["احتفظ بسجل قصير للأعراض والتوقيت والمنتجات والنباتات والمعادن والمنظفات ومستحضرات التجميل والتعرضات المهنية.",
     "إذا استطعت تحديد محفز وإيقافه بأمان، أزله وراجع طبيباً؛ اغسل برفق واشطف إن كان ذلك مناسباً.",
     "أبقِ المنطقة نظيفة وجافة إن كانت مريحة؛ تجنّب الخدش.",
     "اسأل طبيباً إن كان اختبار الحساسية (patch testing) مناسباً.",
     "استخدم ملابس أو قفازات واقية أو حواجز إن ناسبت المحفز المشتبه به؛ أكّد مع الطبيب."],
    ["تحديد وتجنّب المهيجات/المسببات بعد التأكد.",
     "التحول لمنتجات أبسط بلا عطر بعد التأكد من سلامتها.",
     "اتباع كريمات أو شامبو أو أقراص أو إجراءات صرفها طبيب؛ لا جرعات مخترعة."],
    ["المحفزات المعروفة أو المشتبه بها؛ الصوابين القاسية والعطور؛ الفرك والخدش."],
    ["الوجه/الجفون/الأعضاء التناسلية؛ تورم؛ بثور؛ عدوى؛ انتشار؛ حمى؛ تفاقم؛ عدم تحسن؛ تعرض مهني؛ محفز غير واضح.",
     "ضيق تنفس أو تورم حلق، أو أي علامة طوارئ."],
    cannot_en=["Suspected allergen/irritant not yet identified.", "Eye or mucosal involvement.", "Suspected infection.", "Severe, spreading, recurrent, or persistent disease."],
    cannot_ar=["مسبب/مهيج مشتبه به غير محدد.", "إصابة العين أو الأغشية المخاطية.", "عدوى مشتبه بها.", "حالة شديدة أو منتشرة أو متكررة أو مستمرة."],
)

_reg(
    "Atopic Dermatitis",
    ["Keep a daily trigger + flare diary (soap, wool, heat, sweat, stress, foods, dust, sleep).",
     "Moisturize *according to clinician advice*; use gentle fragrance-free skin care; avoid harsh rubbing.",
     "Wear soft breathable clothing; keep skin cool; trim nails; avoid scratching.",
     "Track sleep disruption, itch intensity, infected areas, and what seems to help or worsen."],
    ["Consistent clinician-confirmed moisturizing + trigger avoidance; follow any prescribed topical/oral plan exactly.",
     "Short lukewarm showers + moisturizing after, if tolerated and advised; rescue treatment per clinician instructions."],
    ["Known irritants/allergens; scratching; harsh soaps; long hot baths; tight synthetic clothing; random new products."],
    ["Pus/oozing/crusting; spreading redness; fever; pain; warmth; eye involvement; sleep disruption + itch; not responding; widespread rash; emergency signs."],
    ["احتفظ بسجل يومي للمحفزات والنوبات (صوابين، صوف، حرارة، تعرّق، توتر، أطعمة، غبار، نوم).",
     "رطّب وفق نصيحة الطبيب؛ استخدم عناية جلد بسيطة بلا عطر؛ تجنّب الفرك القاسي.",
     "ارتدِ ملابس ناعمة تتنفس؛ أبقِ الجلد بارداً؛ قص الأظافر؛ تجنّب الخدش.",
     "تابع تشويش النوم وشدة الحكة والمناطق المصابة وما يساعد أو يفاقم."],
    ["ترطيب وتجنّب المحفزات بعد التأكيد؛ الالتزام بخطة موضعية أو فموية صرفها طبيب.",
     "استحمام قصير بماء فاتر + ترطيب بعده إن تحملت وبإرشاد طبيب؛ علاج طوارئ حسب تعليمات الطبيب."],
    ["مهيجات/مسببات معروفة؛ خدش؛ صوابين قاسية؛ استحمام ساخن طويل؛ ملابس صناعية ضيقة؛ منتجات جديدة عشوائية."],
    ["قيح/إفراز/قشور؛ احمرار متزايد؛ حمى؛ ألم؛ دفء؛ إصابة العين؛ تشويش نوم + حكة؛ عدم استجابة؛ طفح واسع؛ علامات طوارئ."],
    cannot_en=["Suspected infection.", "Eye involvement.", "Severe/widespread/flaring disease not controlled.", "Unclear triggers or treatment response."],
    cannot_ar=["عدوى مشتبه بها.", "إصابة العين.", "حالة شديدة/واسعة غير مضبوطة.", "محفزات غير واضحة أو استجابة علاج غير واضحة."],
)

# Alias for Atopic Dermatitis content
PRACTICAL_GUIDANCE_EN["Eczema"] = PRACTICAL_GUIDANCE_EN["Atopic Dermatitis"]
PRACTICAL_GUIDANCE_AR["Eczema"] = PRACTICAL_GUIDANCE_AR["Atopic Dermatitis"]

_reg(
    "Seborrheic Dermatitis",
    ["Use gentle cleansing; avoid scratching; reduce harsh products; track scalp/face/trunk flare timing.",
     "Keep scalp reasonably clean and dry; choose fragrance-free simple products to test one at a time.",
     "Watch for infection signs; ask clinician about clinician-prescribed shampoo, cream, or combination plan."],
    ["Follow clinician-recommended anti-yeast/anti-inflammatory or moisturizing products if prescribed; no invented ingredients/doses.",
     "Simple maintenance per clinician instructions; avoid relying on unverified internet remedies."],
    ["Scratching; harsh shampoos/soaps; picking scales; random strong topicals; known irritants."],
    ["Infected scalp/skin; spreading redness; fever; pain; hair loss concerns; eye involvement; not improving; severe or recurrent disease; emergency signs."],
    ["تنظيف برفق؛ تجنّب الخدش؛ تقليل المنتجات القاسية؛ تتبع توقيت نوبات الشعر/الوجه/الجذع.",
     "أبقِ الفروة نظيفة وجافة؛ اختبر منتجات بسيطة بلا عطر واحداً تلو الآخر.",
     "راقب علامات العدوى؛ اسأل طبيباً عن شامبو أو كريم أو خطة مشتركة يصفها."],
    ["منتجات مضادة للفطريات أو الالتهاب أو مرطبة إن صرفها طبيب؛ لا مكونات أو جرعات مخترعة.",
     "صيانة بسيطة حسب تعليمات الطبيب؛ تجنّب العلاجات غير الموثّقة."],
    ["خدش؛ شامبو/صوابين قاسية؛ نتف القشور؛ موضعيات قوية عشوائية؛ مهيجات معروفة."],
    ["فروة/جلد مصاب؛ احمرار متزايد؛ حمى؛ ألم؛ تساقط شعر؛ إصابة العين؛ عدم تحسن؛ حالة شديدة أو متكررة؛ علامات طوارئ."],
    cannot_en=["Possible infection.", "Severe recurrence.", "Eye involvement.", "Scalp/nail concerns needing check."],
    cannot_ar=["عدوى مشتبه بها.", "تكرار شديد.", "إصابة العين.", "مخاوف فروة/أظافر تحتاج فحصاً."],
)

_reg(
    "Scabies",
    ["Avoid close contact + shared towels/clothing/bedding until clinician advice; avoid scratching.",
     "Wash recently used linens, towels, and clothing in hot water + hot dryer if appropriate; consider cleaning contacts per clinician.",
     "Track household/close-contact cases + timing; avoid re-exposure to suspected source."],
    ["Follow clinician-prescribed scabicide + household contact treatment if recommended; no invented product or dose.",
     "Supportive care only if not infected + clinician advises; keep skin clean."],
    ["Scratching; shared personal items; random over-the-counter insect products; re-exposure."],
    ["Fever; pus/spreading infection; widespread rash; infant/elderly/immunocompromised; scalp/nail involvement; not improving; multiple contacts; emergency signs."],
    ["تجنّب التلامس المباشر والمناشف/الملابس/الفراش المشتركة حتى تعليمات الطبيب؛ تجنّب الخدش.",
     "اغسل الملابس والمناشف والفراش المستخدمة مؤخراً بماء ساخن + تجفيف ساخن إن ناسب؛ نظّف المتعرضين بإرشاد طبيب.",
     "تتبع حالات المنزل/المخالطين + التوقيت؛ تجنّب إعادة التعرض للمصدر المشتبه به."],
    ["علاج ضد الجرب + علاج المخالطين إن صرفه طبيب؛ لا منتج أو جرعة مخترعة.",
     "رعاية داعمة إن لم توجد عدوى وبإرشاد طبيب؛ أبقِ الجلد نظيفاً."],
    ["خدش؛ أدوات شخصية مشتركة؛ مبيدات حشرات عشوائية؛ إعادة التعرض."],
    ["حمى؛ عدوى/انتشار؛ طفح واسع؛ رضع/كبار سن/مناعة ضعيفة؛ إصابة فروة/أظافر؛ عدم تحسن؛ مخالطون متعددون؛ علامات طوارئ."],
    cannot_en=["Suspected infection.", "Household contacts.", "Infant/elderly/immunocompromised.", "Persistent or widespread disease."],
    cannot_ar=["عدوى مشتبه بها.", "مخالطو المنزل.", "رضع/كبار سن/مناعة ضعيفة.", "حالة مستمرة أو واسعة."],
)

_reg(
    "Tinea Corporis",
    ["Keep affected area clean + dry; wear breathable clothing; change sweaty clothes promptly.",
     "Don't share towels, clothing, or personal items; disinfect shared surfaces if appropriate + clinician advises.",
     "Avoid tight shoes/socks + prolonged heat; track spread + which self-care helps."],
    ["Follow clinician-prescribed antifungal treatment + duration if given; no invented antifungal or dose.",
     "Continue simple keeping-clean + dry measures if not painful/infected + clinician advises."],
    ["Scratching + spreading infection; sharing items; wet sweaty clothes; random antifungals/steroids; applying steroids to suspected fungus."],
    ["Spreading; scalp or nail involvement; face involvement; pus/spreading redness; fever; pain; warmth; not improving; immunocompromised; lesion changing/bleeding; emergency signs."],
    ["أبقِ المنطقة نظيفة وجافة؛ ارتدِ ملابس تتنفس؛ غيّر الملابس المتعرقة بسرعة.",
     "لا تشارك مناشف/ملابس/أدوات شخصية؛ نظّف الأسطح المشتركة إن ناسب + بإرشاد طبيب.",
     "تجنّب الأحذية/الجوارب الضيقة والحرارة الطويلة؛ تتبع الانتشار وما يساعد."],
    ["علاج ضد الفطريات + المدة إن صرفه طبيب؛ لا مضاد فطريات أو جرعة مخترعة.",
     "إبقاء نظيفاً + جافاً إن لم يوجد ألم/عدوى وبإرشاد طبيب."],
    ["خدش + انتشار؛ مشاركة أدوات؛ ملابس مبللة متعرقة؛ مضادات فطريات/ستيرويدات عشوائية؛ وضع ستيرويد على فطريات مشتبه بها."],
    ["انتشار؛ إصابة فروة/أظافر؛ إصابة وجه؛ قيح/احمرار؛ حمى؛ ألم؛ دفء؛ عدم تحسن؛ مناعة ضعيفة؛ تغيّر/نزيف؛ علامات طوارئ."],
    cannot_en=["Scalp/nail involvement.", "Face involvement.", "Suspected infection.", "Not responding or spreading."],
    cannot_ar=["إصابة فروة/أظافر.", "إصابة وجه.", "عدوى مشتبه بها.", "عدم الاستجابة أو الانتشار."],
)

# Skin-lesion / cancer-type conditions share safe practical scaffolding but stay condition-labelled.
_LESION_EN = [
    "Don't pick, scratch, scrub, or squeeze the lesion.",
    "Photograph changes; track size, shape, colour, bleeding, pain, itching, crusting, and duration; note sun exposure.",
    "Bring photos + your symptom list + medication list to your appointment.",
    "Protect skin from sun when advised + independently checked; don't rely on self-diagnosis.",
]
_LESION_AR = [
    "لا تنتق / تخدش / تفرك / تعصر الآفة.",
    "صوّر التغيّرات؛ تابع الحجم والشكل واللون والنزيف والألم والحكة والقشور والمدة؛ لاحظ التعرض للشمس.",
    "احضر الصور + قائمة أعراضك + قائمة أدويتك للموعد.",
    "احمِ الجلد من الشمس بعد تأكيد وإرشاد؛ لا تعتمد على التشخيص الذاتي.",
]
_LESION_AVOID_EN = ["Picking/scratching; unverified creams; sun unprotected if advised against; assuming it is harmless."]
_LESION_AVOID_AR = ["النتف/الخدش؛ كريمات غير موثّقة؛ الشمس بلا حماية؛ افتراض أنها غير خطرة."]

_LESION_CONDITIONS = [
    ("Actinic Keratosis", "تقرن سطحي", "التقرن السطحي", "sun-damaged rough spot needs checking"),
    ("Actinic Keratoses and Intraepithelial Carcinoma", "تقرن سطحي + سرطان داخل البشرة", "تقرن سطحي وسرطان داخل البشرة", "needs dermatologist assessment"),
    ("Basal Cell Carcinoma", "سرطان الخلايا القاعدية", "سرطان الخلايا القاعدية", "skin cancer needs specialist care"),
    ("Squamous Cell Carcinoma", "سرطان الخلايا الحرشفية", "سرطان الخلايا الحرشفية", "skin cancer needs specialist care"),
    ("Melanoma", "الورم الأسود الخبيث", "الميلانوما", "changing pigmented lesion needs urgent checking"),
    ("Melanocytic Nevus", "شامة صبغية", "الشامة الصبغية", "changing mole needs checking"),
    ("Benign Keratosis-like Lesion", "آفة مشابهة للتقرن الحميد", "آفة مشابهة للتقرن الحميد", "recheck if changing"),
    ("Seborrheic Keratosis", "تقرن دهني", "التقرن الدهني", "recheck if changing or bleeding"),
    ("Dermatofibroma", "ورم ليفي جلدي", "الورم الليفي الجلدي", "recheck if changing"),
    ("Vascular Lesion", "آفة وعائية", "الآفة الوعائية", "recheck if changing or bleeding; bleeding that does not stop is emergency"),
]

for _name, _label_ar, _name_ar, _why in _LESION_CONDITIONS:
    _extra_en = ["Any rapid change, bleeding, pain, ulceration, non-healing, swelling, or spreading redness."]
    _extra_ar = ["أي تغيّر سريع أو نزيف أو ألم أو تقرح أو عدم التئام أو تورم أو احمرار متزايد."]
    if _name == "Melanoma":
        _extra_en = ["ABCDE: asymmetry, irregular border, colour variation, diameter growth, evolving.", "New or changing pigmented lesion; bleeding; non-healing; lymph-node swelling; spreading pigmentation."]
        _extra_ar = ["ABCDE: عدم تماثل، حدود غير منتظمة، اختلاف اللون، نمو القطر، تطور.", "آفة صبغية جديدة أو متغيّرة؛ نزيف؛ عدم التئام؛ تورم عقدة لمفاوية؛ انتشار صبغة."]
    _reg(
        _name,
        _LESION_EN,
        [f"Let a dermatologist check it because it may need {_why}.",
         "Clarify which clinician-prescribed procedure or treatment, if any, applies; no self-treatment or invented medication."],
        _LESION_AVOID_EN,
        _extra_en + ["Any emergency warning sign."],
        _LESION_AR,
        [f"اطلب من طبيب جلدية فحصها لأنها قد تحتاج: {_name_ar}.",
         "توضيح الإجراء أو العلاج الذي يصفه الطبيب إن وجد؛ لا علاج ذاتي أو دواء مخترع."],
        _LESION_AVOID_AR,
        _extra_ar + ["أي علامة طوارئ."],
        cannot_en=["Any changing, bleeding, painful, ulcerated, non-healing, or spreading lesion.", "Suspected skin cancer.", "Lesion in cosmetically/functionally sensitive area."],
        cannot_ar=["آفة متغيّرة أو نازفة أو مؤلمة أو متقرحة أو غير ملتئمة أو منتشرة.", "سرطان جلدي مشتبه به.", "آفة في منطقة حساسة."],
    )

# Fallback for any condition
_GENERAL_GUIDANCE_EN = {
    "practical_advice": ["Keep the area clean; avoid scratching/picking; track symptoms, changes, triggers, duration, and photos.", "Bring symptoms + medication + allergy list to your appointment.", *INFLAMMATORY_TAIL_EN],
    "solutions": ["Follow clinician-confirmed self-care + prescribed plan; no invented drugs/doses; seek re-check if not improving."],
    "what_to_avoid": ["Scratching; random products; self-prescribing; ignoring emergency warnings."],
    "when_to_contact_doctor": ["Uncertain cause; not improving; spreading; infection; pain; bleeding; changing lesion; emergency signs.", *COMMON_DOCTOR_ESCALATION_EN],
    "cannot_self_manage": ["Anything requiring diagnosis; prescription; procedure; infection treatment; cancer check.", "Any emergency warning sign."],
    "questions_for_doctor": COMMON_QUESTIONS_EN,
}
_GENERAL_GUIDANCE_AR = {
    "practical_advice": ["أبقِ المنطقة نظيفة؛ تجنّب الخدش/النتف؛ تتبع الأعراض والتغيّرات والمحفزات والمدة والصور.", "احضر قائمة الأعراض + الأدوية + الحساسية للموعد.", *INFLAMMATORY_TAIL_AR],
    "solutions": ["اتبع الرعاية والخطة التي يؤكدها طبيب؛ لا أدوية/جرعات مخترعة؛ أعد الفحص إن لم يتحسن."],
    "what_to_avoid": ["الخدش؛ منتجات عشوائية؛ الوصف الذاتي؛ تجاهل علامات الطوارئ."],
    "when_to_contact_doctor": ["سبب غير واضح؛ عدم تحسن؛ انتشار؛ عدوى؛ ألم؛ نزيف؛ آفة متغيّرة؛ علامات طوارئ.", *COMMON_DOCTOR_ESCALATION_AR],
    "cannot_self_manage": ["ما يحتاج تشخيصاً؛ وصفة؛ إجراء؛ علاج عدوى؛ فحص سرطان.", "أي علامة طوارئ."],
    "questions_for_doctor": COMMON_QUESTIONS_AR,
}


def practical_guidance_for(disease: str | None, language: str = "en") -> dict[str, Any]:
    canonical = canonical_disease(disease) if disease else None
    condition = canonical or disease or "unspecified condition"
    name_ar = ""
    for spec in DISEASES:
        if spec.name == condition:
            name_ar = spec.name_ar
            break
    if language == "ar":
        source = PRACTICAL_GUIDANCE_AR.get(condition, _GENERAL_GUIDANCE_AR)
    else:
        source = PRACTICAL_GUIDANCE_EN.get(condition, _GENERAL_GUIDANCE_EN)
    return {
        "condition": condition,
        "condition_ar": name_ar or condition,
        "language": language,
        "review_status": "draft_pending_clinician_review",
        "not_medical_prescription": True,
        **{key: list(value) for key, value in source.items()},
    }


# ---------------- Translation runtime ----------------

URL_RE = re.compile(r"https?://\S+|doi:\s*\S+", re.IGNORECASE)

@lru_cache(maxsize=1)
def _argos_available() -> bool:
    try:
        import argostranslate.package  # noqa: F401
        import argostranslate.translate  # noqa: F401
    except Exception:
        return False
    try:
        installed = argostranslate.package.get_installed_packages()
        return any(pkg.from_code == "en" and pkg.to_code == "ar" for pkg in installed)
    except Exception:
        return False


@lru_cache(maxsize=4096)
def _cached_translate(text: str, language: str) -> str:
    return _translate_uncached(text, language)


def _protected_translate(text: str) -> str:
    import argostranslate.translate

    # Protect known medical + app terms inside longer sentences, plus URLs.
    # Numeric placeholders are used because local MT preserves numbers but
    # transliterates/splits letter markers.
    replacements: list[tuple[str, str]] = []   # (placeholder, replacement)
    protected = text
    terms = sorted(TERM_OVERRIDES_EN_AR.items(), key=lambda item: len(item[0]), reverse=True)
    for index, (english, arabic) in enumerate(terms):
        if not english:
            continue
        pattern = re.compile(re.escape(english), re.IGNORECASE)
        if not pattern.search(protected):
            continue
        placeholder = str(7001 + index)
        protected = pattern.sub(placeholder, protected)
        replacements.append((placeholder, arabic))
    url_matches = list(URL_RE.finditer(protected))
    for index, match in enumerate(url_matches):
        placeholder = str(9001 + index)
        protected = protected.replace(match.group(0), placeholder)
        replacements.append((placeholder, match.group(0)))

    translated = argostranslate.translate.translate(protected, "en", "ar")
    for placeholder, replacement in replacements:
        translated = translated.replace(placeholder, replacement)
    return translated


def _translate_with_groq(text: str, language: str) -> str | None:
    if os.getenv("TRANSLATION_PROVIDER", "").casefold() != "groq":
        return None
    if os.getenv("TRANSLATION_ALLOW_REMOTE", "").casefold() not in {"1", "true", "yes"}:
        return None
    api_key = os.getenv("GROQ_API_KEY") or os.getenv("GENERATOR_API_KEY")
    if not api_key:
        return None
    try:
        from groq import Groq

        client = Groq(api_key=api_key, timeout=30)
        target = "Modern Standard Arabic" if language == "ar" else language
        response = client.chat.completions.create(
            model=os.getenv("TRANSLATION_MODEL", os.getenv("GENERATOR_MODEL", "openai/gpt-oss-20b")),
            temperature=0,
            max_tokens=min(4000, max(256, len(text) * 3)),
            messages=[
                {"role": "system", "content": (
                    "Translate the user's text to " + target + ". Translate EVERYTHING. "
                    "Do not add, remove, or invent medical facts, drug names, doses, diagnoses, "
                    "or sources. Preserve numbers, URLs, chunk IDs, proper citations, disclaimers "
                    "(translate their meaning, don't weaken them). Return only the translation."
                )},
                {"role": "user", "content": text},
            ],
        )
        output = (response.choices[0].message.content or "").strip()
        return output or None
    except Exception:
        return None


def _translate_uncached(text: str, language: str) -> str:
    if language != "ar" or not text or not re.search(r"[A-Za-z]", text):
        return text
    stripped = text.strip()
    # Exact app/medical phrases + condition names.
    exact = TERM_OVERRIDES_EN_AR.get(stripped) or TERM_OVERRIDES_EN_AR_LOWER.get(stripped.casefold()) or KNOWN_STRINGS_EN_AR.get(stripped)
    if exact:
        return exact
    # Preserve pure URLs / source references with no prose.
    if URL_RE.fullmatch(stripped):
        return stripped
    if _argos_available():
        try:
            return _protected_translate(text)
        except Exception:
            pass
    remote = _translate_with_groq(text, language)
    if remote:
        return remote
    # Sentence/line known-string fallback.
    lines = text.splitlines()
    if len(lines) > 1:
        translated_lines = [translate_text(line, language) if line.strip() else line for line in lines]
        return "\n".join(translated_lines)
    return text


def translate_text(value: Any, language: str = "ar", *, preserve_source: bool = False) -> str:
    """Translate *value* to *language* when local/optional translation is available.

    Returns original text honestly when no translation backend can render it.
    ``preserve_source`` skips translation (e.g. verbatim source quotes when a
    caller wants original + separate translation) - rendering currently
    translates rendered output, not stored evidence.
    """
    if value is None:
        return ""
    text = str(value)
    if not text.strip() or language != "ar" or preserve_source:
        return text
    return _cached_translate(text, "ar")


def localize_disease(name: str | None, language: str = "en") -> str:
    if not name:
        return ""
    canonical = canonical_disease(name) or name
    if language != "ar":
        return canonical
    for spec in DISEASES:
        if spec.name == canonical:
            return spec.name_ar or canonical
    return translate_text(canonical, "ar")


def localize_list(items: list[str] | tuple[str, ...] | None, language: str = "en") -> list[str]:
    if language != "ar":
        return list(items or [])
    return [translate_text(item, "ar") for item in (items or [])]
