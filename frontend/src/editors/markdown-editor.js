/**
 * Markdown editor: code, preview, or both.
 *
 * The formatting buttons exist because mobile keyboards have no `**` key; each
 * one is a real button with a label, not a hover tooltip. The preview renders
 * through the local renderer in markdown.js, which escapes everything it does
 * not explicitly support.
 */

import { TextareaEditor } from './textarea-editor.js';
import { renderMarkdown } from './markdown.js';

export function createMarkdownEditor({
  initial = '',
  onChange,
  onSave,
  assetUrl,
  onRequestImage,
  onNavigateLink,
  readOnly = false,
}) {
  const element = document.createElement('div');
  element.className = 'markdown-editor';

  const toolbar = document.createElement('div');
  toolbar.className = 'md-toolbar';

  const editor = new TextareaEditor({
    value: initial,
    placeholder: '# Start writing…',
    onInput: (value) => {
      renderPreview(value);
      if (onChange) onChange(value);
    },
    onSave,
    readOnly,
  });

  const preview = document.createElement('div');
  preview.className = 'preview-pane md-preview';
  preview.setAttribute('aria-live', 'polite');
  if (onNavigateLink) {
    // Clicking a link that points inside the Vault opens it in Fono.
    preview.addEventListener('click', (event) => {
      const anchor = event.target.closest('a');
      if (!anchor) return;
      const href = anchor.getAttribute('href') || '';
      const wiki = href.startsWith('#wiki:');
      if (!wiki && anchor.dataset.internal !== '1') return;
      event.preventDefault();
      onNavigateLink(wiki ? decodeURIComponent(href.slice(6)) : href, anchor.textContent || '');
    });
  }

  element.append(toolbar, editor.element, preview);

  const modes = ['edit', 'split', 'preview'];
  let mode = window.matchMedia('(max-width: 860px)').matches ? 'edit' : 'split';

  const modeGroup = document.createElement('div');
  modeGroup.className = 'toolbar-group';
  modeGroup.setAttribute('role', 'group');
  modeGroup.setAttribute('aria-label', 'Editor mode');

  const modeButtons = {};
  for (const value of modes) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-ghost';
    button.textContent = value === 'edit' ? 'Edit' : value === 'split' ? 'Split' : 'Preview';
    button.addEventListener('click', () => setMode(value));
    modeButtons[value] = button;
    modeGroup.append(button);
  }

  const formatGroup = document.createElement('div');
  formatGroup.className = 'toolbar-group';

  const formatButton = (label, title, action) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn';
    button.textContent = label;
    button.title = title;
    button.setAttribute('aria-label', title);
    button.addEventListener('click', action);
    formatGroup.append(button);
    return button;
  };

  formatButton('B', 'Bold (Ctrl/Cmd+B)', () => editor.wrap('**', '**', 'bold'));
  formatButton('I', 'Italic (Ctrl/Cmd+I)', () => editor.wrap('*', '*', 'italic'));
  formatButton('H2', 'Heading', () => editor.toggleLinePrefix('## '));
  formatButton('List', 'Bullet list', () => editor.toggleLinePrefix('- '));
  formatButton('Todo', 'Checklist', () => editor.toggleLinePrefix('- [ ] '));
  formatButton('Quote', 'Quote', () => editor.toggleLinePrefix('> '));
  formatButton('Link', 'Link', () => editor.wrap('[', '](https://)', 'link text'));
  if (onRequestImage) {
    formatButton('Image', 'Insert image', () => onRequestImage());
  }

  const spacer = document.createElement('div');
  spacer.className = 'toolbar-spacer';
  toolbar.append(formatGroup, spacer, modeGroup);

  function renderPreview(value) {
    if (mode === 'edit') return;
    const html = renderMarkdown(value, { assetUrl });
    preview.innerHTML = html || '<p class="preview-empty">Nothing to preview yet.</p>';
  }

  function setMode(next) {
    mode = next;
    element.dataset.mode = next;
    for (const [key, button] of Object.entries(modeButtons)) {
      button.classList.toggle('is-active', key === next);
      button.setAttribute('aria-pressed', key === next ? 'true' : 'false');
    }
    if (next !== 'edit') renderPreview(editor.value);
  }

  // Keyboard shortcuts that browsers do not provide in a textarea.
  editor.textarea.addEventListener('keydown', (event) => {
    const meta = event.metaKey || event.ctrlKey;
    if (!meta) return;
    const key = event.key.toLowerCase();
    if (key === 'b') {
      event.preventDefault();
      editor.wrap('**', '**', 'bold');
    } else if (key === 'i') {
      event.preventDefault();
      editor.wrap('*', '*', 'italic');
    }
  });

  setMode(mode);
  renderPreview(initial);

  return {
    element,
    getValue: () => editor.value,
    setValue: (value) => {
      editor.value = value;
      renderPreview(value);
    },
    focus: () => editor.focus(),
    insert: (text) => editor.insert(text),
    editor,
  };
}
