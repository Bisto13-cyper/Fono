/**
 * The live Markdown editor.
 *
 * One contenteditable surface where the text is already formatted: a heading is
 * an <h2>, a list item is a bulleted line, a to-do has a real checkbox, a table
 * is a table. The file on disk stays ordinary Markdown - the editor converts in
 * both directions and never invents a construct it cannot write back.
 *
 * The rules that make it safe:
 *
 * 1. `parse` and `serialize` are a matched pair. Every construct the editor
 *    understands round-trips: parse(text) then serialize() gives the same text.
 * 2. A construct the editor does not understand (nested lists, HTML blocks,
 *    footnotes, math, definition lists) is kept as a `raw` block: its Markdown
 *    text is shown verbatim and written back unchanged.
 * 3. Undo and redo are this editor's own stack of serialized snapshots, because
 *    a re-rendered block would otherwise clear the browser's undo history.
 * 4. Nothing is saved from here: `onChange(markdown)` hands the text to the
 *    existing save path, which keeps the version check and the atomic replace.
 */

import { escapeHtml, safeUrl } from './markdown.js';

const INLINE = /(\*\*[^*]+\*\*|__[^_]+__|\*[^*\n]+\*|_[^_\n]+_|~~[^~]+~~|`[^`]+`|\[\[[^\]]+\]\]|\[[^\]]+\]\([^)\s]+\))/g;

/** Markdown text to inline HTML. Every character is escaped first. */
export function inlineToHtml(text) {
  const source = String(text ?? '');
  let out = '';
  let index = 0;
  for (const match of source.matchAll(INLINE)) {
    out += escapeHtml(source.slice(index, match.index));
    const token = match[0];
    if (token.startsWith('**') || token.startsWith('__')) {
      out += `<strong>${escapeHtml(token.slice(2, -2))}</strong>`;
    } else if (token.startsWith('~~')) {
      out += `<del>${escapeHtml(token.slice(2, -2))}</del>`;
    } else if (token.startsWith('`')) {
      out += `<code>${escapeHtml(token.slice(1, -1))}</code>`;
    } else if (token.startsWith('[[')) {
      const target = token.slice(2, -2);
      out += `<a href="#wiki:${encodeURIComponent(target)}" data-internal="1" class="wiki-link">${escapeHtml(target)}</a>`;
    } else if (token.startsWith('[')) {
      const close = token.indexOf('](');
      const label = token.slice(1, close);
      const href = token.slice(close + 2, -1);
      const url = safeUrl(href);
      if (url) {
        const external = /^https?:/i.test(url);
        const attrs = external
          ? ' target="_blank" rel="noreferrer noopener"'
          : ' data-internal="1"';
        out += `<a href="${escapeHtml(url)}"${attrs}>${escapeHtml(label)}</a>`;
      } else {
        out += escapeHtml(token);
      }
    } else {
      out += `<em>${escapeHtml(token.slice(1, -1))}</em>`;
    }
    index = match.index + token.length;
  }
  out += escapeHtml(source.slice(index));
  return out;
}

/** Inline HTML back to Markdown. Unknown elements keep their text. */
export function inlineFromNode(node) {
  let out = '';
  node.childNodes.forEach((child) => {
    if (child.nodeType === Node.TEXT_NODE) {
      out += child.nodeValue.replace(/\u00a0/g, ' ');
      return;
    }
    if (child.nodeType !== Node.ELEMENT_NODE) return;
    const tag = child.tagName.toLowerCase();
    const inner = inlineFromNode(child);
    if (tag === 'strong' || tag === 'b') out += `**${inner}**`;
    else if (tag === 'em' || tag === 'i') out += `*${inner}*`;
    else if (tag === 'del' || tag === 's' || tag === 'strike') out += `~~${inner}~~`;
    else if (tag === 'code') out += `\`${inner}\``;
    else if (tag === 'a') {
      const href = child.getAttribute('href') || '';
      if (href.startsWith('#wiki:')) {
        out += `[[${decodeURIComponent(href.slice(6))}]]`;
      } else if (href) {
        out += `[${inner}](${href})`;
      } else {
        out += inner;
      }
    } else if (tag === 'br') out += '\n';
    else out += inner;
  });
  return out;
}

