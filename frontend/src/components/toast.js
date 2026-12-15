/** Non-blocking messages. Errors stay long enough to read. */

const host = () => document.getElementById('toasts');

export function toast(message, kind = 'info', timeoutMs) {
  const element = document.createElement('div');
  element.className = `toast${kind === 'error' ? ' toast-error' : ''}${
    kind === 'warn' ? ' toast-warn' : ''
  }`;
  element.textContent = message;
  const box = host();
  box.append(element);
  // Old notices are cleared first: a stack of four covers the page.
  while (box.children.length > 3) box.firstElementChild.remove();

  const duration = timeoutMs ?? (kind === 'error' ? 7000 : 3200);
  window.setTimeout(() => {
    element.remove();
  }, duration);
}

/**
 * One sentence the user can act on, plus the provider's own words.
 *
 * A Notion 400 used to read "Notion returned 400: Invalid request URL", which
 * says nothing about which input was wrong. The API now sends the bad input,
 * the expected form and Notion's own code and message, so the toast shows them
 * instead of dropping them.
 */
export function errorText(error, fallback = 'Something went wrong.') {
  const message = error && error.message ? error.message : fallback;
  const details = (error && error.details) || {};
  const parts = [message];
  if (details.input) parts.push(`Input: ${details.input}`);
  if (details.expected) parts.push(`Expected: ${details.expected}`);
  if (details.notion_code) {
    const status = details.notion_status ? ` (${details.notion_status})` : '';
    parts.push(`Notion says: ${details.notion_code}${status}. ${details.notion_message || ''}`.trim());
  }
  if (details.hint_ar) parts.push(details.hint_ar);
  return parts.join('\n');
}

export function toastError(error, fallback = 'Something went wrong.') {
  // A provider failure carries the fix, so it stays long enough to read.
  const details = (error && error.details) || {};
  const long = Boolean(details.hint_ar || details.notion_code || details.expected);
  toast(errorText(error, fallback), 'error', long ? 12000 : 5000);
}
