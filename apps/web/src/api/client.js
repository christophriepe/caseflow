// API client. Speaks FHIR over REST to the FastAPI backend (apps/backend, see its README → API).
// With CONFIG.apiBase = null it talks to the in-browser mock instead (single-file demo, plain file server).
// Case ids are random UUIDs, never patient data, so URLs stay free of patient data.
//
// What the backend does not have yet is handled here, so the UI works the same against both:
// - Auth: the backend has none and returns every case. Who sees which case is filtered here.
// - Workflow status ("transferred to HIS"): kept on the case itself, in meta.tag and an extension,
//   which the backend stores as sent. Marking a case as transferred is a GET + PUT.
// - Free text (/text) answers 501 until the backend implements it.
// - Audit log: no endpoint yet.

import { CONFIG } from '../config.js';
import { session } from '../auth/session.js';
import { mockFetch, mockNet, caseStatus, transferredAt, STATUS_SYSTEM, TRANSFER_EXT } from './mock-server.js';

export class OfflineError extends Error {}
// The backend answered, but cannot do this yet (501, or no endpoint at all).
export class NotAvailableError extends Error {}

const FHIR_JSON = 'application/fhir+json';

// FHIR OperationOutcome → one readable message (the backend lists every problem as an issue).
function outcomeMessage(body, fallback) {
  const issues = body?.resourceType === 'OperationOutcome' ? body.issue || [] : [];
  const msgs = issues.map((i) => i.diagnostics || i.details?.text).filter(Boolean);
  if (!msgs.length) return fallback;
  return msgs.length > 3 ? `${msgs.slice(0, 3).join(' · ')} (+${msgs.length - 3})` : msgs.join(' · ');
}

async function call(method, path, body) {
  try {
    if (!CONFIG.apiBase) return await mockFetch(method, path, body, session.token);
    if (mockNet.offline) throw Object.assign(new TypeError('Failed to fetch'), { offline: true }); // demo bar switch
    const res = await fetch(CONFIG.apiBase + path, {
      method,
      headers: { Accept: FHIR_JSON, ...(body ? { 'Content-Type': FHIR_JSON } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    const isJson = /json/.test(res.headers.get('content-type') || '');
    const data = res.status === 204 ? null : isJson ? await res.json() : { text: await res.text() };
    if (!res.ok) {
      const msg = outcomeMessage(data, `${res.status} ${res.statusText}`);
      throw Object.assign(res.status === 501 ? new NotAvailableError(msg) : new Error(msg), { status: res.status, outcome: data });
    }
    return data;
  } catch (e) {
    if (e.offline || e instanceof TypeError) throw new OfflineError('No connection');
    throw e;
  }
}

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

// Same rule as the mock: physicians see their own cases, attendings all cases.
const visibleToUser = (qr) => session.user?.role === 'attending' || qr.author?.identifier?.value === session.user?.id;

// Keep CaseFlow's bookkeeping (workflow tag, HIS-transfer marker) when a case is saved again.
// The server sets meta.versionId and meta.lastUpdated itself.
function withBookkeeping(qr, prev, status) {
  const tag = prev?.meta?.tag?.length ? prev.meta.tag : [{ system: STATUS_SYSTEM, code: status || 'received' }];
  const out = { ...qr, meta: { ...(qr.meta || {}), tag } };
  delete out.meta.versionId;
  delete out.meta.lastUpdated;
  if (prev?.extension) out.extension = prev.extension;
  if (prev?.author) out.author = prev.author; // author stays the creating physician
  return out;
}

const real = {
  async listCases({ mine = false } = {}) {
    const b = await call('GET', '/cases');
    return (b.entry || []).map((e) => e.resource)
      .filter((qr) => (mine ? qr.author?.identifier?.value === session.user?.id : visibleToUser(qr)))
      .map(caseView);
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
  async audit() { throw new NotAvailableError('The backend has no audit log yet.'); },
  async listQuestionnaires() { return ((await call('GET', '/questionnaires')).entry || []).map((e) => e.resource); },
};

const mock = {
  async listCases({ mine = false } = {}) {
    const b = await call('GET', `/cases${mine ? '?author=me' : ''}`);
    return (b.entry || []).map((e) => caseView(e.resource));
  },
  getCase: async (id) => caseView(await call('GET', `/cases/${id}`)),
  putCase: async (id, qr) => caseView(await call('PUT', `/cases/${id}`, qr)),
  getText: async (id) => (await call('GET', `/cases/${id}/text`)).text,
  markTransferred: async (id) => caseView(await call('POST', `/cases/${id}/transfer`)), // proposed endpoint
  audit: (id) => call('GET', `/audit?case=${id}`), // proposed endpoint
};

export const api = new Proxy({}, { get: (_, k) => (CONFIG.apiBase ? real : mock)[k] });