/** Split a document into blocks. Each block is one line-level unit. */
export function parseBlocks(text) {
  const lines = String(text ?? '').replace(/\r\n?/g, '\n').split('\n');
  const blocks = [];
  let index = 0;

  if (lines.length && lines[0].trim() === '---') {
    // YAML frontmatter is kept verbatim so nothing is lost on save.
    let end = -1;
    for (let cursor = 1; cursor < lines.length; cursor += 1) {
      if (lines[cursor].trim() === '---') {
        end = cursor;
        break;
      }
    }
    if (end !== -1) {
      blocks.push({ type: 'frontmatter', text: lines.slice(0, end + 1).join('\n') });
      index = end + 1;
    }
  }

  while (index < lines.length) {
    const line = lines[index];
    const trimmed = line.trim();

    if (trimmed === '') {
      // A blank line separates blocks; serialize() puts the blank lines back.
      index += 1;
      continue;
    }

    const fence = trimmed.match(/^(`{3,}|~{3,})\s*([\w+-]*)\s*$/);
    if (fence) {
      const marker = fence[1][0];
      const language = fence[2] || '';
      const body = [];
      index += 1;
      while (index < lines.length && !lines[index].trim().startsWith(marker.repeat(3))) {
        body.push(lines[index]);
        index += 1;
      }
      index += 1;
      blocks.push({ type: 'code', language, text: body.join('\n') });
      continue;
    }

    const heading = trimmed.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      const level = heading[1].length;
      if (level <= 3) {
        blocks.push({ type: 'heading', level, text: heading[2] });
      } else {
        blocks.push({ type: 'raw', text: line });
      }
      index += 1;
      continue;
    }

    if (/^\s*([-*_])\1{2,}\s*$/.test(trimmed)) {
      blocks.push({ type: 'divider' });
      index += 1;
      continue;
    }

    if (/^\s{2,}\S/.test(line)) {
      // Indented content is a nested list or a code block: keep it verbatim.
      blocks.push({ type: 'raw', text: line });
      index += 1;
      continue;
    }

    const todo = trimmed.match(/^[-*]\s+\[( |x|X)\]\s+(.*)$/);
    if (todo) {
      blocks.push({ type: 'todo', checked: todo[1].toLowerCase() === 'x', text: todo[2] });
      index += 1;
      continue;
    }

    const bullet = trimmed.match(/^[-*+]\s+(.*)$/);
    if (bullet) {
      blocks.push({ type: 'bullet', text: bullet[1] });
      index += 1;
      continue;
    }

    const ordered = trimmed.match(/^(\d{1,9})[.)]\s+(.*)$/);
    if (ordered) {
      blocks.push({ type: 'ordered', text: ordered[2] });
      index += 1;
      continue;
    }

    if (/^>\s?/.test(trimmed)) {
      blocks.push({ type: 'quote', text: trimmed.replace(/^>\s?/, '') });
      index += 1;
      continue;
    }

    if (/^\|.*\|\s*$/.test(trimmed)) {
      const rows = [];
      while (index < lines.length && /^\s*\|.*\|\s*$/.test(lines[index])) {
        rows.push(splitRow(lines[index]));
        index += 1;
      }
      if (rows.length >= 2 && rows[1].every((cell) => /^:?-{2,}:?$/.test(cell.trim()))) {
        blocks.push({ type: 'table', header: rows[0], rows: rows.slice(2) });
      } else {
        blocks.push({ type: 'raw', text: rows.map((row) => `| ${row.join(' | ')} |`).join('\n') });
      }
      continue;
    }

    const image = trimmed.match(/^!\[([^\]]*)\]\(([^)\s]+)\)$/);
    if (image) {
      blocks.push({ type: 'image', alt: image[1], src: image[2] });
      index += 1;
      continue;
    }

    if (/^\[\^/.test(trimmed) || /^\$\$/.test(trimmed) || /^:::/.test(trimmed)) {
      // Footnotes, math and directives are not converted: keep the text.
      blocks.push({ type: 'raw', text: line });
      index += 1;
      continue;
    }

    if (/^<[a-z!/]/i.test(trimmed)) {
      blocks.push({ type: 'raw', text: line });
      index += 1;
      continue;
    }

    blocks.push({ type: 'paragraph', text: line });
    index += 1;
  }
  return blocks;
}

function splitRow(line) {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

/** Blocks back to Markdown. The inverse of parseBlocks for what it understands. */
export function serializeBlocks(blocks) {
  const out = [];
  blocks.forEach((block, position) => {
    switch (block.type) {
      case 'frontmatter':
        out.push(block.text);
        break;
      case 'heading':
        out.push(`${'#'.repeat(block.level)} ${block.text}`);
        break;
      case 'paragraph':
        out.push(block.text);
        break;
      case 'bullet':
        out.push(`- ${block.text}`);
        break;
      case 'ordered':
        out.push(`1. ${block.text}`);
        break;
      case 'todo':
        out.push(`- [${block.checked ? 'x' : ' '}] ${block.text}`);
        break;
      case 'quote':
        out.push(`> ${block.text}`);
        break;
      case 'code':
        out.push('```' + (block.language || ''));
        out.push(block.text);
        out.push('```');
        break;
      case 'divider':
        out.push('---');
        break;
      case 'image':
        out.push(`![${block.alt}](${block.src})`);
        break;
      case 'table': {
        out.push(`| ${block.header.join(' | ')} |`);
        out.push(`| ${block.header.map(() => '---').join(' | ')} |`);
        block.rows.forEach((row) => out.push(`| ${row.join(' | ')} |`));
        break;
      }
      case 'raw':
      default:
        out.push(block.text);
        break;
    }
    // A blank line separates blocks, except between consecutive list items and
    // around a frontmatter block, which Markdown treats as one run.
    const next = blocks[position + 1];
    const listTypes = new Set(['bullet', 'ordered', 'todo']);
    if (!next) return;
    if (listTypes.has(block.type) && listTypes.has(next.type)) return;
    if (block.type === 'frontmatter') {
      // Frontmatter always ends with one blank line before the page text.
      out.push('');
      return;
    }
    out.push('');
  });
  return out.join('\n').replace(/\n{3,}/g, '\n\n');
}

