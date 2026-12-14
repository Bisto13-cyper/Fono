/**
 * Code editor for HTML, JSON and plain text.
 *
 * HTML gets a preview in a sandboxed iframe: `sandbox` with no `allow-scripts`
 * and no `allow-same-origin`, so the page cannot run JavaScript and cannot
 * reach the app's origin or its API. The preview source is the textarea's own
 * text, never a URL on our origin.
 */

import { TextareaEditor } from './textarea-editor.js';

/** Point relative asset references at the page's asset endpoint for preview. */
function rewriteRelativeUrls(html, toUrl) {
  return String(html).replace(
    /(\s(?:src|href|poster)\s*=\s*)(["'])([^"']+)\2/gi,
    (match, attr, quote, url) => {
      if (/^(https?:|data:|mailto:|#|about:|blob:|\/)/i.test(url)) return match;
      return `${attr}${quote}${toUrl(url)}${quote}`;
    },
  );
}

export function createCodeEditor(options) {
  const {
    initial = '',
    kind = 'text',
    onChange,
    onSave,
    assetUrl = null,
    readOnly = false,
  } = options;

  const element = document.createElement('div');
  element.className = `code-editor code-editor-${kind}`;

  const editor = new TextareaEditor({
    value: initial,
    placeholder: kind === 'html' ? '<!doctype html>…' : '',
    onInput: (value) => {
      handleChange(value);
    },
    onSave,
    readOnly,
  });
  element.append(editor.element);

  let preview = null;
  let status = null;

  if (kind === 'html') {
    const pane = document.createElement('div');
    pane.className = 'preview-pane';
    const frame = document.createElement('iframe');
    frame.className = 'preview-frame';
    // No allow-scripts, no allow-same-origin: the document is inert and isolated.
    frame.setAttribute('sandbox', '');
    frame.setAttribute('title', 'HTML preview');
    frame.setAttribute('referrerpolicy', 'no-referrer');
    pane.append(frame);
    element.append(pane);
    preview = frame;
  }

  if (kind === 'json') {
    status = document.createElement('p');
    status.className = 'editor-status';
    element.append(status);
  }

  function handleChange(value, { notify = true } = {}) {
    if (preview) {
      const html = assetUrl ? rewriteRelativeUrls(value, assetUrl) : value;
      preview.srcdoc = html;
    }
    if (status) {
      try {
        JSON.parse(value);
        status.textContent = 'Valid JSON';
        status.dataset.state = 'ok';
      } catch (error) {
        status.textContent = `Invalid JSON: ${error.message}`;
        status.dataset.state = 'error';
      }
    }
    if (notify && onChange) onChange(value);
  }

  function formatJson() {
    try {
      const pretty = JSON.stringify(JSON.parse(editor.value), null, 2);
      editor.value = pretty;
      handleChange(pretty);
    } catch {
      /* leave invalid JSON alone */
    }
  }

  // Render the initial state without marking the file as edited.
  handleChange(initial, { notify: false });

  return {
    element,
    getValue: () => editor.value,
    setValue: (value) => {
      editor.value = value;
      handleChange(value);
    },
    focus: () => editor.focus(),
    format: kind === 'json' ? formatJson : null,
    editor,
  };
}
