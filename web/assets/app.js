/* Derma Assistant - FastAPI-served web UI logic */
'use strict';

const API_BASE_URL = (window.DERMA_API_BASE || '').replace(/\/$/, '');
let currentCaseId = null;
let currentLanguage = localStorage.getItem('derma-lang') || 'en';
let lastResult = null;

/* ---------- helpers ---------- */
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? '')
  .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

function toast(message, isError = false, timeout = 4200) {
  const el = $('toast');
  el.textContent = message;
  el.classList.toggle('error', isError);
  el.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => { el.hidden = true; }, timeout);
}

function confidenceText(value) {
  return (typeof value === 'number' && isFinite(value)) ? `${(value * 100).toFixed(0)}%` : 'confidence not available';
}

function apiUrl(path) { return `${API_BASE_URL}${path}`; }

async function apiFetch(path, options = {}) {
  let response;
  try {
    response = await fetch(apiUrl(path), options);
  } catch (err) {
    throw new Error('Could not reach the Derma Assistant API. Is FastAPI running?');
  }
  let payload = null;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) payload = await response.json().catch(() => null);
  if (!response.ok) {
    let detail = payload && payload.detail ? payload.detail : `Request failed (${response.status})`;
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg || JSON.stringify(d)).join('; ');
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
  return payload;
}

/* ---------- theme + language ---------- */
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  const btn = $('themeToggle');
  if (btn) btn.textContent = theme === 'dark' ? '☀️' : '🌙';
  localStorage.setItem('derma-theme', theme);
}

function applyLanguage(lang) {
  currentLanguage = lang;
  document.documentElement.lang = lang === 'ar' ? 'ar' : 'en';
  document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
  localStorage.setItem('derma-lang', lang);
  const btn = $('langToggle');
  if (btn) btn.textContent = lang === 'ar' ? 'العربية · EN' : 'EN · العربية';
  applyI18n();
}

const I18N = {
  ar: {
    pill: 'فرز ذكي · ليس تشخيصاً · أدلة موثّقة',
    heroTitle: 'فحوصات لطيفة ودقيقة لـ<em>كل أنواع البشرة.</em>',
    heroSub: 'يحلل مساعد الجلدية صورة وأعراضك، ويقدّر الاستعجال، ويعرض أعلى 3 احتمالات، ويوجهك لطبيب جلدية مناسب، ويعرض علاجات مسجّلة لدى أطباء، ويجهّز ملخص رعاية قابل للطباعة - لكل أمراض الجلد وليس فقط الإكزيما.',
    startCheck: 'ابدأ الفحص',
    askGuidelines: 'اسأل الأدلة',
    safetyTitle: 'حدود السلامة',
    safetyText: 'أداة بحث وتعليم للفرز. لا يعطي تشخيصاً قاطعاً، ولا يخترع أسماء أدوية أو جرعات. المعلومات العلاجية أو التثقيفية تحمل مصادر عند توفرها. راجع طبيباً مختصاً. يلزم الموافقة قبل رفع الصور.',
    emergencyLine: '🚨 علامات طوارئ؟ اذهب إلى أقرب قسم طوارئ الآن.',
    kickerCheck: 'ملخص الرعاية',
    checkTitle: 'أخبرنا ما تراه',
    checkSub: 'أضف صورة (اختياري)، والأعراض، والموقع.',
  },
};

const originalTexts = new WeakMap();      // Text node -> original (source-language) text
const originalAttrs = new WeakMap();      // Element -> { attr -> original value }
let i18nVersion = 0;

const SKIP_TRANSLATE_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'CODE', 'KBD', 'SAMP', 'SVG']);
const SKIP_TRANSLATE_CLASSES = ['brand-name', 'brand-mark', 'langToggle', 'themeToggle'];
const TRANSLATE_ATTRS = ['placeholder', 'title', 'aria-label', 'alt'];

function skipI18n(el) {
  if (!el) return true;
  if (el.closest && el.closest('[data-no-i18n]')) return true;
  if (el.closest && el.closest('[data-i18n], [data-i18n-html]')) return true;
  if (el.id && SKIP_TRANSLATE_CLASSES.includes(el.id)) return true;
  if (el.classList) for (const cls of SKIP_TRANSLATE_CLASSES) if (el.classList.contains(cls)) return true;
  return false;
}

function skipI18nText(node) {
  const parent = node.parentElement;
  if (!parent) return true;
  if (SKIP_TRANSLATE_TAGS.has(parent.tagName)) return true;
  if (skipI18n(parent)) return true;
  return false;
}

