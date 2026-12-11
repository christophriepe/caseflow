// Generic FHIR R4 Questionnaire helpers: indexing, enableWhen, QuestionnaireResponse build/parse.
// Answers are kept as a map: answer key -> array of FHIR answer objects, e.g. [{ valueBoolean: true }].
// The answer key is the linkId, except inside repeating groups: an answer in entry i of a repeating
// group is stored under "linkId~i", in entry j of a repeating group inside that one under
// "linkId~i~j". That suffix ("~i~j", "" outside repeating groups) is called `sfx` below.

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

export const isRepeatingGroup = (it) => it?.type === 'group' && !!it.repeats;

// byId, parentOf, and for repeating groups: repeatDepth (linkId -> number of repeating groups around
// the item, i.e. the number of entry numbers in its answer key) and inside (linkId of a repeating
// group -> linkIds of all items in it).
export function indexQuestionnaire(q) {
  const byId = new Map();
  const parentOf = new Map();
  const repeatDepth = new Map();
  const inside = new Map();
  walkItems(q.item, (it, p) => {
    byId.set(it.linkId, it);
    parentOf.set(it.linkId, p);
    repeatDepth.set(it.linkId, p ? repeatDepth.get(p.linkId) + (isRepeatingGroup(p) ? 1 : 0) : 0);
    if (isRepeatingGroup(it)) {
      const ids = new Set();
      walkItems(it.item, (c) => ids.add(c.linkId));
      inside.set(it.linkId, ids);
    }
  });
  return { byId, parentOf, repeatDepth, inside };
}

// ---------- answer keys of repeating groups ----------

const sfxParts = (sfx) => (sfx ? sfx.split('~').slice(1) : []);
const splitKey = (key) => { const [linkId, ...parts] = key.split('~'); return { linkId, parts }; };

// The answer key of a question, as seen from an item in the entry `sfx`: the question keeps as many
// entry numbers as it has repeating groups around it. So enableWhen inside an entry refers to the
// question in the same entry, and a question outside the group to its single answer.
function keyFrom(linkId, sfx, index) {
  const d = index.repeatDepth.get(linkId) ?? 0;
  return linkId + sfxParts(sfx).slice(0, d).map((i) => `~${i}`).join('');
}

// The entry number of an answer key in the repeating group `group` with suffix `sfx`, or -1 if the
// key is not inside that group.
function entryOf(key, group, sfx, index) {
  const { linkId, parts } = splitKey(key);
  const base = sfxParts(sfx);
  if (!index.inside.get(group.linkId)?.has(linkId) || parts.length <= base.length) return -1;
  if (base.some((p, i) => parts[i] !== p)) return -1;
  return Number(parts[base.length]);
}

// Number of entries of a repeating group with answers in them (at least 1: an empty entry is shown).
export function entryCount(group, answers, index, sfx = '') {
  let n = 1;
  for (const key of Object.keys(answers)) n = Math.max(n, entryOf(key, group, sfx, index) + 1);
  return n;
}

export function entryHasAnswers(answers, group, index, sfx, i) {
  return Object.keys(answers).some((key) => entryOf(key, group, sfx, index) === i && answers[key]?.length);
}

// Deletes entry i of a repeating group; the entries after it move up by one.
export function removeEntry(answers, group, index, sfx, i) {
  const depth = sfxParts(sfx).length;
  const moved = [];
  for (const key of Object.keys(answers)) {
    const j = entryOf(key, group, sfx, index);
    if (j < i) continue;
    if (j > i) {
      const { linkId, parts } = splitKey(key);
      parts[depth] = String(j - 1);
      moved.push([[linkId, ...parts].join('~'), answers[key]]);
    }
    delete answers[key];
  }
  for (const [key, v] of moved) answers[key] = v;
}

