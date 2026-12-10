// App-wide settings. Values marked "open question" are still to be decided by the team (see root README).

export const CONFIG = {
  // Where the FastAPI backend (apps/backend) answers. The backend serves this app at /, so the API
  // is on the same origin under /api. null = use the in-browser mock (src/api/mock-server.js):
  // automatic for the single-file demo (window.PN_FORMS) and file://, or force it with ?mock in the URL.
  apiBase: location.protocol.startsWith('http') && !window.PN_FORMS && !new URLSearchParams(location.search).has('mock') ? '/api' : null,

  // Unsent drafts expire this long after they were created (about one shift). Open question: 12 or 24 h.
  draftTtlMs: 12 * 60 * 60 * 1000,
  // Show an expiry warning when less than this is left.
  draftWarnMs: 60 * 60 * 1000,

  // A case is deleted this long after it was transferred to the HIS. Open question: retention period.
  retentionDays: 7,

  // A session lasts one shift. Drafts stay editable after it expires; only sending needs a new sign-in.
  sessionMs: 12 * 60 * 60 * 1000,

  // Phone vs. desktop layout breakpoint (px)
  desktopMinWidth: 900,

  // "New case" lists every form the backend has (GET /api/questionnaires). This one is shown first.
  mainForm: 'ed-general',
  // Forms used without the backend (mock mode). Paths relative to index.html.
  localForms: [
    '../../packages/form-definitions/questionnaires/ed-general.json',
    '../../packages/form-definitions/questionnaires/ed-surgery.json',
    '../../packages/form-definitions/questionnaires/thyroid-ultrasound.json',
  ],
};
