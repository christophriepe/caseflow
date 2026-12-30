// App-wide settings. Values marked "open question" are still to be decided by the team (see apps/BACKLOG.md).

export const CONFIG = {
  // Where the FastAPI backend (apps/backend) answers. The backend serves this app at /, so the API
  // is on the same origin.
  apiBase: '/api',

  // Unsent drafts expire this long after they were created (about one shift). Open question: 12 or 24 h (WEB-2).
  draftTtlMs: 12 * 60 * 60 * 1000,
  // Show an expiry warning when less than this is left.
  draftWarnMs: 60 * 60 * 1000,

  // A case is deleted this long after it was transferred to the HIS. Open question: retention period (BUG-3).
  retentionDays: 7,

  // A session lasts one shift. Drafts stay editable after it expires; only sending needs a new sign-in.
  sessionMs: 12 * 60 * 60 * 1000,

  // Phone vs. desktop layout breakpoint (px)
  desktopMinWidth: 900,
};