// Drafts saved before repeating groups were supported store answers inside a repeating group under the
// plain linkId. They become entry 1 (suffix "~0"). Changes `answers` in place; running it again
// changes nothing.
export function migrateAnswers(answers, index) {
  for (const key of Object.keys(answers)) {
    const d = index.repeatDepth.get(key) ?? 0;
    if (!d || key.includes('~')) continue;
    const to = key + '~0'.repeat(d);
    if (!(to in answers)) answers[to] = answers[key];
    delete answers[key];
  }
  return answers;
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

const checking = new Set(); // questions whose enableWhen is being evaluated (guards against cycles)

function conditionHolds(cond, answers, index, sfx) {
  // The answer of a disabled question counts as not given (as in the backend): the draft keeps it, so
  // switching the question back on does not lose input, but it must not enable further questions.
  const question = index.byId.get(cond.question);
  const key = keyFrom(cond.question, sfx, index);
  let on = true;
  if (question && !checking.has(key)) {
    checking.add(key);
    try { on = isEnabled(question, answers, index, sfx); } finally { checking.delete(key); }
  }
  const given = on ? answers[key] || [] : [];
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
// sfx: the entry the item is in, if it is inside a repeating group.
export function isEnabled(item, answers, index, sfx = '') {
  for (let it = item; it; it = index.parentOf.get(it.linkId)) {
    const conds = it.enableWhen;
    if (!conds?.length) continue;
    const res = conds.map((c) => conditionHolds(c, answers, index, sfx));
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
// A repeating group appears once per entry, each time with the same linkId; empty entries are left out.
export function buildItems(items, answers, index, sfx = '') {
  const out = [];
  for (const it of items || []) {
    if (it.type === 'display' || !isEnabled(it, answers, index, sfx)) continue;
    if (it.type === 'group') {
      const entries = isRepeatingGroup(it)
        ? Array.from({ length: entryCount(it, answers, index, sfx) }, (_, i) => `${sfx}~${i}`) : [sfx];
      for (const e of entries) {
        const children = buildItems(it.item, answers, index, e);
        if (children.length) out.push({ linkId: it.linkId, text: it.text, item: children });
      }
      continue;
    }
    const ans = (answers[it.linkId + sfx] || []).filter(fitsType(it));
    if (!ans.length) continue;
    // FHIR R4: child items of a question go under answer.item, never next to answer (qrs-1)
    const nested = buildItems(it.item, answers, index, sfx);
    out.push({ linkId: it.linkId, text: it.text, answer: nested.length ? ans.map((a) => ({ ...a, item: nested })) : ans });
  }
  return out;
}

export function buildResponse(q, answers, { id, status = 'in-progress', authored, author }) {
  const index = indexQuestionnaire(q);
  migrateAnswers(answers, index);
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

// QuestionnaireResponse -> answers. The entries of a repeating group (items with the same linkId)
// become "~0", "~1", …, so every entry is kept (q is needed to know which groups repeat).
export function answersFromResponse(qr, q) {
  const index = q && indexQuestionnaire(q);
  const answers = {};
  const walk = (items, sfx) => {
    const seen = new Map(); // linkId of a repeating group -> entries so far at this level
    for (const it of items || []) {
      if (isRepeatingGroup(index?.byId.get(it.linkId))) {
        const i = seen.get(it.linkId) ?? 0;
        seen.set(it.linkId, i + 1);
        walk(it.item, `${sfx}~${i}`);
        continue;
      }
      if (it.answer?.length) {
        answers[it.linkId + sfx] = it.answer.map(({ item, ...a }) => a);
        it.answer.forEach((a) => walk(a.item, sfx));
      }
      walk(it.item, sfx);
    }
  };
  walk(qr.item, '');
  return answers;
}

// Calls fn(item, key, sfx) for every enabled question, once per entry of a repeating group.
function eachEnabledQuestion(items, answers, index, fn, sfx = '') {
  for (const it of items || []) {
    if (it.type === 'display' || !isEnabled(it, answers, index, sfx)) continue;
    if (isRepeatingGroup(it)) {
      for (let i = 0; i < entryCount(it, answers, index, sfx); i++) eachEnabledQuestion(it.item, answers, index, fn, `${sfx}~${i}`);
      continue;
    }
    if (it.type !== 'group') fn(it, it.linkId + sfx, sfx);
    eachEnabledQuestion(it.item, answers, index, fn, sfx);
  }
}

// Required questions without an answer, by the backend's rule (app/validation.py): a required item
// counts only where its group is present, i.e. has at least one answer (in that entry). So an
// allergy entry with only a reaction lacks its substance, an empty entry lacks nothing.
// Returns [{ item, sfx }].
export function missingRequired(q, answers, index = indexQuestionnaire(q)) {
  const out = [];
  const present = (items, sfx) => { let any = false; eachEnabledQuestion(items, answers, index, (it, key) => { any ||= !!answers[key]?.length; }, sfx); return any; };
  const walk = (items, sfx) => {
    for (const it of items || []) {
      if (it.type === 'display' || !isEnabled(it, answers, index, sfx)) continue;
      if (it.type === 'group') {
        const entries = isRepeatingGroup(it)
          ? Array.from({ length: entryCount(it, answers, index, sfx) }, (_, i) => `${sfx}~${i}`) : [sfx];
        for (const e of entries) if (present(it.item, e)) walk(it.item, e);
        continue;
      }
      if (!answers[it.linkId + sfx]?.length) { if (it.required) out.push({ item: it, sfx }); continue; }
      walk(it.item, sfx); // nested questions count only below an answer
    }
  };
  walk(q.item, '');
  return out;
}

// The text of an item for messages, with its entry: "Auslöser (Allergie 2)".
export function itemLabel(item, sfx, index) {
  const parts = sfxParts(sfx);
  if (!parts.length) return itemText(item);
  let g = index.parentOf.get(item.linkId);
  while (g && !isRepeatingGroup(g)) g = index.parentOf.get(g.linkId);
  return g ? `${itemText(item)} (${itemText(g)} ${Number(parts[parts.length - 1]) + 1})` : itemText(item);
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

// Progress per top-level group (answered / answerable questions; each entry of a repeating group counts)
export function progress(group, answers, index) {
  let total = 0, done = 0;
  eachEnabledQuestion(group.item, answers, index, (it, key) => {
    total++;
    if (answers[key]?.length) done++;
  });
  return { total, done };
}