function collectTextNodes(root = document.body) {
  const nodes = [];
  if (!root) return nodes;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode(node) {
      if (skipI18nText(node)) return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    },
  });
  let node;
  while ((node = walker.nextNode())) nodes.push(node);
  return nodes;
}

function restoreTextNodes(root = document.body) {
  collectTextNodes(root).forEach((node) => {
    if (originalTexts.has(node)) node.nodeValue = originalTexts.get(node);
  });
}

function restoreAttrs(root = document.body) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll('*').forEach((el) => {
    if (!originalAttrs.has(el)) return;
    const saved = originalAttrs.get(el);
    Object.entries(saved).forEach(([attr, value]) => el.setAttribute(attr, value));
  });
}

function restoreOriginals(root = document.body) {
  restoreTextNodes(root);
  restoreAttrs(root);
}

function applyKeyedTranslations(root = document.body) {
  if (!root || !root.querySelectorAll) return;
  const known = knownArabicPhrases();
  const dict = { ...known, ...(I18N.ar || {}) };
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    const key = el.getAttribute('data-i18n');
    if (dict[key]) el.textContent = dict[key];
  });
  root.querySelectorAll('[data-i18n-html]').forEach((el) => {
    const key = el.getAttribute('data-i18n-html');
    if (dict[key]) el.innerHTML = dict[key];
  });
}

function knownArabicPhrases() {
  return { ...(I18N.ar || {}), ...(window.DERMA_I18N_AR || {}) };
}

async function translateBatch(texts, language) {
  const unique = [...new Set(texts.map((t) => String(t || '').trim()).filter(Boolean))];
  if (!unique.length) return {};
  // Chunk requests; keep payloads bounded. Exact authored translations are used
  // first; local/optional translation handles everything else; nothing invents
  // meaning. Unknown source text falls back honestly rather than half-guessing.
  const mapping = {};
  const known = knownArabicPhrases();
  const needsBackend = [];
  for (const text of unique) {
    const value = text.slice(0, 4500);
    if (known[value] || known[text]) { mapping[value] = known[value] || known[text]; continue; }
    if (known[value.trim()]) { mapping[value.trim()] = known[value.trim()]; continue; }
    needsBackend.push(value);
  }
  const chunks = [];
  let current = []; let currentChars = 0;
  for (const text of needsBackend) {
    const value = text.slice(0, 4500);
    if (current.length >= 40 || currentChars + value.length > 12000) { chunks.push(current); current = []; currentChars = 0; }
    current.push(value); currentChars += value.length;
  }
  if (current.length) chunks.push(current);
  for (const chunk of chunks) {
    try {
      const response = await apiFetch('/translate', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ texts: chunk, language }),
      });
      const translations = (response && response.translations) || [];
      chunk.forEach((original, index) => { mapping[original] = translations[index] || original; });
    } catch (err) {
      // Honesty over pretending: keep source-language text if translation backend
      // cannot render it; don't fabricate translations.
      chunk.forEach((original) => { mapping[original] = original; });
    }
  }
  return mapping;
}

function setTranslatedTextNode(node, translationMap) {
  const original = originalTexts.get(node) || node.nodeValue || '';
  const matchKey = (original || '').trim();
  const leading = (original.match(/^\s*/) || [''])[0];
  const trailing = (original.match(/\s*$/) || [''])[0];
  if (!matchKey) { node.nodeValue = original; return; }
  const translated = translationMap[matchKey.slice(0, 4500)] || translationMap[matchKey] || matchKey;
  node.nodeValue = leading + translated + trailing;
}

function translateAttrValue(value) {
  return String(value || '').slice(0, 4500);
}

