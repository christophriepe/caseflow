// Questionnaires (form definitions), from GET /api/questionnaires: every form and every version the
// backend loaded from packages/form-definitions/questionnaires. "New case" offers the newest version
// of each; a stored case opens in exactly the form version it was filled in with.
//
// Forms hold no patient data, so the last list from the server is kept in localStorage: a new case
// can still be started on the phone without a connection.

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

async function loadAll({ refresh = false } = {}) {
  if (all && !refresh) return all;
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
  if (!q) q = find(await loadAll({ refresh: true })); // added on the server since
  if (!q) throw new Error(`Unknown form ${ref}`);
  return q;
}

// The form a QuestionnaireResponse was filled in with ("url|version")
export async function formForCanonical(canonicalRef) {
  return { questionnaire: await loadForm(canonicalRef) };
}

// Forms offered in "New case": the newest version of each form on the server, by title.
export async function availableForms() {
  return latest(await loadAll({ refresh: true }))
    .map((q) => ({ id: q.id, canonical: canonicalOf(q), questionnaire: q }))
    .sort((a, b) => String(a.questionnaire.title).localeCompare(String(b.questionnaire.title)));
}
