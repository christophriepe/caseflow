// Login & session. One login, the same as the backend's (HTTP Basic, CASEFLOW_USER /
// CASEFLOW_PASSWORD_HASH in apps/backend/.env). The app sends it with every API call
// (see api/client.js).
//
// The credentials are kept in memory only: reloading the page means signing in again.
// Drafts stay on the device (IndexedDB) and come back after the next sign-in with the same user.

import { CONFIG } from '../config.js';

let current = null;

// "Basic base64(user:password)", UTF-8 as the backend expects (RFC 7617, charset="UTF-8")
function basicAuth(username, password) {
  const bytes = new TextEncoder().encode(`${username}:${password}`);
  return `Basic ${btoa(String.fromCharCode(...bytes))}`;
}

export const session = {
  get user() { return current?.user || null; },
  get authorization() { return current?.authorization || null; },
  isValid() { return !!current?.authorization && current.expiresAt > Date.now(); },

  // Checks the login against the backend. Throws Error('login.error') or Error('login.offline').
  async signIn(username, password) {
    const name = username.trim();
    if (!name || !password) throw new Error('login.error');
    const authorization = basicAuth(name, password);
    let res;
    try {
      res = await fetch(`${CONFIG.apiBase}/questionnaires`, {
        headers: { Accept: 'application/fhir+json', Authorization: authorization, 'X-Requested-With': 'XMLHttpRequest' },
      });
    } catch { throw new Error('login.offline'); }
    if (res.status === 401) throw new Error('login.error');
    if (!res.ok) throw new Error('login.failed');
    current = { user: { id: name, name }, authorization, expiresAt: Date.now() + CONFIG.sessionMs };
    return current.user;
  },

  signOut() { current = null; },
};