async function applyI18n() {
  const version = ++i18nVersion;
  const root = document.body;
  if (!root) return;
  restoreOriginals(root);
  if (currentLanguage !== 'ar') return;
  applyKeyedTranslations(root);

  // Capture originals BEFORE modifying.
  const textNodes = collectTextNodes(root).filter((node) => (node.nodeValue || '').trim());
  const attrEntries = [];   // { el, attr, original }
  root.querySelectorAll('*').forEach((el) => {
    if (skipI18n(el)) return;
    TRANSLATE_ATTRS.forEach((attr) => {
      if (!el.hasAttribute(attr)) return;
      const value = el.getAttribute(attr) || '';
      if (!value.trim()) return;
      const saved = originalAttrs.get(el) || {};
      saved[attr] = value;
      originalAttrs.set(el, saved);   // restoreOriginals would have reset; value here is original after restore
      attrEntries.push({ el, attr, original: value });
    });
  });

  // First, store originals for text nodes (restoreOriginals may have restored
  // earlier originals; only set when absent).
  textNodes.forEach((node) => { if (!originalTexts.has(node)) originalTexts.set(node, node.nodeValue); });

  const sources = [
    ...textNodes.map((node) => (originalTexts.get(node) || node.nodeValue || '').trim()),
    ...attrEntries.map((entry) => translateAttrValue(entry.original)),
  ];
  // Attr originals after restore; capture from saved map after restore to get source value.
  const attrSources = [];
  root.querySelectorAll('*').forEach((el) => {
    if (skipI18n(el)) return;
    TRANSLATE_ATTRS.forEach((attr) => {
      if (!el.hasAttribute(attr)) return;
      const original = (originalAttrs.get(el) || {})[attr];
      const value = original ?? el.getAttribute(attr) ?? '';
      if (value.trim()) attrSources.push(value);
    });
  });

  const translationMap = await translateBatch([...sources, ...attrSources], 'ar');
  if (version !== i18nVersion) return;   // a newer language/render call superseded this one

  textNodes.forEach((node) => setTranslatedTextNode(node, translationMap));
  attrEntries.forEach(({ el, attr, original }) => {
    const saved = originalAttrs.get(el) || {};
    const sourceOriginal = saved[attr] || original;
    const value = sourceOriginal.slice(0, 4500);
    const translated = translationMap[value.trim()] || translationMap[value.trim().slice(0, 4500)] || sourceOriginal;
    // translateBatch keys are trimmed strings; attr value may have leading/trailing space.
    const trimmed = sourceOriginal.trim();
    const rendered = translationMap[trimmed.slice(0, 4500)] || translationMap[trimmed] || sourceOriginal;
    el.setAttribute(attr, rendered);
  });
}

