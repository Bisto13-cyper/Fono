/**
 * The text editor core.
 *
 * CodeMirror 6 cannot be vendored without a bundler (see docs/decisions.md), so
 * the editor is a real <textarea> with the behaviour people expect from one:
 * Tab indents and Shift+Tab outdents instead of leaving the field, Enter
 * continues a list marker, Ctrl/Cmd+B and +I wrap the selection, Ctrl/Cmd+S
 * saves, and undo/redo stay native so the browser's own history works.
 */

const INDENT = '  ';

export class TextareaEditor {
  constructor({ value = '', placeholder = '', onInput, onSave, readOnly = false } = {}) {
    this.onInput = onInput || (() => {});
    this.onSave = onSave || (() => {});

    const wrapper = document.createElement('div');
    wrapper.className = 'editor-surface';

    const area = document.createElement('textarea');
    area.className = 'editor-textarea';
    area.spellcheck = true;
    area.autocapitalize = 'off';
    area.setAttribute('autocomplete', 'off');
    area.setAttribute('aria-label', 'File content');
    area.placeholder = placeholder;
    area.value = value;
    area.readOnly = readOnly;

    area.addEventListener('input', () => this.onInput(area.value));
    area.addEventListener('keydown', (event) => this.handleKeydown(event));

    wrapper.append(area);
    this.element = wrapper;
    this.textarea = area;
  }

  get value() {
    return this.textarea.value;
  }

  set value(next) {
    this.textarea.value = next;
  }

  focus() {
    this.textarea.focus();
  }

  insert(text) {
    this.replaceSelection(text);
  }

  /** Replace the selection, or insert at the caret, then notify listeners. */
  replaceSelection(text, { selectInserted = false } = {}) {
    const area = this.textarea;
    const start = area.selectionStart;
    const end = area.selectionEnd;
    const before = area.value.slice(0, start);
    const after = area.value.slice(end);
    area.value = before + text + after;
    const caret = start + text.length;
    area.selectionStart = selectInserted ? start : caret;
    area.selectionEnd = caret;
    area.focus();
    this.onInput(area.value);
  }

  /** Wrap the selection, or insert the markers with the caret between them. */
  wrap(before, after = before, placeholder = 'text') {
    const area = this.textarea;
    const start = area.selectionStart;
    const end = area.selectionEnd;
    const selected = area.value.slice(start, end) || placeholder;
    const text = `${before}${selected}${after}`;
    const value = area.value.slice(0, start) + text + area.value.slice(end);
    area.value = value;
    area.selectionStart = start + before.length;
    area.selectionEnd = start + before.length + selected.length;
    area.focus();
    this.onInput(value);
  }

  /** Prefix or un-prefix every line touched by the selection. */
  toggleLinePrefix(prefix) {
    const area = this.textarea;
    const { selectionStart, selectionEnd, value } = area;
    const lineStart = value.lastIndexOf('\n', selectionStart - 1) + 1;
    const lineEnd = value.indexOf('\n', selectionEnd);
    const stop = lineEnd === -1 ? value.length : lineEnd;
    const block = value.slice(lineStart, stop);
    const lines = block.split('\n');
    const allPrefixed = lines.every((line) => line.startsWith(prefix));
    const next = lines
      .map((line) => (allPrefixed ? line.slice(prefix.length) : prefix + line))
      .join('\n');
    area.value = value.slice(0, lineStart) + next + value.slice(stop);
    area.selectionStart = lineStart;
    area.selectionEnd = lineStart + next.length;
    area.focus();
    this.onInput(area.value);
  }

  indent() {
    const area = this.textarea;
    if (area.selectionStart === area.selectionEnd) {
      this.replaceSelection(INDENT);
      return;
    }
    const { selectionStart, selectionEnd, value } = area;
    const lineStart = value.lastIndexOf('\n', selectionStart - 1) + 1;
    const block = value.slice(lineStart, selectionEnd);
    const next = block
      .split('\n')
      .map((line) => INDENT + line)
      .join('\n');
    area.value = value.slice(0, lineStart) + next + value.slice(selectionEnd);
    area.selectionStart = lineStart;
    area.selectionEnd = lineStart + next.length;
    this.onInput(area.value);
  }

  outdent() {
    const area = this.textarea;
    const { selectionStart, selectionEnd, value } = area;
    const lineStart = value.lastIndexOf('\n', selectionStart - 1) + 1;
    const block = value.slice(lineStart, Math.max(selectionEnd, selectionStart));
    const next = block
      .split('\n')
      .map((line) => (line.startsWith(INDENT) ? line.slice(INDENT.length) : line.replace(/^ /, '')))
      .join('\n');
    area.value = value.slice(0, lineStart) + next + value.slice(lineStart + block.length);
    area.selectionStart = lineStart;
    area.selectionEnd = lineStart + next.length;
    this.onInput(area.value);
  }

  handleKeydown(event) {
    const area = this.textarea;
    const meta = event.metaKey || event.ctrlKey;

    if (meta && event.key.toLowerCase() === 's') {
      event.preventDefault();
      this.onSave();
      return;
    }
    if (event.key === 'Tab') {
      event.preventDefault();
      if (event.shiftKey) this.outdent();
      else this.indent();
      return;
    }
    if (event.key === 'Enter' && !event.shiftKey && !meta) {
      const { selectionStart, value } = area;
      const lineStart = value.lastIndexOf('\n', selectionStart - 1) + 1;
      const currentLine = value.slice(lineStart, selectionStart);
      const listMatch = currentLine.match(/^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)$/);
      if (listMatch && currentLine.trim() !== '') {
        const [, spaces, marker, checkbox, rest] = listMatch;
        event.preventDefault();
        if (rest.trim() === '') {
          // Empty list item: end the list instead of adding another marker.
          const withoutMarker = value.slice(0, lineStart) + spaces + value.slice(selectionStart);
          area.value = withoutMarker;
          area.selectionStart = lineStart + spaces.length;
          area.selectionEnd = area.selectionStart;
          this.onInput(area.value);
          return;
        }
        const nextMarker = /^\d/.test(marker)
          ? `${parseInt(marker, 10) + 1}${marker.endsWith(')') ? ')' : '.'}`
          : marker;
        const prefix = `\n${spaces}${nextMarker} ${checkbox ? '[ ] ' : ''}`;
        this.replaceSelection(prefix);
        return;
      }
    }
  }
}
