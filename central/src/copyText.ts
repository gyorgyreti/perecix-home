/**
 * Copies text to the clipboard. The Clipboard API works only on secure pages (HTTPS, localhost); on the
 * home network over plain HTTP (e.g. http://192.168.0.213:8765) the older copy command is used instead.
 * Returns false if neither worked (the caller can then select the text for Cmd/Ctrl + C).
 */
export async function copyText(text: string): Promise<boolean> {
  if (window.isSecureContext && navigator.clipboard) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch {
      // falls back below
    }
  }
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  // Inside an open dialog the copy command works only on an element in it (focus is trapped there).
  (document.querySelector('.MuiDialog-container [role="dialog"]') ?? document.body).appendChild(area);
  area.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  area.remove();
  return ok;
}

/** Selects the text of an element, for copying by hand when copying did not work. */
export function selectText(element: Element | null) {
  if (!element) return;
  const range = document.createRange();
  range.selectNodeContents(element);
  const selection = window.getSelection();
  selection?.removeAllRanges();
  selection?.addRange(range);
}
