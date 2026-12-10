// App shell: header, routing.
// Routes hold no patient data and no case ids (#login, #shift, #case, #dashboard); the current
// draft or case lives in memory only.

import { h, clear, confirmDialog, toast } from './lib/dom.js';
import { t } from './lib/i18n.js';
import { CONFIG } from './config.js';
import { session } from './auth/session.js';
import { renderLogin, initials } from './auth/login.js';
import { langButton } from './components/lang-button.js';
import { drafts } from './features/case-form/drafts.js';
import { loadForm } from './features/case-form/forms.js';
import { renderCaseList } from './features/case-form/case-list.js';
import { renderWizard } from './features/case-form/wizard.js';
import { renderDashboard } from './features/dashboard/dashboard.js';

const ui = { draftId: null, caseId: undefined, wizard: null };
const appRoot = document.getElementById('app');
const isDesktop = () => window.innerWidth >= CONFIG.desktopMinWidth;

const nav = {
  home: () => route('#shift'),
  dashboard: () => route('#dashboard'),
  openDraft: (id) => { ui.draftId = id; ui.wizard = null; route('#case'); },
  openCase: (id) => { ui.caseId = id; route('#dashboard'); },
  async newDraft(formRef) { // Questionnaire id or exact "url|version"
    const q = await loadForm(formRef);
    const d = drafts.create(session.user, { id: q.id }, q);
    await drafts.put(d);
    nav.openDraft(d.id);
  },
};

function route(hash) {
  if (location.hash === hash) render();
  else location.hash = hash;
}

async function render() {
  if (!session.user) return showLogin();
  const hash = location.hash || '#shift';
  const main = h('main', { id: 'main', tabindex: '-1' });
  const step = ui.wizard?.step ?? 0;
  ui.wizard = null;
  clear(appRoot, h('a', { class: 'skip-link', href: '#main', onclick: (e) => { e.preventDefault(); main.focus(); } }, 'Skip to content'), header(hash), main);
  if (hash === '#case' && ui.draftId) {
    const d = await drafts.get(ui.draftId);
    if (d && d.userId === session.user.id) { ui.wizard = await renderWizard(main, d, nav, step); return; }
    return nav.home();
  }
  if (hash === '#dashboard') {
    const sel = ui.caseId; ui.caseId = undefined;
    return renderDashboard(main, nav, sel);
  }
  return renderCaseList(main, nav);
}

function showLogin() {
  if (location.hash !== '#login') history.replaceState(null, '', '#login');
  const main = h('main', { id: 'main' });
  clear(appRoot, main);
  renderLogin(main, () => route(isDesktop() ? '#dashboard' : '#shift'));
}

function header(hash) {
  const u = session.user;
  const expired = !session.isValid();
  const onDash = hash === '#dashboard';
  return h('header', { class: 'app-header' },
    h('div', { class: 'brand' }, h('span', { class: 'brand-mark', 'aria-hidden': 'true' }), 'CaseFlow'),
    h('nav', { class: 'main-nav', 'aria-label': 'CaseFlow' },
      h('a', { href: '#shift', 'aria-current': !onDash ? 'page' : null }, t('nav.shift')),
      h('a', { href: '#dashboard', 'aria-current': onDash ? 'page' : null }, t('nav.dashboard'))),
    h('div', { class: 'header-right' },
      // Connection status only when it matters: offline (sending and sent cases unavailable)
      !navigator.onLine && h('span', { class: 'net off', role: 'status', title: t('net.label') }, t('net.offline')),
      expired && h('span', { class: 'pill pill-draft', title: t('session.expiredHint') }, t('session.expired')),
      langButton(() => render()),
      h('span', { class: 'user-chip' },
        h('span', { class: 'avatar', 'aria-hidden': 'true' }, initials(u.name)),
        h('span', { class: 'user-text' }, h('strong', null, u.name))),
      h('button', { class: 'btn btn-ghost btn-sm', onclick: signOut }, t('signout'))));
}

async function signOut() {
  const { drafts: list } = await drafts.list(session.user.id);
  if (list.length) {
    const ok = await confirmDialog({
      title: t('signout.title'),
      body: h('p', null, t('signout.body', { n: list.length })),
      confirm: t('signout.confirm'), danger: true,
    });
    if (!ok) return;
  }
  await drafts.removeAllForUser(session.user.id);
  session.signOut();
  ui.draftId = null;
  showLogin();
}

// The backend rejected the login (e.g. the password was changed on the server): sign in again.
// Drafts stay on the device and are shown again after signing in with the same user.
window.addEventListener('caseflow:auth-required', () => {
  if (!session.user) return;
  session.signOut();
  toast(t('session.signInAgain'), 'warn');
  showLogin();
});
// Show or hide the offline marker in the header
window.addEventListener('online', () => session.user && render());
window.addEventListener('offline', () => session.user && render());

window.addEventListener('hashchange', render);
render();
