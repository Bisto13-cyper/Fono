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

export function toastError(error, fallback = 'Something went wrong.') {
  const message = error && error.message ? error.message : fallback;
  toast(message, 'error');
}
