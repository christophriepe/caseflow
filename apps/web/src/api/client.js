// API client. Speaks FHIR over REST to the FastAPI backend (apps/backend, see its README → API),
// with the login from auth/session.js as HTTP Basic auth.
// Case ids are random UUIDs, never patient data, so URLs stay free of patient data.
//
// What the backend does not have yet is handled here:
// - Workflow status ("transferred to HIS"): kept on the case itself, in meta.tag and an extension,
//   which the backend stores as sent. Marking a case as transferred is a GET + PUT.
// - Free text (/text) answers 501 until the backend implements it.

import { CONFIG } from '../config.js';
import { session } from '../auth/session.js';

export class OfflineError extends Error {}
// The backend answered, but cannot do this yet (501).
export class NotAvailableError extends Error {}
// The backend rejected the login (401): sign in again.
export class AuthError extends Error {}

export const STATUS_SYSTEM = 'https://caseflow.example/CodeSystem/case-status';
export const TRANSFER_EXT = 'https://caseflow.example/StructureDefinition/his-transferred';

const FHIR_JSON = 'application/fhir+json';

// FHIR OperationOutcome → one readable message (the backend lists every problem as an issue).
function outcomeMessage(body, fallback) {
  const issues = body?.resourceType === 'OperationOutcome' ? body.issue || [] : [];
  const msgs = issues.map((i) => i.diagnostics || i.details?.text).filter(Boolean);
  if (!msgs.length) return fallback;
  return msgs.length > 3 ? `${msgs.slice(0, 3).join(' · ')} (+${msgs.length - 3})` : msgs.join(' · ');
}

async function call(method, path, body) {
  if (!session.authorization) throw new AuthError('Not signed in');
  let res;
  try {
    res = await fetch(CONFIG.apiBase + path, {
      method,
      headers: {
        Accept: FHIR_JSON,
        Authorization: session.authorization,
        // Tells the backend not to answer 401 with a challenge, so the browser shows no login popup.
        'X-Requested-With': 'XMLHttpRequest',
        ...(body ? { 'Content-Type': FHIR_JSON } : {}),
      },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new OfflineError('No connection');
  }
  const isJson = /json/.test(res.headers.get('content-type') || '');
  const data = res.status === 204 ? null : isJson ? await res.json() : { text: await res.text() };
  if (!res.ok) {
    const msg = outcomeMessage(data, `${res.status} ${res.statusText}`);
    if (res.status === 401) { window.dispatchEvent(new Event('caseflow:auth-required')); throw new AuthError(msg); }
    throw Object.assign(res.status === 501 ? new NotAvailableError(msg) : new Error(msg), { status: res.status, outcome: data });
  }
  return data;
}

export const caseStatus = (qr) => qr.meta?.tag?.find((t) => t.system === STATUS_SYSTEM)?.code || 'received';
export const transferredAt = (qr) => qr.extension?.find((e) => e.url === TRANSFER_EXT)?.valueDateTime;

// Normalized view of a case for lists
export function caseView(qr) {
  return {
    id: qr.id,
    qr,
    status: caseStatus(qr),
    authorId: qr.author?.identifier?.value,
    authorName: qr.author?.display,
    authored: new Date(qr.authored).getTime(),
    updated: new Date(qr.meta?.lastUpdated || qr.authored).getTime(),
    transferredAt: transferredAt(qr) ? new Date(transferredAt(qr)).getTime() : null,
  };
}

// Keep CaseFlow's bookkeeping (workflow tag, HIS-transfer marker) when a case is saved again.
// The server sets meta.versionId and meta.lastUpdated itself.
function withBookkeeping(qr, prev) {
  const tag = prev?.meta?.tag?.length ? prev.meta.tag : [{ system: STATUS_SYSTEM, code: 'received' }];
  const out = { ...qr, meta: { ...(qr.meta || {}), tag } };
  delete out.meta.versionId;
  delete out.meta.lastUpdated;
  if (prev?.extension) out.extension = prev.extension;
  if (prev?.author) out.author = prev.author; // author stays the one who created the case
  return out;
}

export const api = {
  // Every case on the server (one shared login: everyone sees all cases)
  async listCases() {
    const b = await call('GET', '/cases');
    return (b.entry || []).map((e) => caseView(e.resource));
  },
  async getCase(id) { return caseView(await call('GET', `/cases/${id}`)); },
  // prev: the case as last loaded from the server (null for a new case)
  async putCase(id, qr, prev = null) {
    if (prev === null) prev = await call('GET', `/cases/${id}`).catch((e) => (e.status === 404 ? null : Promise.reject(e)));
    return caseView(await call('PUT', `/cases/${id}`, withBookkeeping(qr, prev)));
  },
  async getText(id) { return (await call('GET', `/cases/${id}/text`)).text; },
  async markTransferred(id) {
    const qr = await call('GET', `/cases/${id}`);
    const next = {
      ...qr,
      meta: { tag: [{ system: STATUS_SYSTEM, code: 'transferred' }] },
      extension: [...(qr.extension || []).filter((e) => e.url !== TRANSFER_EXT), { url: TRANSFER_EXT, valueDateTime: new Date().toISOString() }],
    };
    return caseView(await call('PUT', `/cases/${id}`, next));
  },
  async listQuestionnaires() { return ((await call('GET', '/questionnaires')).entry || []).map((e) => e.resource); },
};