/* ------------------------------------------------------------------ editor */

/**
 * The editor itself: one contenteditable surface, one <div> per block.
 *
 * Every block is the same element type on purpose. Changing a paragraph into a
 * heading only changes `data-type` and a class, so the text node the caret lives
 * in is never moved: typing continues in the block the user just converted. The
 * first version swapped in a new element (a real <h1>), and Chrome kept sending
 * keystrokes to the detached node - the caret looked right and the text went
 * nowhere. Markers (bullets, numbers) are CSS pseudo-elements for the same
 * reason: no node is inserted next to the caret.
 */

export function createLiveMarkdownEditor({
  initial = '',
  onChange,
  onSave,
  assetUrl,
  onNavigateLink,
  onRequestImage,
  readOnly = false,
}) {
  const root = document.createElement('div');
  root.className = 'live-md';

  const toolbar = document.createElement('div');
  toolbar.className = 'live-md-toolbar';
  toolbar.setAttribute('role', 'toolbar');
  toolbar.setAttribute('aria-label', 'Formatting');

  const surface = document.createElement('div');
  surface.className = 'live-md-surface';
  surface.contentEditable = readOnly ? 'false' : 'true';
  surface.setAttribute('role', 'textbox');
  surface.setAttribute('aria-multiline', 'true');
  surface.setAttribute('aria-label', 'Page text');

  root.append(surface, toolbar);

  const undoStack = [];
  const redoStack = [];
  let lastSnapshot = '';
  let composing = false;

  /* ---- model <-> DOM ------------------------------------------------ */
  function blockElement(type, { level = null } = {}) {
    const element = document.createElement('div');
    element.className = 'lm-block';
    element.dataset.type = type;
    if (level) element.dataset.level = String(level);
    return element;
  }

  function fillBlock(element, block) {
    element.textContent = '';
    switch (block.type) {
      case 'heading':
        element.dataset.type = 'heading';
        element.dataset.level = String(block.level || 1);
        element.innerHTML = inlineToHtml(block.text || '');
        break;
      case 'todo': {
        element.dataset.type = 'todo';
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.checked = Boolean(block.checked);
        box.contentEditable = 'false';
        box.addEventListener('change', () => emit());
        element.append(box, document.createTextNode(block.text || ''));
        break;
      }
      case 'code':
        element.dataset.type = 'code';
        element.dataset.language = block.language || '';
        element.textContent = block.text || '';
        break;
      case 'divider': {
        element.dataset.type = 'divider';
        const rule = document.createElement('hr');
        rule.contentEditable = 'false';
        element.append(rule);
        break;
      }
      case 'image': {
        element.dataset.type = 'image';
        const figure = document.createElement('span');
        figure.className = 'lm-image';
        const image = document.createElement('img');
        image.src =
          assetUrl && block.src && !/^(https?:|data:|\/)/.test(block.src)
            ? assetUrl(block.src)
            : block.src || '';
        image.alt = block.alt || '';
        image.loading = 'lazy';
        image.contentEditable = 'false';
        const caption = document.createElement('span');
        caption.className = 'lm-caption';
        caption.textContent = block.alt || '';
        figure.append(image, caption);
        element.append(figure);
        break;
      }
      case 'table': {
        element.dataset.type = 'table';
        const table = document.createElement('table');
        table.className = 'lm-table';
        const head = document.createElement('thead');
        const headRow = document.createElement('tr');
        for (const cell of block.header || ['']) {
          const th = document.createElement('th');
          th.innerHTML = inlineToHtml(cell);
          headRow.append(th);
        }
        head.append(headRow);
        const body = document.createElement('tbody');
        for (const row of block.rows || []) {
          const tr = document.createElement('tr');
          for (let column = 0; column < (block.header || []).length; column += 1) {
            const td = document.createElement('td');
            td.innerHTML = inlineToHtml(row[column] || '');
            tr.append(td);
          }
          body.append(tr);
        }
        table.append(head, body);
        element.append(table);
        break;
      }
      case 'frontmatter':
      case 'raw':
        element.dataset.type = block.type;
        element.textContent = block.text || '';
        element.title = 'Kept as written: Fono does not edit this construct.';
        break;
      default:
        element.dataset.type = block.type || 'paragraph';
        element.innerHTML = inlineToHtml(block.text || '');
        break;
    }
    applyDirection(element);
    return element;
  }

  function renderBlock(block) {
    const element = blockElement(block.type, { level: block.level });
    return fillBlock(element, block);
  }

  /** Change a block's type in place, keeping its text node where it is. */
  function retype(element, type, extra = {}) {
    const text = blockText(element);
    element.dataset.type = type;
    if (extra.level) element.dataset.level = String(extra.level);
    else delete element.dataset.level;
    element.className = 'lm-block';
    if (type === 'todo') {
      const box = document.createElement('input');
      box.type = 'checkbox';
      box.checked = Boolean(extra.checked);
      box.contentEditable = 'false';
      box.addEventListener('change', () => emit());
      element.textContent = '';
      element.append(box, document.createTextNode(text));
    } else if (type === 'divider' || type === 'table' || type === 'image' || type === 'code') {
      fillBlock(element, { type, text, header: extra.header, rows: extra.rows, language: extra.language });
    } else if (element.dataset.type !== 'todo') {
      // A plain text block: keep the existing text node if there is one.
      const existing = element.firstChild;
      if (!existing || existing.nodeType !== Node.TEXT_NODE || element.childNodes.length > 1) {
        element.textContent = '';
        element.append(document.createTextNode(text));
      }
    }
    applyDirection(element);
    return element;
  }

  const ARABIC_RE = /[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF\uFB50-\uFDFF\uFE70-\uFEFF]/g;
  const LATIN_RE = /[A-Za-z\u00C0-\u024F]/g;

  /**
   * Arabic content reads right to left. A block whose letters are mostly
   * Arabic gets dir="rtl", so the browser orders and aligns it correctly.
   * A block with more Latin letters stays left to right.
   */
  function applyDirection(element) {
    if (!element || !element.dataset) return;
    if (['code', 'table', 'image', 'divider'].includes(element.dataset.type)) {
      element.removeAttribute('dir');
      return;
    }
    const text = element.textContent || '';
    const arabic = (text.match(ARABIC_RE) || []).length;
    const latin = (text.match(LATIN_RE) || []).length;
    if (arabic > 0 && arabic >= latin) element.setAttribute('dir', 'rtl');
    else element.removeAttribute('dir');
  }

  function blockText(element) {
    const clone = element.cloneNode(true);
    clone.querySelectorAll('input[type="checkbox"], hr, img, table').forEach((node) => node.remove());
    return inlineFromNode(clone).replace(/\u200b/g, '').trim();
  }

  function blockFromElement(element) {
    const type = element.dataset.type || 'paragraph';
    if (type === 'divider') return { type: 'divider' };
    if (type === 'table') {
      const rows = Array.from(element.querySelectorAll('tr'));
      const cells = (row) =>
        Array.from(row.querySelectorAll('th,td')).map((cell) => inlineFromNode(cell).trim());
      return {
        type: 'table',
        header: rows.length ? cells(rows[0]) : [''],
        rows: rows.slice(1).map(cells),
      };
    }
    if (type === 'image') {
      const image = element.querySelector('img');
      return {
        type: 'image',
        alt: image?.getAttribute('alt') || '',
        src: image?.getAttribute('data-src') || image?.getAttribute('src') || '',
      };
    }
    if (type === 'code') {
      return {
        type: 'code',
        language: element.dataset.language || '',
        text: element.textContent.replace(/\u200b/g, ''),
      };
    }
    if (type === 'todo') {
      return {
        type: 'todo',
        checked: Boolean(element.querySelector('input')?.checked),
        text: blockText(element),
      };
    }
    if (type === 'heading') {
      return {
        type: 'heading',
        level: Number(element.dataset.level || 1),
        text: blockText(element),
      };
    }
    if (type === 'frontmatter' || type === 'raw') {
      return { type, text: element.textContent };
    }
    return { type, text: blockText(element) };
  }

  function blocksFromDom() {
    return Array.from(surface.children).map(blockFromElement);
  }

  function value() {
    return serializeBlocks(blocksFromDom());
  }

  function snapshot() {
    const text = value();
    if (text !== lastSnapshot) {
      undoStack.push(lastSnapshot);
      if (undoStack.length > 100) undoStack.shift();
      redoStack.length = 0;
      lastSnapshot = text;
    }
    return text;
  }

  function emit() {
    applyDirection(currentBlock());
    const text = snapshot();
    if (onChange) onChange(text);
    return text;
  }

  function undo() {
    if (!undoStack.length) return;
    redoStack.push(value());
    lastSnapshot = undoStack.pop();
    setValue(lastSnapshot, { keepHistory: true });
    if (onChange) onChange(lastSnapshot);
  }

  function redo() {
    if (!redoStack.length) return;
    undoStack.push(value());
    lastSnapshot = redoStack.pop();
    setValue(lastSnapshot, { keepHistory: true });
    if (onChange) onChange(lastSnapshot);
  }

  function setValue(text, { keepHistory = false } = {}) {
    surface.textContent = '';
    const blocks = parseBlocks(text);
    const visible = blocks.length ? blocks : [{ type: 'paragraph', text: '' }];
    visible.forEach((block) => surface.append(renderBlock(block)));
    if (!keepHistory) {
      lastSnapshot = text;
      undoStack.length = 0;
      redoStack.length = 0;
    }
  }

  /* ---- caret -------------------------------------------------------- */
  function currentBlock() {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return surface.lastElementChild;
    let node = selection.anchorNode;
    while (node && node.parentNode !== surface) node = node.parentNode;
    return node && node.parentElement ? node : surface.lastElementChild;
  }

  function caretAtStart(block) {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return false;
    const range = selection.getRangeAt(0);
    const probe = range.cloneRange();
    probe.selectNodeContents(block);
    probe.setEnd(range.startContainer, range.startOffset);
    return probe.toString().trim().length === 0;
  }

  function placeCaret(element, atStart = true) {
    if (!element) return;
    if (document.activeElement !== surface) surface.focus();
    const range = document.createRange();
    range.selectNodeContents(element);
    range.collapse(atStart);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  /* ---- typing ------------------------------------------------------- */
  const SHORTCUTS = [
    { pattern: /^#\s$/, type: 'heading', extra: { level: 1 } },
    { pattern: /^##\s$/, type: 'heading', extra: { level: 2 } },
    { pattern: /^###\s$/, type: 'heading', extra: { level: 3 } },
    { pattern: /^[-*+]\s$/, type: 'bullet' },
    { pattern: /^1[.)]\s$/, type: 'ordered' },
    { pattern: /^\[\]\s$/, type: 'todo', extra: { checked: false } },
    { pattern: /^\[ \]\s$/, type: 'todo', extra: { checked: false } },
    { pattern: /^>\s$/, type: 'quote' },
    { pattern: /^```\s?$/, type: 'code', extra: { language: '' } },
    { pattern: /^---\s$/, type: 'divider' },
  ];

  surface.addEventListener('compositionstart', () => {
    composing = true;
  });
  surface.addEventListener('compositionend', () => {
    composing = false;
    emit();
  });

  surface.addEventListener('input', () => {
    if (composing) return;
    const block = currentBlock();
    if (block && (block.dataset.type === 'paragraph' || block.dataset.type === 'heading')) {
      const text = block.textContent.replace(/\u200b/g, '');
      const shortcut = SHORTCUTS.find((entry) => entry.pattern.test(text));
      if (shortcut) {
        // The element stays; only its type changes, so the caret stays in it.
        block.textContent = '';
        retype(block, shortcut.type, shortcut.extra || {});
        placeCaret(block, true);
        snapshot();
        if (onChange) onChange(value());
        return;
      }
    }
    emit();
  });

  surface.addEventListener('keydown', (event) => {
    const meta = event.metaKey || event.ctrlKey;
    if (meta && event.key.toLowerCase() === 's') {
      event.preventDefault();
      if (onSave) onSave();
      return;
    }
    if (meta && event.key.toLowerCase() === 'z') {
      event.preventDefault();
      if (event.shiftKey) redo();
      else undo();
      return;
    }
    if (meta && event.key.toLowerCase() === 'y') {
      event.preventDefault();
      redo();
      return;
    }
    if (meta && event.key.toLowerCase() === 'b') {
      event.preventDefault();
      wrapSelection('**');
      return;
    }
    if (meta && event.key.toLowerCase() === 'i') {
      event.preventDefault();
      wrapSelection('*');
      return;
    }
    if (event.key === 'Enter' && !event.shiftKey) {
      const block = currentBlock();
      if (!block) return;
      if (block.dataset.type === 'code') {
        event.preventDefault();
        document.execCommand('insertText', false, '\n');
        return;
      }
      if (block.dataset.type === 'table') return; // let the browser move cells
      event.preventDefault();
      splitBlock(block);
      return;
    }
    if (event.key === 'Backspace') {
      const block = currentBlock();
      if (
        block &&
        caretAtStart(block) &&
        surface.children.length > 1 &&
        ['bullet', 'ordered', 'todo', 'quote', 'heading'].includes(block.dataset.type)
      ) {
        event.preventDefault();
        retype(block, 'paragraph');
        placeCaret(block, true);
        snapshot();
        if (onChange) onChange(value());
      }
    }
  });

  function splitBlock(block) {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return;
    const range = selection.getRangeAt(0);
    const tail = range.cloneRange();
    tail.selectNodeContents(block);
    tail.setStart(range.endContainer, range.endOffset);
    const after = tail.extractContents();
    const next = blockElement('paragraph');
    next.append(after);
    block.after(next);
    placeCaret(next, true);
    // An empty list line ends the list.
    if (
      ['bullet', 'ordered', 'todo', 'quote'].includes(block.dataset.type) &&
      !blockText(block).trim()
    ) {
      retype(block, 'paragraph');
    }
    snapshot();
    if (onChange) onChange(value());
  }

  /* ---- inline formatting -------------------------------------------- */
  function selectionText() {
    const selection = window.getSelection();
    return selection ? selection.toString() : '';
  }

  function wrapSelection(marker) {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return;
    if (selection.isCollapsed) {
      document.execCommand('insertText', false, `${marker}${marker}`);
      emit();
      return;
    }
    const text = selectionText();
    if (!text) return;
    document.execCommand('insertText', false, `${marker}${text}${marker}`);
    emit();
  }

  function applyInline(kind) {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return;
    const range = selection.getRangeAt(0);
    if (range.collapsed) {
      const placeholders = {
        bold: 'bold text',
        italic: 'italic text',
        strike: 'struck text',
        code: 'code',
        link: 'link text',
      };
      document.execCommand('insertText', false, placeholders[kind] || 'text');
      if (kind === 'link') {
        wrapSelection('');
        document.execCommand('insertText', false, '');
      }
    }
    const commands = { bold: 'bold', italic: 'italic', strike: 'strikeThrough' };
    if (commands[kind]) {
      document.execCommand(commands[kind]);
      emit();
      return;
    }
    if (kind === 'code') {
      wrapSelection('`');
      return;
    }
    if (kind === 'link') {
      const text = selectionText() || 'link text';
      document.execCommand('insertText', false, `[${text}](https://)`);
      emit();
    }
  }

  /* ---- paste -------------------------------------------------------- */
  surface.addEventListener('paste', (event) => {
    const text = event.clipboardData?.getData('text/plain');
    if (text == null) return;
    event.preventDefault();
    const normalized = text.replace(/\r\n?/g, '\n').replace(/\u00a0/g, ' ');
    document.execCommand('insertText', false, normalized);
    emit();
  });

  surface.addEventListener('click', (event) => {
    const anchor = event.target.closest?.('a');
    if (!anchor || !onNavigateLink) return;
    const href = anchor.getAttribute('href') || '';
    const wiki = href.startsWith('#wiki:');
    if (!wiki && anchor.dataset.internal !== '1') return;
    event.preventDefault();
    onNavigateLink(wiki ? decodeURIComponent(href.slice(6)) : href, anchor.textContent || '');
  });

  /* ---- toolbar (bottom, fixed) -------------------------------------- */
  const TOOLS = [
    { id: 'h1', label: 'H1', title: 'Heading 1', run: () => setBlockType('heading', { level: 1 }) },
    { id: 'h2', label: 'H2', title: 'Heading 2', run: () => setBlockType('heading', { level: 2 }) },
    { id: 'h3', label: 'H3', title: 'Heading 3', run: () => setBlockType('heading', { level: 3 }) },
    { id: 'bold', label: 'B', title: 'Bold (Ctrl/Cmd+B)', run: () => applyInline('bold') },
    { id: 'italic', label: 'I', title: 'Italic (Ctrl/Cmd+I)', run: () => applyInline('italic') },
    { id: 'strike', label: 'S', title: 'Strikethrough', run: () => applyInline('strike') },
    { id: 'code', label: '</>', title: 'Inline code', run: () => applyInline('code') },
    { id: 'link', label: '🔗', title: 'Link', run: () => applyInline('link') },
    { id: 'image', label: '🖼', title: 'Image', run: () => (onRequestImage ? onRequestImage() : null) },
    { id: 'ul', label: '•', title: 'Bulleted list', run: () => setBlockType('bullet') },
    { id: 'ol', label: '1.', title: 'Numbered list', run: () => setBlockType('ordered') },
    { id: 'todo', label: '☑', title: 'To-do', run: () => setBlockType('todo', { checked: false }) },
    { id: 'quote', label: '❝', title: 'Quote', run: () => setBlockType('quote') },
    { id: 'codeblock', label: '{ }', title: 'Code block', run: () => setBlockType('code', { language: '' }) },
    { id: 'table', label: '▦', title: 'Table', run: () => insertTable() },
    { id: 'divider', label: '―', title: 'Divider', run: () => insertDivider() },
    { id: 'undo', label: '↶', title: 'Undo (Ctrl/Cmd+Z)', run: () => undo() },
    { id: 'redo', label: '↷', title: 'Redo (Ctrl/Cmd+Shift+Z)', run: () => redo() },
  ];

  for (const tool of TOOLS) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'live-md-btn';
    button.textContent = tool.label;
    button.title = tool.title;
    button.setAttribute('aria-label', tool.title);
    button.dataset.tool = tool.id;
    button.disabled = readOnly;
    button.addEventListener('mousedown', (event) => event.preventDefault());
    button.addEventListener('click', () => {
      tool.run();
      surface.focus();
    });
    toolbar.append(button);
  }

  function setBlockType(type, extra = {}) {
    const block = currentBlock();
    if (!block) return;
    if (block.dataset.type === 'table' || block.dataset.type === 'image') return;
    retype(block, type, extra);
    placeCaret(block, false);
    snapshot();
    if (onChange) onChange(value());
  }

  function insertBlock(block) {
    const block_element = currentBlock();
    const element = renderBlock(block);
    if (block_element) block_element.after(element);
    else surface.append(element);
    const paragraph = blockElement('paragraph');
    element.after(paragraph);
    placeCaret(paragraph, true);
    snapshot();
    if (onChange) onChange(value());
  }

  function insertTable() {
    insertBlock({ type: 'table', header: ['Column 1', 'Column 2'], rows: [['', '']] });
  }

  function insertDivider() {
    insertBlock({ type: 'divider' });
  }

  function insertImage(markdownPath, alt = '') {
    const block = currentBlock() || surface.lastElementChild;
    const element = renderBlock({ type: 'image', alt, src: markdownPath });
    if (block) block.after(element);
    else surface.append(element);
    snapshot();
    if (onChange) onChange(value());
  }

  function insert(text) {
    if (!text) return;
    const block = currentBlock() || surface.lastElementChild;
    if (block) {
      block.append(document.createTextNode(text));
      emit();
      return;
    }
    const paragraph = blockElement('paragraph');
    paragraph.textContent = text;
    surface.append(paragraph);
    emit();
  }

  setValue(initial);

  return {
    element: root,
    surface,
    getValue: value,
    setValue: (text) => setValue(text),
    focus: () => surface.focus(),
    insert,
    insertImage,
    undo,
    redo,
    toolbar,
    isLive: true,
  };
}