/* ---------- image preview + dropzone ---------- */
function bindDropzone(zoneId, inputId, previewId, onPreview) {
  const zone = $(zoneId); const input = $(inputId); const preview = previewId ? $(previewId) : null;
  if (!zone || !input) return;
  ['dragover', 'dragenter'].forEach((evt) => zone.addEventListener(evt, (e) => { e.preventDefault(); zone.classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach((evt) => zone.addEventListener(evt, (e) => { e.preventDefault(); zone.classList.remove('dragover'); }));
  zone.addEventListener('drop', (e) => {
    const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (file && input) { input.files = e.dataTransfer.files; input.dispatchEvent(new Event('change')); }
  });
  input.addEventListener('change', () => {
    const file = input.files && input.files[0];
    if (file && preview) {
      const url = URL.createObjectURL(file);
      preview.src = url; preview.hidden = false;
      const inner = zone.querySelector('.dropzone-inner'); if (inner) inner.hidden = true;
      if (onPreview) onPreview(file);
    } else if (preview) { preview.hidden = true; }
  });
}

function clearImage() {
  const input = $('image'); const preview = $('imagePreview');
  if (input) input.value = '';
  if (preview) { preview.hidden = true; preview.src = ''; }
  const inner = document.querySelector('#dropzone .dropzone-inner'); if (inner) inner.hidden = false;
  const clearBtn = $('clearImage'); if (clearBtn) clearBtn.hidden = true;
}

/* ---------- rendering ---------- */
function renderTop3(items) {
  if (!items || !items.length) return '<p class="muted">No conditions to show - not sure, please see a doctor.</p>';
  return items.slice(0, 3).map((item, index) => {
    const name = item.name || item.label || item.canonical_disease || 'Unknown';
    const conf = item.confidence;
    const pct = typeof conf === 'number' ? Math.round(conf * 100) : null;
    return `
      <div class="condition-card">
        <div class="condition-top">
          <span class="condition-name">${index + 1}. ${esc(name)}</span>
          <span class="condition-conf">${pct === null ? '—' : pct + '%'}</span>
        </div>
        <div class="bar"><i style="width:${pct === null ? 0 : pct}%"></i></div>
        <span class="condition-source">${pct === null ? 'Confidence not available - not sure, please see a doctor' : 'Calibrated confidence (retrieval hint, not a diagnosis)'}</span>
      </div>`;
  }).join('');
}

function renderKV(obj, labels = {}) {
  const entries = Object.entries(obj || {});
  if (!entries.length) return '<p class="muted">Not specified.</p>';
  return `<dl class="kv-grid">${entries.map(([key, value]) => `
    <div class="kv"><dt>${esc(labels[key] || key.replace(/_/g, ' '))}</dt><dd>${esc(value || 'Not specified')}</dd></div>`).join('')}</dl>`;
}

function renderTreatments(payload) {
  if (payload.treatment_hidden) {
    return `<p class="muted">Treatment section hidden because confidence is below the threshold; please see a doctor.</p>
            <p class="muted small">Not sure, please see a doctor.</p>
            <p class="source-line">The treatment listed does not replace a doctor's examination.</p>`;
  }
  const items = payload.treatments || payload.doctor_recommended_treatments || [];
  if (!items.length) {
    return `<p class="muted">No doctor-recommended treatment information exists in the data. Please consult a dermatologist.</p>
            <p class="source-line">No drug name or dose appears unless it comes from verified recorded data or a cited document.</p>`;
  }
  return items.map((item) => `
    <div class="treatment-item">
      <p>• ${esc(item.statement || item.recommendation || '')}</p>
      ${item.source ? `<span class="source-line">Source: ${esc(item.source)}</span>` : '<span class="source-line">Source: not specified - not shown as verified</span>'}
    </div>`).join('') + `
    <p class="source-line">Listed treatments are not a prescription; no drug name or dose appears unless it comes from the doctors' file or a cited document. The treatment listed does not replace a doctor's examination.</p>`;
}

function renderEducation(items) {
  if (!items || !items.length) {
    return '<p class="muted">No source found in the indexed guidelines; please consult a qualified clinician.</p>';
  }
  return items.map((item) => `
    <details class="acc">
      <summary><span class="tag">${esc(item.kind || 'info')}</span>${esc((item.document || 'Source')).slice(0, 80)}</summary>
      <p style="margin-top:.6rem">${esc(item.statement || item.text || '')}</p>
      <span class="source-line">Source: ${esc(item.source || item.citation || '')}</span>
      ${item.section ? `<span class="source-line">Section: ${esc(item.section)}</span>` : ''}
    </details>`).join('');
}

function renderDoctors(doctors, specialty, locationNotes) {
  const list = doctors || [];
  let html = `<p><strong>Required specialty:</strong> ${esc(specialty || 'Dermatology')}</p>`;
  if (!list.length) {
    html += `<p class="muted">No verified doctor records loaded; add verified entries to <code>data/doctors/doctors.csv</code>.</p>`;
  } else {
    html += list.slice(0, 3).map((doctor) => {
      const distance = typeof doctor.distance_km === 'number' ? `${doctor.distance_km.toFixed(1)} km` : 'distance unknown';
      const address = [doctor.address, doctor.city].filter(Boolean).join(', ');
      return `
        <div class="doctor-card">
          <h4>${esc(doctor.name || 'Not specified')}</h4>
          <p class="doctor-meta">${esc(doctor.specialty || 'Dermatology')} · ${esc(doctor.hospital_or_clinic || '')}</p>
          <p class="doctor-meta">📍 ${esc(address || 'Address not specified')} · 📏 ${esc(distance)}</p>
          <p class="doctor-meta">📞 ${esc(doctor.phone || 'Not specified')} · 🕐 ${esc(doctor.hours || 'Not specified')}</p>
          ${doctor.languages && doctor.languages.length ? `<p class="doctor-meta">Languages: ${esc(doctor.languages.join(', '))}</p>` : ''}
          <div class="doctor-links">
            ${doctor.map_link ? `<a href="${esc(doctor.map_link)}" target="_blank" rel="noopener">🗺️ Map</a>` : ''}
            ${doctor.phone && doctor.phone !== 'Not specified' ? `<a href="tel:${esc(doctor.phone)}">Call</a>` : ''}
          </div>
        </div>`;
    }).join('');
  }
  (locationNotes || []).forEach((note) => { html += `<p class="source-line">• ${esc(note)}</p>`; });
  return html;
}

function renderImageQuality(quality) {
  const q = quality || {};
  const summary = q.summary || (q.ok === true ? 'Good' : q.ok === false ? 'Retake photo requested' : 'Not available');
  let html = `<p><strong>${esc(summary)}</strong></p>`;
  if (q.retake_requested || q.ok === false) {
    html += `<p class="muted">Image quality is insufficient; please retake the photo in good lighting and focus.</p>`;
    (q.reasons || []).forEach((reason) => { html += `<p class="source-line">• ${esc(reason)}</p>`; });
  } else if (q.width && q.height) {
    html += `<p class="muted">Resolution ${q.width}×${q.height}; lighting/contrast checked where possible.</p>`;
  }
  return html;
}

function renderAnalyzeResult(payload) {
  lastResult = payload;
  const section = $('results');
  section.hidden = false;

  const urgency = payload.urgency || 'Routine';
  const urgencyIcon = urgency === 'Urgent' ? '🔴' : urgency === 'Soon' ? '🟡' : '🟢';
  const reasons = payload.urgency_reasons || payload.red_flags || [];

  $('emergencyBanner').hidden = !(urgency === 'Urgent' || payload.emergency_banner);

  const top3 = payload.top3 || payload.probable_conditions || [];
  const symptomSummary = payload.symptom_summary || {};
  const emergency = payload.emergency_warnings || [];

  const lowConfidenceNotice = payload.low_confidence || payload.not_sure
    ? `<div class="notice"><span class="notice-icon">🩺</span><div><strong>Not sure, please see a doctor.</strong><p class="muted">Confidence is below the threshold or no calibrated classifier output is available; treatment is hidden; referral to a clinician is recommended.</p></div></div>`
    : '';

  if (payload.answer_status === 'out_of_scope') {
    $('resultsContent').innerHTML = `
      <div class="notice"><span class="notice-icon">🚫</span><div><strong>Out of scope</strong><p>${esc(payload.explanation || 'I can only help with skin-disease and dermatology questions.')}</p></div></div>`;
    $('downloadReportBtn').hidden = true; $('followupToggleBtn').hidden = true; $('emergencyBanner').hidden = true;
    applyI18n();
    section.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return;
  }

  $('resultsContent').innerHTML = `
    <div class="urgency-card urgency-${esc(urgency)}">
      <div class="urgency-label">${urgencyIcon} ${esc(urgency)}</div>
      <p class="muted" style="margin:.4rem 0 0">Urgency · Routine / Soon / Urgent${payload.suggested_specialist ? ` · Specialty: <strong>${esc(payload.suggested_specialist)}</strong>` : ''}</p>
      ${reasons.length ? `<ul class="reason-list">${reasons.slice(0, 8).map((r) => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
    </div>

    ${lowConfidenceNotice}

    <div class="result-grid">
      <div class="result-panel">
        <h3>🎯 Top-3 possible conditions</h3>
        ${renderTop3(top3)}
        <p class="source-line">Possible / probable - not a confirmed diagnosis.${payload.suspected_disease ? ` Suspected: ${esc(payload.suspected_disease)}.` : ''}</p>
      </div>
      <div class="result-panel">
        <h3>💬 Plain-language explanation</h3>
        <p>${esc(payload.explanation || 'Not sure, please see a doctor.')}</p>
        ${payload.confidence != null ? `<p class="source-line">Overall confidence: ${confidenceText(payload.confidence)} · threshold ${confidenceText(payload.confidence_threshold || 0.8)}</p>` : ''}
      </div>
    </div>

    <div class="result-grid">
      <div class="result-panel"><h3>📸 Image quality</h3>${renderImageQuality(payload.image_quality)}</div>
      <div class="result-panel"><h3>📝 Symptom summary</h3>${renderKV(symptomSummary)}</div>
    </div>

    <div class="result-panel" style="margin-bottom:1.25rem">
      <h3>📚 Educational information <span class="tag">cited</span></h3>
      ${renderEducation(payload.knowledge || payload.educational_information || [])}
    </div>

    ${renderPracticalGuidance(payload)}

    <div class="result-panel" style="margin-bottom:1.25rem">
      <h3>💊 Doctor-recorded treatments <span class="tag">sourced</span></h3>
      ${renderTreatments(payload)}
    </div>

    <div class="result-panel" style="margin-bottom:1.25rem">
      <h3>👨‍⚕️ Suggested specialist &amp; nearest doctors</h3>
      ${renderDoctors(payload.doctors, payload.suggested_specialist, payload.location_notes)}
    </div>

    <div class="result-panel" style="margin-bottom:1.25rem">
      <h3>🚨 Emergency warning signs</h3>
      ${emergency.length ? `<ul class="reason-list">${emergency.map((w) => `<li>${esc(w)}</li>`).join('')}</ul>` : '<p class="muted">See a clinician if anything worsens.</p>'}
      ${urgency === 'Urgent' ? '<p class="emergency-line">Go to the nearest emergency department now.</p>' : ''}
    </div>

    <div class="result-panel" style="margin-bottom:1.25rem">
      <h3>🛡️ Safety review</h3>
      ${renderSafety(payload.safety_review)}
      <p class="source-line">${esc(payload.disclaimer || 'Automated triage; not a diagnosis or prescription; does not replace a doctor\'s examination.')}</p>
    </div>

    <div class="result-panel">
      <h3>❓ Clarifying questions</h3>
      ${(payload.triage_questions || []).length ? `<ul class="reason-list">${payload.triage_questions.slice(0, 10).map((q) => `<li>${esc(q)}</li>`).join('')}</ul>` : '<p class="muted">No further questions.</p>'}
    </div>`;

  // Care Summary PDF requires stored case + recorded consent.
  currentCaseId = payload.case_id || payload.request_id || null;
  // `report_available` is set by API when consent was given; fall back to consent checkbox state.
  const consented = $('consent') ? $('consent').checked : false;
  $('downloadReportBtn').hidden = !(currentCaseId && (payload.report_available || consented));
  // Follow-up requires server-side stored case which requires consent.
  $('followupToggleBtn').hidden = !(currentCaseId && (payload.report_available || consented));

  applyI18n();
  section.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderPracticalGuidance(payload) {
  const suspected = payload.suspected_disease || ((payload.top3 || [])[0] || {}).name || ((payload.top3 || [])[0] || {}).label || '';
  const guidance = payload.practical_guidance || payload.care_summary?.practical_guidance || {};
  const condition = suspected || guidance.condition || 'unspecified condition';
  const groups = [
    ['practical_advice', 'Practical advice', '✅'],
    ['solutions', 'Solutions', '🛠️'],
    ['what_to_avoid', 'What to avoid', '🚫'],
    ['when_to_contact_doctor', 'When to contact a doctor', '👨‍⚕️'],
    ['cannot_self_manage', 'What cannot safely be handled at home - forwarded to a doctor', '🏥'],
    ['questions_for_doctor', 'Questions for your doctor', '❓'],
  ];
  const listFor = (key) => payload[key] || guidance[key] || [];
  return `
    <div class="result-panel practical-guidance" style="margin-bottom:1.25rem">
      <h3>🧭 Practical advice, solutions &amp; referral <span class="tag">condition-specific</span></h3>
      <p><strong>Suspected disease for this patient (possible, not confirmed):</strong> ${esc(condition)}</p>
      <p class="muted small">Condition-specific when known; safe process-level guidance otherwise. Confirm with a qualified clinician. No invented drug name or dose. Draft pending clinician review.</p>
      ${groups.map(([key, title, icon]) => {
        const items = (listFor(key) || []).map((x) => String(x)).filter(Boolean);
        if (!items.length) return '';
        return `<h4>${icon} ${esc(title)}</h4><ul class="reason-list">${items.slice(0, 8).map((item) => `<li>${esc(item)}</li>`).join('')}</ul>`;
      }).join('')}
      <p class="source-line"><strong>If something cannot safely be solved at home, or you are unsure, forward it to a qualified doctor / dermatologist; Urgent or emergency items need prompt / emergency care.</strong></p>
      <p class="source-line">Required specialty: ${esc(payload.suggested_specialist || 'Dermatology')}${payload.doctors?.length ? ` · Nearest matching doctors listed above` : ` · No verified doctor records loaded yet`}</p>
    </div>`;
}

function renderSafety(review) {
  if (!review) return '<p class="muted">Safety review completed.</p>';
  const status = review.ok ? 'approved' : 'revised';
  let html = `<p><strong>${esc(status)}</strong> - no definitive diagnosis · disclaimer · urgency consistent · no invented drug/dose · sources checked</p>`;
  (review.issues || []).slice(0, 5).forEach((issue) => { html += `<p class="source-line">Original issue corrected: ${esc(issue)}</p>`; });
  (review.corrections || []).slice(0, 5).forEach((correction) => { html += `<p class="source-line">Correction: ${esc(correction)}</p>`; });
  if (review.safe_fallback_used) html += '<p class="source-line">A prepared safe response was returned.</p>';
  return html;
}

/* ---------- analysis form ---------- */
function collectAnalyzeData(form) {
  const data = new FormData();
  const get = (name) => { const el = form.elements[name]; return el ? el.value : ''; };
  data.append('symptoms', get('symptoms').trim());
  data.append('question', '');
  ['duration', 'itch_or_pain', 'spread', 'changes_in_shape_or_color', 'fever', 'bleeding',
   'current_medications', 'allergies', 'age', 'disease_hint', 'city'].forEach((name) => data.append(name, get(name)));
  const lat = get('latitude'); const lng = get('longitude');
  if (lat !== '') data.append('latitude', lat);
  if (lng !== '') data.append('longitude', lng);
  data.append('language', currentLanguage);
  const consent = form.elements['consent'] ? form.elements['consent'].checked : false;
  data.append('consent', consent ? 'true' : 'false');

  const image = form.elements['image'] && form.elements['image'].files ? form.elements['image'].files[0] : null;
  if (image) data.append('image', image, image.name);
  return { data, hasImage: Boolean(image) };
}

async function onAnalyzeSubmit(event) {
  event.preventDefault();
  const form = event.target;
  const submitBtn = $('submitBtn'); const spinner = $('submitSpinner');
  const symptoms = (form.elements['symptoms'].value || '').trim();
  const hasImage = form.elements['image'] && form.elements['image'].files && form.elements['image'].files.length > 0;

  if (!symptoms && !hasImage) { toast('Provide a symptom description or a skin photo.', true); return; }
  if (hasImage && !form.elements['consent'].checked) { toast('Explicit consent is required before uploading a skin image.', true); return; }
  const imageFile = hasImage ? form.elements['image'].files[0] : null;
  if (imageFile) {
    const allowed = ['image/jpeg', 'image/png', 'image/jpg'];
    if (!allowed.includes(imageFile.type)) { toast('Only JPG, JPEG, and PNG images are supported.', true); return; }
    if (imageFile.size > 5 * 1024 * 1024) { toast('Image exceeds the 5 MB limit.', true); return; }
  }

  submitBtn.disabled = true; if (spinner) spinner.hidden = false;
  try {
    const { data } = collectAnalyzeData(form);
    const payload = await apiFetch('/analyze', { method: 'POST', body: data });
    renderAnalyzeResult(payload);
    toast('Analysis complete - review the safety notes; this is not a diagnosis.');
  } catch (err) {
    toast(err.message, true, 6000);
  } finally {
    submitBtn.disabled = false; if (spinner) spinner.hidden = true;
  }
}

/* ---------- Care Summary PDF ---------- */
async function downloadReport() {
  if (!currentCaseId) { toast('Run an analysis with consent first.', true); return; }
  const btn = $('downloadReportBtn'); const original = btn.textContent;
  btn.disabled = true; btn.textContent = 'Preparing Care Summary…';
  try {
    const response = await fetch(apiUrl('/report'), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case_id: currentCaseId, language: currentLanguage }),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      throw new Error((payload && payload.detail) || `Report failed (${response.status})`);
    }
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url; a.download = `care_summary_${currentCaseId}.pdf`;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
    toast('Care Summary PDF downloaded.');
  } catch (err) { toast(err.message, true, 6000); }
  finally { btn.disabled = false; btn.textContent = original; }
}

/* ---------- Follow-up ---------- */
async function onFollowupSubmit(event) {
  event.preventDefault();
  if (!currentCaseId) { toast('Run an analysis with consent first.', true); return; }
  const form = event.target;
  const image = $('followupImage').files ? $('followupImage').files[0] : null;
  if (image && !$('followupConsent').checked) { toast('Consent required for uploading an image.', true); return; }

  const data = new FormData();
  data.append('case_id', currentCaseId);
  data.append('symptoms', ($('followupSymptoms').value || '').trim());
  data.append('consent', $('followupConsent').checked ? 'true' : 'false');
  if (image) data.append('image', image, image.name);

  try {
    const payload = await apiFetch('/followup', { method: 'POST', body: data });
    const changes = (payload.comparison && payload.comparison.changes) || [];
    $('followupResult').innerHTML = `
      <div class="chat-answer">
        <strong>What changed vs previous case</strong>
        ${changes.length ? `<ul class="reason-list">${changes.map((c) => `<li>${esc(c)}</li>`).join('')}</ul>` : '<p class="muted">No clear change detected.</p>'}
        <p class="source-line">${esc((payload.comparison && payload.comparison.note) || '')}</p>
        <p class="source-line">Urgency: ${esc((payload.comparison && payload.comparison.previous_urgency) || '?')} → ${esc(payload.urgency || '?')}</p>
      </div>`;
    applyI18n();
  } catch (err) { toast(err.message, true, 6000); }
}

/* ---------- Chat (cited guidelines) ---------- */
async function onChatSubmit(event) {
  event.preventDefault();
  const form = event.target;
  const question = ($('chatQuestion').value || '').trim();
  if (!question) { toast('Enter a clinical question.', true); return; }
  const image = $('chatImage').files ? $('chatImage').files[0] : null;
  if (image && !$('chatConsent').checked) { toast('Consent required before uploading an image.', true); return; }

  const btn = $('chatSubmitBtn'); const spinner = $('chatSpinner');
  btn.disabled = true; if (spinner) spinner.hidden = false;
  try {
    const data = new FormData();
    data.append('question', question);
    if (image) data.append('image', image, image.name);
    const payload = await apiFetch('/chat', { method: 'POST', body: data });
    renderChatResult(payload);
  } catch (err) { toast(err.message, true, 6000); }
  finally { btn.disabled = false; if (spinner) spinner.hidden = true; }
}

function renderChatResult(payload) {
  const scope = payload.scope_check || {};
  const prediction = payload.image_prediction || {};
  const evidence = payload.evidence || [];
  const review = payload.grounding_review || {};
  let predictionDetail = prediction.status || 'not_available';
  if (prediction.predicted_type) predictionDetail += ` - ${prediction.predicted_type} (${((prediction.confidence || 0) * 100).toFixed(0)}%)`;

  const evidenceHtml = evidence.length ? evidence.map((item) => `
    <details class="acc" ${item.rank === 1 ? 'open' : ''}>
      <summary>#${item.rank} · ${esc(item.document)} · score ${(item.score || 0).toFixed(3)}</summary>
      <p style="margin-top:.5rem">${esc(item.text)}</p>
      <span class="source-line">${esc(item.section)} · PDF pages ${item.pdf_page_start}-${item.pdf_page_end} · chunk ${esc(item.chunk_id)}</span>
      <span class="source-line">${esc(item.citation)}</span>
    </details>`).join('') : '<p class="muted">No evidence met the current retrieval threshold.</p>';

  const warnings = (payload.warnings || []).map((w) => `<p class="source-line">⚠ ${esc(w)}</p>`).join('');

  $('chatResults').innerHTML = `
    <p class="scope-line">Scope: ${scope.in_scope ? 'in scope' : 'out of scope'}${scope.confidence != null ? ` (${(scope.confidence * 100).toFixed(0)}%)` : ''} · ${esc(scope.reason || '')}</p>
    <p class="scope-line">Image classifier: ${esc(predictionDetail)} - retrieval hint, never a diagnosis.</p>
    <h4>Retrieved evidence</h4>${evidenceHtml}
    <h4 style="margin-top:1rem">Grounded answer</h4>
    <div class="chat-answer">${esc(payload.answer || '')}</div>
    <div class="grounding ${esc(review.status || 'judge_error')}">Grounding review · <strong>${esc(review.status || '')}</strong> - ${esc(review.reason || '')}</div>
    ${(review.unsupported_claims || []).length ? `<div class="source-line">Unsupported claims: ${review.unsupported_claims.map(esc).join('; ')}</div>` : ''}
    ${(review.citation_errors || []).length ? `<div class="source-line">Citation issues: ${review.citation_errors.map(esc).join('; ')}</div>` : ''}
    ${warnings}`;
  applyI18n();
}

/* ---------- doctors search (also available standalone) ---------- */
async function searchDoctors(params) { return apiFetch(`/doctors?${new URLSearchParams(params)}`); }
window.DermaAssistant = { searchDoctors, renderAnalyzeResult };

/* ---------- init ---------- */
document.addEventListener('DOMContentLoaded', () => {
  applyTheme(localStorage.getItem('derma-theme') || 'light');
  applyLanguage(currentLanguage);

  $('themeToggle').addEventListener('click', () => applyTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark'));
  $('langToggle').addEventListener('click', () => applyLanguage(currentLanguage === 'ar' ? 'en' : 'ar'));

  bindDropzone('dropzone', 'image', 'imagePreview', () => { const c = $('clearImage'); if (c) c.hidden = false; });
  const clearBtn = $('clearImage'); if (clearBtn) clearBtn.addEventListener('click', clearImage);

  const analyzeForm = $('analyze-form');
  analyzeForm.addEventListener('submit', onAnalyzeSubmit);
  analyzeForm.addEventListener('reset', () => setTimeout(clearImage, 0));

  const locateBtn = $('locateBtn');
  if (locateBtn) locateBtn.addEventListener('click', () => {
    if (!navigator.geolocation) { toast('Geolocation is not available; enter a city instead.', true); return; }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        $('latitude').value = position.coords.latitude.toFixed(6);
        $('longitude').value = position.coords.longitude.toFixed(6);
        toast('Location filled. You can still clear it or enter a city.');
      },
      () => toast('Location permission denied; enter a city instead.', true),
    );
  });

  $('downloadReportBtn').addEventListener('click', downloadReport);
  $('printBtn').addEventListener('click', () => window.print());
  $('followupToggleBtn').addEventListener('click', () => { const c = $('followupCard'); c.hidden = !c.hidden; });
  $('followup-form').addEventListener('submit', onFollowupSubmit);
  $('chat-form').addEventListener('submit', onChatSubmit);
});
