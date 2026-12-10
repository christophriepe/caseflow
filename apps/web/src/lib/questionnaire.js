// Generic FHIR R4 Questionnaire helpers: indexing, enableWhen, QuestionnaireResponse build/parse.
// Answers are kept as a map: linkId -> array of FHIR answer objects, e.g. [{ valueBoolean: true }].

import { i18n } from './i18n.js';

const SD = 'http://hl7.org/fhir/StructureDefinition/';
export const EXT = {
  unit: SD + 'questionnaire-unit',
  min: SD + 'minValue',
  max: SD + 'maxValue',
  itemControl: SD + 'questionnaire-itemControl',
  sliderStep: SD + 'questionnaire-sliderStepValue',
  optionExclusive: SD + 'questionnaire-optionExclusive',
  observationExtract: 'http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-observationExtract',
  templateExtract: 'http://hl7.org/fhir/uv/sdc/StructureDefinition/sdc-questionnaire-templateExtract',
};

export function extValue(item, url) {
  const e = (item.extension || []).find((x) => x.url === url);
  if (!e) return undefined;
  const k = Object.keys(e).find((x) => x.startsWith('value'));
  return e[k];
}

// The contained resource templates an item is extracted with (SDC template-based extraction).
export function extractTemplates(q, item) {
  return (item.extension || [])
    .filter((e) => e.url === EXT.templateExtract)
    .map((e) => (e.extension || []).find((s) => s.url === 'template')?.valueReference?.reference)
    .map((ref) => (q.contained || []).find((r) => `#${r.id}` === ref))
    .filter(Boolean);
}

// ---------- translations ----------
// Forms carry their own translations with the FHIR translation extension on item._text,
// Questionnaire._title and Coding._display. The form's base language is Questionnaire.language.
const TRANSLATION = 'http://hl7.org/fhir/StructureDefinition/translation';
let baseLang = 'de';
let currentForm = null; // for answer options from contained ValueSets in displayAnswer
export function setFormLanguage(q) { baseLang = (q.language || 'de').slice(0, 2); currentForm = q; }

function translated(base, primitiveExt, lang = i18n.lang) {
  if (!primitiveExt || lang === baseLang) return base;
  const tr = (primitiveExt.extension || []).find((e) => e.url === TRANSLATION &&
    e.extension?.some((x) => x.url === 'lang' && x.valueCode?.slice(0, 2) === lang));
  return tr?.extension.find((x) => x.url === 'content')?.valueString || base;
}
export const itemText = (item) => translated(item.text, item._text);
export const formTitle = (q) => translated(q.title, q._title);
export const codingDisplay = (c) => translated(c.display || c.code, c._display);
// Coding for storing in answers: without the translation extensions
export const plainCoding = (c) => ({ system: c.system, code: c.code, display: c.display });

// The answer options of a choice item: its answerOption, or the concepts of a ValueSet contained in
// the form (answerValueSet "#id"). A concept becomes a Coding like an answerOption's: display in the
// form's base language (from its designations), the other languages as translations.
export function answerOptions(item, q) {
  if (item.answerOption?.length) return item.answerOption;
  const ref = item.answerValueSet;
  if (!ref?.startsWith('#')) return [];
  const vs = (q?.contained || []).find((r) => r.resourceType === 'ValueSet' && r.id === ref.slice(1));
  if (!vs) return [];
  const base = (q.language || 'de').slice(0, 2);
  return (vs?.compose?.include || []).flatMap((inc) => (inc.concept || []).map((c) => {
    // concept.display has no language of its own; terminologies such as SNOMED CT use English
    const texts = { en: c.display, ...Object.fromEntries((c.designation || [])
      .filter((d) => d.language && d.value).map((d) => [d.language.slice(0, 2), d.value])) };
    const others = Object.entries(texts).filter(([l, v]) => l !== base && v);
    return { valueCoding: {
      system: inc.system, code: c.code, display: texts[base] || c.display || c.code,
      ...(others.length && { _display: { extension: others.map(([l, v]) => ({ url: TRANSLATION,
        extension: [{ url: 'lang', valueCode: l }, { url: 'content', valueString: v }] })) } }),
    } };
  }));
}

