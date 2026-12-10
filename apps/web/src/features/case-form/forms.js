// Questionnaires (form definitions). With the backend they come from GET /api/questionnaires:
// every form and every version the server validates against, so "New case" offers whatever the
// backend has, and a stored case opens in exactly the form version it was filled in with.
//
// Forms hold no patient data, so the last list from the server is kept in localStorage: a new case
// can still be started on the phone without a connection.
// Without the backend (mock), forms are read from the files in CONFIG.localForms, or from
// window.PN_FORMS in the single-file demo build.

import { CONFIG } from '../../config.js';
import { api } from '../../api/client.js';

const STORAGE_KEY = 'caseflow.questionnaires';
let all = null; // every loaded Questionnaire, all versions

const canonicalOf = (q) => `${q.url}|${q.version}`;

function readStored() {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY)) || null; } catch { return null; }
}
function writeStored(list) {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(list)); } catch { /* storage full or blocked: not needed to work */ }
}

async function fromLocalFiles() {
  if (window.PN_FORMS) return Object.values(window.PN_FORMS);
  const list = await Promise.all(CONFIG.localForms.map(async (path) => {
    const res = await fetch(path).catch(() => null);
    return res?.ok ? res.json() : null;
  }));
  return list.filter(Boolean);
}

async function loadAll({ refresh = false } = {}) {
  if (all && !refresh) return all;
  if (!CONFIG.apiBase) return (all = await fromLocalFiles());
  try {
    all = await api.listQuestionnaires();
    writeStored(all);
  } catch (e) {
    all = all || readStored(); // offline: last list from the server
    if (!all) throw e;
  }
  return all;
}

// Compare FHIR-style versions ("0.2.0" > "0.10" is false): numeric parts first, then text.
function newer(a, b) {
  const pa = String(a.version).split('.'), pb = String(b.version).split('.');
  for (let i = 0; i < Math.max(pa.length, pb.length); i++) {
    const x = pa[i] ?? '', y = pb[i] ?? '';
    const d = /^\d+$/.test(x) && /^\d+$/.test(y) ? +x - +y : x.localeCompare(y);
    if (d) return d > 0;
  }
  return false;
}

// The newest version of each form
function latest(list) {
  const byUrl = new Map();
  for (const q of list) if (!byUrl.has(q.url) || newer(q, byUrl.get(q.url))) byUrl.set(q.url, q);
  return [...byUrl.values()];
}

// ref: a Questionnaire.id ("ed-surgery", newest version) or a canonical ("<url>|<version>", exact).
export async function loadForm(ref) {
  const find = (list) => (ref.includes('|')
    ? list.find((q) => canonicalOf(q) === ref)
    : latest(list).find((q) => q.id === ref));
  let q = find(await loadAll());
  if (!q && CONFIG.apiBase) q = find(await loadAll({ refresh: true })); // added on the server since
  if (!q) throw new Error(`Unknown form ${ref}`);
  return q;
}

// The form a QuestionnaireResponse was filled in with ("url|version")
export async function formForCanonical(canonicalRef) {
  return { questionnaire: await loadForm(canonicalRef) };
}

// Forms offered in "New case": newest version of each, the main template first.
export async function availableForms() {
  const list = latest(await loadAll({ refresh: true }));
  return list
    .map((q) => ({ id: q.id, canonical: canonicalOf(q), questionnaire: q, main: q.id === CONFIG.mainForm }))
    .sort((a, b) => (b.main - a.main) || String(a.questionnaire.title).localeCompare(String(b.questionnaire.title)));
}
