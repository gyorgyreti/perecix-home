/** The pages' addresses were in Hungarian until 0.120: links in e-mails and bookmarks still open the right page. */
const PAGES: Record<string, string> = {
  eszkoz: 'device', vezerlo: 'controller', beallitasok: 'settings', regisztracio: 'register', 'ai-engedely': 'ai-access',
  'uj-jelszo': 'new-password', jelenetek: 'scenes', automatizmusok: 'automations',
};
/** The parts after the page, by its English name and the part's place; the rest (ids) stays as it is. */
const PARTS: Record<string, { at: number; names: Record<string, string> }> = {
  device: { at: 3, names: { analitika: 'analytics', beallitasok: 'settings' } },
  screens: { at: 2, names: { szerkesztes: 'edit' } },
  admin: { at: 1, names: {
    felhasznalok: 'users', 'tavoli-eleres': 'remote-access', esemenynaplo: 'event-log', bovitmenyek: 'plugins', hangszatellitek: 'voice-satellites',
  } },
};

/** The address in use now for an earlier one; any other address comes back unchanged. */
export function currentAddress(hash: string): string {
  if (!hash.startsWith('#/')) return hash;
  const parts = hash.slice(2).split('/');
  parts[0] = PAGES[parts[0]] ?? parts[0];
  const inner = PARTS[parts[0]];
  if (inner && parts.length > inner.at) parts[inner.at] = inner.names[parts[inner.at]] ?? parts[inner.at];
  return `#/${parts.join('/')}`;
}

/** Rewrites an earlier address before the page reads it: now, and at every later change (a link opened in this tab). */
export function followOldAddresses() {
  const rewrite = () => {
    const now = currentAddress(location.hash);
    if (now !== location.hash) history.replaceState(history.state, '', location.pathname + location.search + now);
  };
  rewrite();
  window.addEventListener('hashchange', rewrite);
}