export const itemControl = (item) => extValue(item, EXT.itemControl)?.coding?.[0]?.code;
export const unitOf = (item) => extValue(item, EXT.unit);

export function walkItems(items, fn, parent = null) {
  for (const it of items || []) {
    fn(it, parent);
    walkItems(it.item, fn, it);
  }
}

export function indexQuestionnaire(q) {
  const byId = new Map();
  const parentOf = new Map();
  walkItems(q.item, (it, p) => { byId.set(it.linkId, it); parentOf.set(it.linkId, p); });
  return { byId, parentOf };
}

// The value key of an answer or enableWhen ("valueBoolean", "answerCoding", ...)
function fhirValue(obj, prefix) {
  const k = Object.keys(obj).find((x) => x.startsWith(prefix) && x !== 'answer' && x !== 'item');
  return k ? { type: k.slice(prefix.length), v: obj[k] } : null;
}

export function sameValue(a, b) {
  if (a == null || b == null) return false;
  if (typeof a === 'object') return a.code === b.code && (a.system || '') === (b.system || '');
  return a === b;
}

function conditionHolds(cond, answers) {
  const given = answers[cond.question] || [];
  if (cond.operator === 'exists') return (given.length > 0) === cond.answerBoolean;
  // No answer: "!=" holds (FHIR R4 spec, and what the backend validates), every other operator fails.
  if (!given.length) return cond.operator === '!=';
  const exp = fhirValue(cond, 'answer');
  const vals = given.map((a) => fhirValue(a, 'value')?.v);
  switch (cond.operator) {
    case '=': return vals.some((v) => sameValue(v, exp.v));
    case '!=': return !vals.some((v) => sameValue(v, exp.v));
    case '>': return vals.some((v) => v > exp.v);
    case '<': return vals.some((v) => v < exp.v);
    case '>=': return vals.some((v) => v >= exp.v);
    case '<=': return vals.some((v) => v <= exp.v);
    default: return true;
  }
}

// An item is enabled if its own enableWhen holds and all its ancestors are enabled.
export function isEnabled(item, answers, index) {
  for (let it = item; it; it = index.parentOf.get(it.linkId)) {
    const conds = it.enableWhen;
    if (!conds?.length) continue;
    const res = conds.map((c) => conditionHolds(c, answers));
    const ok = it.enableBehavior === 'any' ? res.some(Boolean) : res.every(Boolean);
    if (!ok) return false;
  }
  return true;
}

export function canonical(q) { return `${q.url}|${q.version}`; }

// "YYYY-MM-DDTHH:MM" (datetime-local input, local time) -> FHIR dateTime with seconds and offset
export function localToFhirDateTime(local) {
  const d = new Date(local);
  const off = -d.getTimezoneOffset();
  const pad = (n) => String(Math.trunc(Math.abs(n))).padStart(2, '0');
  return `${local.slice(0, 16)}:00${off >= 0 ? '+' : '-'}${pad(off / 60)}:${pad(off % 60)}`;
}

