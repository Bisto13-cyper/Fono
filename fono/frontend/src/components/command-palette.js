/**
 * The command palette: Ctrl/Cmd+K.
 *
 * It is a keyboard-first launcher over three things: the actions the toolbar
 * already has, the pages in this Vault (through the search index), and the views.
 * Arrow keys move, Enter runs, Escape closes. Typing more than one character
 * searches the Vault through /api/search, so the palette never walks the disk.
 */

import { api } from '../api/client.js';

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export class CommandPalette {
  constructor({ onRun, onOpenItem, getActions }) {
    this.onRun = onRun;
    this.onOpenItem = onOpenItem;
    this.getActions = getActions;
    this.dialog = null;
    this.items = [];
    this.index = 0;
    this.pending = null;
  }

  isOpen() {
    return Boolean(this.dialog);
  }

  build() {
    const dialog = element('dialog', 'palette');
    dialog.setAttribute('aria-label', 'Command palette');

    const input = element('input', 'palette-input');
    input.type = 'text';
    input.placeholder = 'Type a command or a page name';
    input.setAttribute('aria-label', 'Command or page name');
    input.autocomplete = 'off';
    input.spellcheck = false;

    const list = element('ul', 'palette-list');
    list.setAttribute('role', 'listbox');

    const hint = element('p', 'palette-hint', '↑ ↓ to move · Enter to run · Esc to close');

    dialog.append(input, list, hint);
    document.body.append(dialog);
    dialog.showModal();

    dialog.addEventListener('close', () => {
      dialog.remove();
      this.dialog = null;
    });
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
    input.addEventListener('input', () => this.refresh(input.value));
    input.addEventListener('keydown', (event) => this.onKey(event, input));

    this.dialog = dialog;
    this.input = input;
    this.list = list;
    this.refresh('');
    input.focus();
  }

  onKey(event, input) {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      this.move(1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      this.move(-1);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      const item = this.items[this.index];
      if (item) this.choose(item);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      this.dialog.close();
    } else if (event.key === 'Home') {
      event.preventDefault();
      this.setIndex(0);
    } else if (event.key === 'End') {
      event.preventDefault();
      this.setIndex(this.items.length - 1);
    }
    void input;
  }

  move(delta) {
    if (!this.items.length) return;
    this.setIndex((this.index + delta + this.items.length) % this.items.length);
  }

  setIndex(next) {
    this.index = Math.max(0, Math.min(next, this.items.length - 1));
    for (const row of this.list.querySelectorAll('.palette-item')) {
      row.setAttribute('aria-selected', 'false');
    }
    const active = this.list.querySelectorAll('.palette-item')[this.index];
    if (active) {
      active.setAttribute('aria-selected', 'true');
      active.scrollIntoView({ block: 'nearest' });
    }
  }

  async refresh(query) {
    const text = String(query || '').trim();
    const actions = this.getActions() || [];
    const matched = actions.filter((action) =>
      !text || action.label.toLowerCase().includes(text.toLowerCase()),
    );
    this.render(
      matched.map((action) => ({
        kind: 'action',
        label: action.label,
        hint: action.hint || '',
        run: action.run,
      })),
    );

    if (text.length < 2) return;
    const token = Symbol('query');
    this.pending = token;
    try {
      const body = await api.search({ q: text, page_size: 8 });
      if (this.pending !== token || !this.dialog) return;
      const hits = body.results.map((hit) => ({
        kind: 'page',
        label: hit.title,
        hint: hit.rel_path,
        id: hit.id,
        isFolder: hit.kind === 'folder',
      }));
      const current = this.items.filter((item) => item.kind === 'action');
      this.render([...current, ...hits]);
    } catch {
      /* the palette still works for actions when search fails */
    }
  }

  render(items) {
    if (!this.dialog) return;
    this.items = items;
    this.list.textContent = '';
    if (!items.length) {
      const empty = element('li', 'palette-empty', 'Nothing matched.');
      this.list.append(empty);
      return;
    }
    items.forEach((item, position) => {
      const row = element('li', 'palette-item');
      row.setAttribute('role', 'option');
      row.setAttribute('aria-selected', position === 0 ? 'true' : 'false');
      row.dataset.kind = item.kind;
      const label = element('span', 'palette-label', item.label);
      const hint = element('span', 'palette-meta', item.hint || '');
      row.append(label, hint);
      row.addEventListener('click', () => this.choose(item));
      row.addEventListener('mousemove', () => this.setIndex(position));
      this.list.append(row);
    });
    this.setIndex(0);
  }

  choose(item) {
    this.dialog.close();
    if (item.kind === 'page') {
      this.onOpenItem({ id: item.id, isFolder: item.isFolder });
      return;
    }
    if (typeof item.run === 'function') item.run();
  }
}