// FHIR dateTime -> "YYYY-MM-DDTHH:MM" in local time for a datetime-local input ('' if none)
export function fhirDateTimeToLocal(v) {
  if (!v) return '';
  if (!v.includes('T')) return `${v.slice(0, 10)}T00:00`; // date only
  const d = new Date(v);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Item types with exactly one answer value type. Answers of another type (e.g. text typed into a
// dateTime field by an older app version) are not sent, because the backend rejects them.
const VALUE_KEY = {
  boolean: 'valueBoolean', integer: 'valueInteger', decimal: 'valueDecimal', date: 'valueDate',
  dateTime: 'valueDateTime', time: 'valueTime', string: 'valueString', text: 'valueString',
};
const fitsType = (it) => (a) => !VALUE_KEY[it.type] || VALUE_KEY[it.type] in a;

// Answers -> QuestionnaireResponse.item. Disabled items and empty groups are left out (SDC behaviour);
// the draft itself keeps them, so toggling a question back on does not lose input.
export function buildItems(items, answers, index) {
  const out = [];
  for (const it of items || []) {
    if (it.type === 'display' || !isEnabled(it, answers, index)) continue;
    if (it.type === 'group') {
      const children = buildItems(it.item, answers, index);
      if (children.length) out.push({ linkId: it.linkId, text: it.text, item: children });
      continue;
    }
    const ans = (answers[it.linkId] || []).filter(fitsType(it));
    if (!ans.length) continue;
    // FHIR R4: child items of a question go under answer.item, never next to answer (qrs-1)
    const nested = buildItems(it.item, answers, index);
    out.push({ linkId: it.linkId, text: it.text, answer: nested.length ? ans.map((a) => ({ ...a, item: nested })) : ans });
  }
  return out;
}

export function buildResponse(q, answers, { id, status = 'in-progress', authored, author }) {
  const index = indexQuestionnaire(q);
  return {
    resourceType: 'QuestionnaireResponse',
    id,
    questionnaire: canonical(q),
    status,
    authored: new Date(authored).toISOString(),
    author: author ? { identifier: { value: author.id }, display: author.name } : undefined,
    item: buildItems(q.item, answers, index),
  };
}

export function answersFromResponse(qr) {
  const answers = {};
  const walk = (items) => (items || []).forEach((it) => {
    if (it.answer?.length) {
      answers[it.linkId] = it.answer.map(({ item, ...a }) => a);
      it.answer.forEach((a) => walk(a.item));
    }
    walk(it.item);
  });
  walk(qr.item);
  return answers;
}

// Human-readable answer, used in summaries.
// base = true: always in the form's own language (used for the free-text report that goes into the HIS)
export function displayAnswer(a, item, { base = false } = {}) {
  const v = fhirValue(a, 'value');
  if (!v) return '';
  const unit = item && unitOf(item)?.display;
  const de = base || i18n.lang === 'de';
  switch (v.type) {
    case 'Boolean': return v.v ? (de ? 'ja' : 'yes') : (de ? 'nein' : 'no');
    case 'Coding': {
      if (base) return v.v.display || v.v.code;
      const opt = answerOptions(item || {}, currentForm).find((o) => o.valueCoding && sameValue(o.valueCoding, v.v));
      return opt ? codingDisplay(opt.valueCoding) : v.v.display || v.v.code;
    }
    case 'Date': return new Date(v.v).toLocaleDateString(de ? 'de-DE' : 'en-GB');
    case 'DateTime': return v.v.includes('T')
      ? new Date(v.v).toLocaleString(de ? 'de-DE' : 'en-GB', { dateStyle: 'short', timeStyle: 'short' })
      : new Date(v.v).toLocaleDateString(de ? 'de-DE' : 'en-GB');
    case 'Time': return v.v.slice(0, 5);
    case 'Integer':
    case 'Decimal': return `${de ? String(v.v).replace('.', ',') : v.v}${unit ? ' ' + unit : ''}`;
    default: return String(v.v);
  }
}

// Short identifying summary for case lists. Uses item.definition (Patient.*) so it works for any form.
export function caseSummary(q, answers) {
  const index = indexQuestionnaire(q);
  const byDef = (suffix) => {
    for (const it of index.byId.values()) if (it.definition?.endsWith(suffix)) return answers[it.linkId]?.[0];
    return undefined;
  };
  const given = byDef('Patient.name.given')?.valueString || '';
  const family = byDef('Patient.name.family')?.valueString || '';
  const birth = byDef('Patient.birthDate')?.valueDate;
  const sex = byDef('Patient.gender')?.valueCoding?.code;
  const age = birth ? Math.floor((Date.now() - new Date(birth)) / 31557600000) : null;
  const first = (ids) => ids.map((id) => answers[id]?.[0]).find(Boolean);
  const complaint = first(['chief-complaint', 'course-summary']);
  const room = first(['location-room'])?.valueString;
  const stretcher = first(['location-stretcher'])?.valueString;
  return {
    name: [family, given].filter(Boolean).join(', '),
    sex: sex || null, // administrative-gender code
    age,
    complaint: complaint ? displayAnswer(complaint, index.byId.get('chief-complaint')) : '',
    room: room || null,
    stretcher: stretcher || null,
  };
}

// Progress per top-level group (answered / answerable questions)
export function progress(group, answers, index) {
  let total = 0, done = 0;
  walkItems(group.item, (it) => {
    if (it.type === 'group' || it.type === 'display' || !isEnabled(it, answers, index)) return;
    total++;
    if (answers[it.linkId]?.length) done++;
  });
  return { total, done };
}
