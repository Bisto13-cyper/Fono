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

/** Split a document into blocks. Toggles and callouts hold blocks of their own. */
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
    const consumed = readBlock(lines, index);
    if (consumed.block) blocks.push(consumed.block);
    index = consumed.next;
  }
  return blocks;
}

/**
 * One block, starting at `index`. Returns the block and the next line to read.
 *
 * `<details>` is read with a depth counter, so a toggle inside a toggle keeps
 * its own body instead of ending the outer one.
 */
function readBlock(lines, index) {
  const line = lines[index];
  const trimmed = line.trim();

  if (trimmed === '') return { block: null, next: index + 1 };

  if (/^<details(\s|>|$)/i.test(trimmed)) {
    // Find the matching close, counting nested <details> so an inner toggle
    // does not end the outer one.
    let depth = 0;
    let cursor = index;
    for (; cursor < lines.length; cursor += 1) {
      const current = lines[cursor];
      depth += (current.match(/<details(\s|>|$)/gi) || []).length;
      depth -= (current.match(/<\/details>/gi) || []).length;
      if (depth <= 0) break;
    }
    // The inner lines stay exactly as written, so nested markup survives; only
    // the summary line is lifted out to become the toggle's title.
    const inner = lines.slice(index + 1, Math.min(cursor, lines.length));
    let summary = '';
    const bodyLines = [];
    let summaryDone = false;
    inner.forEach((current) => {
      const match = current.match(/^\s*<summary>(.*?)<\/summary>\s*$/i);
      if (match && !summaryDone) {
        summary = match[1];
        summaryDone = true;
        return;
      }
      bodyLines.push(current);
    });
    return {
      block: {
        type: 'toggle',
        summary: summary.trim(),
        children: parseBlocks(bodyLines.join('\n')),
      },
      next: cursor + 1,
    };
  }

  const fence = trimmed.match(/^(`{3,}|~{3,})\s*([\w+#.-]*)\s*$/);
  if (fence) {
    const marker = fence[1][0];
    const language = fence[2] || '';
    const body = [];
    index += 1;
    while (index < lines.length && !lines[index].trim().startsWith(marker.repeat(3))) {
      body.push(lines[index]);
      index += 1;
    }
    return { block: { type: 'code', language, text: body.join('\n') }, next: index + 1 };
  }

  if (trimmed.startsWith('$$')) {
    const body = [];
    let cursor = index;
    if (trimmed !== '$$' && trimmed.endsWith('$$') && trimmed.length > 4) {
      return { block: { type: 'math', text: trimmed.slice(2, -2).trim() }, next: index + 1 };
    }
    if (trimmed === '$$') {
      cursor += 1;
      while (cursor < lines.length && lines[cursor].trim() !== '$$') {
        body.push(lines[cursor]);
        cursor += 1;
      }
      return { block: { type: 'math', text: body.join('\n') }, next: cursor + 1 };
    }
    return { block: { type: 'paragraph', text: line }, next: index + 1 };
  }

  const heading = trimmed.match(/^(#{1,6})\s+(.*)$/);
  if (heading) {
    const level = heading[1].length;
    if (level <= 3) {
      return { block: { type: 'heading', level, text: heading[2] }, next: index + 1 };
    }
    return { block: { type: 'raw', text: line }, next: index + 1 };
  }

  if (/^\s*([-*_])\1{2,}\s*$/.test(trimmed)) {
    return { block: { type: 'divider' }, next: index + 1 };
  }

  if (/^\[toc\]$/i.test(trimmed)) {
    return { block: { type: 'toc' }, next: index + 1 };
  }

  if (/^\[\^[^\]]+\]:/.test(trimmed)) {
    const label = trimmed.match(/^\[\^([^\]]+)\]:(.*)$/);
    return {
      block: { type: 'footnote', label: label[1], text: label[2].trim() },
      next: index + 1,
    };
  }

  // A nested list item keeps its indentation, which is its depth.
  const indentMatch = line.match(/^( {2,})(.*)$/);
  const indentLevel = indentMatch ? Math.min(Math.floor(indentMatch[1].length / 2), 5) : 0;
  const listText = indentMatch ? indentMatch[2] : line;
  const listTrimmed = listText.trim();

  const todo = listTrimmed.match(/^[-*]\s+\[( |x|X)\]\s+(.*)$/);
  if (todo) {
    return {
      block: {
        type: 'todo',
        checked: todo[1].toLowerCase() === 'x',
        text: todo[2],
        level: indentLevel,
      },
      next: index + 1,
    };
  }

  const bullet = listTrimmed.match(/^[-*+]\s+(.*)$/);
  if (bullet) {
    return {
      block: { type: 'bullet', text: bullet[1], level: indentLevel },
      next: index + 1,
    };
  }

  const ordered = listTrimmed.match(/^(\d{1,9})[.)]\s+(.*)$/);
  if (ordered) {
    return {
      block: { type: 'ordered', text: ordered[2], level: indentLevel },
      next: index + 1,
    };
  }

  if (indentMatch) {
    // Other indented content is kept verbatim rather than guessed at.
    return { block: { type: 'raw', text: line }, next: index + 1 };
  }

  // A callout is a blockquote whose first line names its kind: > [!note] Title.
  const callout = trimmed.match(/^>\s*\[!(\w+)\]\s*(.*)$/);
  if (callout) {
    const body = [callout[2]];
    let cursor = index + 1;
    while (cursor < lines.length && /^>\s?/.test(lines[cursor].trim())) {
      body.push(lines[cursor].trim().replace(/^>\s?/, ''));
      cursor += 1;
    }
    return {
      block: { type: 'callout', kind: callout[1].toLowerCase(), title: body[0], lines: body.slice(1) },
      next: cursor,
    };
  }

  if (/^>\s?/.test(trimmed)) {
    return { block: { type: 'quote', text: trimmed.replace(/^>\s?/, '') }, next: index + 1 };
  }

  if (/^\|.*\|\s*$/.test(trimmed)) {
    const rows = [];
    let cursor = index;
    while (cursor < lines.length && /^\s*\|.*\|\s*$/.test(lines[cursor])) {
      rows.push(splitRow(lines[cursor]));
      cursor += 1;
    }
    if (rows.length >= 2 && rows[1].every((cell) => /^:?-{2,}:?$/.test(cell.trim()))) {
      const align = rows[1].map((cell) => {
        const value = cell.trim();
        if (value.startsWith(':') && value.endsWith(':')) return 'center';
        if (value.endsWith(':')) return 'right';
        if (value.startsWith(':')) return 'left';
        return '';
      });
      return {
        block: { type: 'table', header: rows[0], align, rows: rows.slice(2) },
        next: cursor,
      };
    }
    return {
      block: { type: 'raw', text: rows.map((row) => `| ${row.join(' | ')} |`).join('\n') },
      next: cursor,
    };
  }

  const image = trimmed.match(/^!\[([^\]]*)\]\(([^)\s]+?)(?:\s+"([^"]*)")?\)$/);
  if (image) {
    return {
      block: { type: 'image', alt: image[1], src: image[2], title: image[3] || '' },
      next: index + 1,
    };
  }

  // A line that is only a link is a bookmark, the way Notion shows it.
  const bookmark = trimmed.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
  if (bookmark) {
    return {
      block: { type: 'bookmark', title: bookmark[1], url: bookmark[2] },
      next: index + 1,
    };
  }

  if (/^:::/.test(trimmed)) {
    return { block: { type: 'raw', text: line }, next: index + 1 };
  }

  if (/^<[a-z!/]/i.test(trimmed)) {
    return { block: { type: 'raw', text: line }, next: index + 1 };
  }

  return { block: { type: 'paragraph', text: line }, next: index + 1 };
}

function splitRow(line) {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

/** Blocks back to Markdown. The inverse of parseBlocks for what it understands. */
export function serializeBlocks(blocks) {
  const out = [];
  const push = (lines) => {
    lines.forEach((line) => out.push(line));
  };

  blocks.forEach((block, position) => {
    switch (block.type) {
      case 'frontmatter':
        push([block.text]);
        break;
      case 'heading':
        push([`${'#'.repeat(block.level)} ${block.text}`]);
        break;
      case 'paragraph':
        push([block.text]);
        break;
      case 'bullet':
        push([`${'  '.repeat(block.level || 0)}- ${block.text}`]);
        break;
      case 'ordered':
        push([`${'  '.repeat(block.level || 0)}1. ${block.text}`]);
        break;
      case 'todo':
        push([`${'  '.repeat(block.level || 0)}- [${block.checked ? 'x' : ' '}] ${block.text}`]);
        break;
      case 'quote':
        push([`> ${block.text}`]);
        break;
      case 'callout':
        push([`> [!${block.kind}] ${block.title}`]);
        block.lines.forEach((line) => push([line ? `> ${line}` : '>']));
        break;
      case 'code':
        push(['```' + (block.language || ''), block.text, '```']);
        break;
      case 'math':
        push(['$$', block.text, '$$']);
        break;
      case 'divider':
        push(['---']);
        break;
      case 'toc':
        push(['[toc]']);
        break;
      case 'footnote':
        push([`[^${block.label}]: ${block.text}`]);
        break;
      case 'bookmark':
        push([`[${block.title}](${block.url})`]);
        break;
      case 'image':
        push([
          block.title
            ? `![${block.alt}](${block.src} "${block.title}")`
            : `![${block.alt}](${block.src})`,
        ]);
        break;
      case 'table': {
        push([`| ${block.header.join(' | ')} |`]);
        const aligns = block.header.map((_, column) => (block.align || [])[column] || '');
        push([
          `| ${aligns
            .map((value) =>
              value === 'center'
                ? ':---:'
                : value === 'right'
                  ? '---:'
                  : value === 'left'
                    ? ':---'
                    : '---',
            )
            .join(' | ')} |`,
        ]);
        block.rows.forEach((row) => push([`| ${row.join(' | ')} |`]));
        break;
      }
      case 'toggle': {
        push(['<details>', `<summary>${block.summary}</summary>`, '']);
        const inner = serializeBlocks(block.children || []).replace(/\n+$/, '');
        if (inner) inner.split('\n').forEach((line) => push([line]));
        push(['', '</details>']);
        break;
      }
      case 'raw':
      default:
        push([block.text]);
        break;
    }

    const next = blocks[position + 1];
    const listTypes = new Set(['bullet', 'ordered', 'todo']);
    if (!next) return;
    if (listTypes.has(block.type) && listTypes.has(next.type)) return;
    if (block.type === 'toggle') return; // the closing tag already ends it
    if (block.type === 'frontmatter') {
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
  let openToggles = null;



  /** Rebuild every table of contents from the headings now on the page. */
  function refreshTocs() {
    const headings = Array.from(surface.querySelectorAll('[data-type="heading"]'));
    surface.querySelectorAll('[data-type="toc"]').forEach((block) => {
      const list = block.querySelector('.lm-toc') || block.appendChild(document.createElement('ul'));
      list.className = 'lm-toc';
      list.textContent = '';
      if (!headings.length) {
        const empty = document.createElement('li');
        empty.className = 'lm-toc-empty';
        empty.textContent = 'No headings yet.';
        list.append(empty);
        return;
      }
      headings.forEach((heading) => {
        const item = document.createElement('li');
        item.dataset.level = heading.dataset.level || '1';
        item.textContent = heading.textContent || 'Untitled heading';
        item.addEventListener('mousedown', (event) => {
          event.preventDefault();
          heading.scrollIntoView({ block: 'center', behavior: 'smooth' });
        });
        list.append(item);
      });
    });
  }

  /* ---- toggles, anchors, highlighting ------------------------------- */
  const TOGGLE_KEY = 'fono.toggles.v1';

  function loadToggles() {
    try {
      const raw = window.localStorage.getItem(TOGGLE_KEY);
      return new Set(raw ? JSON.parse(raw) : []);
    } catch {
      return new Set();
    }
  }

  function rememberToggles() {
    try {
      window.localStorage.setItem(TOGGLE_KEY, JSON.stringify([...openToggles]));
    } catch {
      /* a full or blocked storage just means the state is not remembered */
    }
  }

  function toggleKey(summary) {
    return String(summary || '').trim().slice(0, 120);
  }

  function headingAnchor(text) {
    const slug = String(text || '')
      .toLowerCase()
      .replace(/[^\p{L}\p{N}\s-]/gu, '')
      .trim()
      .replace(/\s+/g, '-');
    return `h-${slug || 'section'}`;
  }

  const KEYWORDS = {
    js: 'await async break case catch class const continue default delete do else export extends finally for from function if import in instanceof let new of return static super switch this throw try typeof var void while yield',
    ts: 'await async break case catch class const continue default delete do else export extends finally for from function if import in instanceof interface let new of return static super switch this throw try type typeof var void while',
    py: 'and as assert async await break class continue def del elif else except False finally for from global if import in is lambda None nonlocal not or pass raise return True try while with yield',
    json: 'true false null',
    sql: 'select from where join left right inner outer group by order having limit offset insert into values update set delete create table index on as and or not null',
    css: 'important media supports keyframes from to',
    sh: 'if then else fi for do done while case esac function export local echo cd',
  };

  const HIGHLIGHT_LANGUAGES = new Set(['js', 'jsx', 'javascript', 'ts', 'tsx', 'typescript', 'py', 'python', 'json', 'sql', 'css', 'sh', 'bash', 'shell', 'html', 'xml', 'md', 'markdown']);

  function highlight(code, language) {
    const language_key = String(language || '').toLowerCase();
    const escaped = escapeHtml(code);
    if (!HIGHLIGHT_LANGUAGES.has(language_key)) return escaped;
    const words = KEYWORDS[language_key === 'javascript' ? 'js' : language_key === 'typescript' ? 'ts' : language_key === 'python' ? 'py' : language_key === 'bash' || language_key === 'shell' ? 'sh' : language_key] || '';
    const keywordSet = new Set(words.split(' ').filter(Boolean));
    // One pass over tokens: strings, comments, numbers, words. Everything is
    // escaped first, so the markup below cannot be injected by the code itself.
    return escaped.replace(
      /(&quot;[^&]*?&quot;|&#39;[^&]*?&#39;|`[^`]*`|\/\/[^\n]*|#[^\n]*|\b\d+(?:\.\d+)?\b|\b[A-Za-z_$][\w$]*\b)/g,
      (token) => {
        if (token.startsWith('&quot;') || token.startsWith('&#39;') || token.startsWith('`')) {
          return `<span class="tok-string">${token}</span>`;
        }
        if (token.startsWith('//') || token.startsWith('#')) {
          return `<span class="tok-comment">${token}</span>`;
        }
        if (/^\d/.test(token)) return `<span class="tok-number">${token}</span>`;
        if (keywordSet.has(token)) return `<span class="tok-keyword">${token}</span>`;
        return token;
      },
    );
  }

  // Loaded once the key constant above exists; a toggle's state outlives the page.
  openToggles = loadToggles();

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
    if (block.level) element.dataset.level = String(block.level);
    switch (block.type) {
      case 'heading':
        element.dataset.type = 'heading';
        element.dataset.level = String(block.level || 1);
        element.innerHTML = inlineToHtml(block.text || '');
        element.id = headingAnchor(block.text || '');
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
        // Highlighting is decoration: the text content is unchanged, so what
        // the editor reads back is exactly what was typed.
        element.innerHTML = highlight(block.text || '', block.language || '');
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
        caption.textContent = block.title || block.alt || '';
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
      case 'toggle': {
        element.dataset.type = 'toggle';
        const details = document.createElement('details');
        details.className = 'lm-toggle';
        details.open = openToggles.has(toggleKey(block.summary));
        const summary = document.createElement('summary');
        summary.setAttribute('dir', 'auto');
        summary.textContent = block.summary || 'Toggle';
        const body = document.createElement('div');
        body.className = 'lm-children';
        (block.children || []).forEach((child) => body.append(renderBlock(child)));
        if (!body.childNodes.length) body.append(renderBlock({ type: 'paragraph', text: '' }));
        details.append(summary, body);
        details.addEventListener('toggle', () => {
          if (details.open) openToggles.add(toggleKey(summary.textContent));
          else openToggles.delete(toggleKey(summary.textContent));
          rememberToggles();
        });
        element.append(details);
        break;
      }
      case 'callout': {
        element.dataset.type = 'callout';
        element.dataset.kind = block.kind || 'note';
        const head = document.createElement('p');
        head.className = 'lm-callout-title';
        head.textContent = block.title || block.kind || 'Note';
        element.append(head);
        (block.lines || []).forEach((line) => {
          const paragraph = document.createElement('p');
          paragraph.className = 'lm-callout-line';
          paragraph.innerHTML = inlineToHtml(line);
          element.append(paragraph);
        });
        break;
      }
      case 'toc': {
        element.dataset.type = 'toc';
        // Filled by refreshTocs() once every block is on the page: a table of
        // contents built while the page is still being appended only sees the
        // headings above it.
        const list = document.createElement('ul');
        list.className = 'lm-toc';
        element.append(list);
        break;
      }
      case 'toc-unused': {
        const list = document.createElement('ul');
        list.className = 'lm-toc';
        const headings = Array.from(surface.querySelectorAll('[data-type="heading"]'));
        headings.forEach((heading) => {
          const item = document.createElement('li');
          item.dataset.level = heading.dataset.level || '1';
          item.textContent = heading.textContent;
          item.addEventListener('mousedown', (event) => {
            event.preventDefault();
            heading.scrollIntoView({ block: 'center', behavior: 'smooth' });
          });
          list.append(item);
        });
        if (!headings.length) {
          const empty = document.createElement('li');
          empty.className = 'lm-toc-empty';
          empty.textContent = 'No headings yet.';
          list.append(empty);
        }
        element.append(list);
        break;
      }
      case 'math': {
        element.dataset.type = 'math';
        element.textContent = block.text || '';
        break;
      }
      case 'footnote': {
        element.dataset.type = 'footnote';
        const label = document.createElement('span');
        label.className = 'lm-footnote-label';
        label.textContent = `[^${block.label}]`;
        element.append(label, document.createTextNode(' ' + (block.text || '')));
        break;
      }
      case 'bookmark': {
        element.dataset.type = 'bookmark';
        const link = document.createElement('a');
        link.href = safeUrl(block.url) || '#';
        link.target = '_blank';
        link.rel = 'noreferrer noopener';
        link.contentEditable = 'false';
        link.className = 'lm-bookmark';
        const title = document.createElement('span');
        title.className = 'lm-bookmark-title';
        title.textContent = block.title || block.url || '';
        const host = document.createElement('span');
        host.className = 'lm-bookmark-host';
        try {
          host.textContent = new URL(block.url).hostname;
        } catch {
          host.textContent = block.url || '';
        }
        link.append(title, host);
        element.append(link);
        break;
      }
      case 'frontmatter': {
        // The page opens on its content. The block stays editable, one click
        // away, because those keys are how the page finds its Notion twin.
        element.dataset.type = 'frontmatter';
        const details = document.createElement('details');
        details.className = 'lm-frontmatter';
        const summary = document.createElement('summary');
        const keys = (block.text || '')
          .split('\n')
          .slice(1, -1)
          .map((line) => line.split(':')[0].trim())
          .filter(Boolean);
        summary.textContent = `Page details · ${keys.length ? keys.join(', ') : 'frontmatter'}`;
        const body = document.createElement('div');
        body.className = 'lm-frontmatter-body';
        body.textContent = block.text || '';
        details.append(summary, body);
        element.append(details);
        break;
      }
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

  /**
   * Direction is decided by the browser, per block.
   *
   * `dir="auto"` uses the first strong character of the element, so an Arabic
   * heading puts its colon on the left and an English sentence inside an Arabic
   * page keeps its own order. Deciding by letter count got "أفكار:" wrong,
   * because the count says nothing about which end the line starts at.
   */
  function applyDirection(element) {
    if (!element || !element.dataset) return;
    const type = element.dataset.type;
    if (type === 'table') {
      // A table has no direction of its own; each cell decides for itself.
      element.removeAttribute('dir');
      element.querySelectorAll('th, td').forEach((cell) => cell.setAttribute('dir', 'auto'));
      return;
    }
    if (['code', 'divider', 'image'].includes(type)) {
      element.removeAttribute('dir');
      return;
    }
    element.setAttribute('dir', 'auto');
  }

  function blockText(element) {
    const clone = element.cloneNode(true);
    clone.querySelectorAll('input[type="checkbox"], hr, img, table').forEach((node) => node.remove());
    return inlineFromNode(clone).replace(/\u200b/g, '').trim();
  }

  function blockFromElement(element) {
    const type = element.dataset.type || 'paragraph';
    if (type === 'divider') return { type: 'divider' };
    if (type === 'toc') return { type: 'toc' };
    if (type === 'toggle') {
      const details = element.querySelector('details');
      const summary = details?.querySelector('summary');
      const body = details?.querySelector('.lm-children');
      return {
        type: 'toggle',
        summary: (summary?.textContent || '').trim(),
        children: body ? Array.from(body.children).map(blockFromElement) : [],
      };
    }
    if (type === 'callout') {
      const lines = Array.from(element.querySelectorAll('.lm-callout-line')).map((line) =>
        inlineFromNode(line).trim(),
      );
      return {
        type: 'callout',
        kind: element.dataset.kind || 'note',
        title: (element.querySelector('.lm-callout-title')?.textContent || '').trim(),
        lines,
      };
    }
    if (type === 'math') return { type: 'math', text: element.textContent.replace(/\u200b/g, '') };
    if (type === 'footnote') {
      const label = element.querySelector('.lm-footnote-label')?.textContent || '[^1]';
      return {
        type: 'footnote',
        label: label.replace(/^\[\^|\]$/g, ''),
        text: element.textContent.replace(label, '').trim(),
      };
    }
    if (type === 'bookmark') {
      const link = element.querySelector('a');
      return {
        type: 'bookmark',
        title: link?.querySelector('.lm-bookmark-title')?.textContent || '',
        url: link?.getAttribute('href') || '',
      };
    }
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
        title: element.querySelector('.lm-caption')?.textContent || '',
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
        level: Number(element.dataset.level || 0),
      };
    }
    if (type === 'heading') {
      return {
        type: 'heading',
        level: Number(element.dataset.level || 1),
        text: blockText(element),
      };
    }
    if (type === 'frontmatter') {
      return {
        type: 'frontmatter',
        text: element.querySelector('.lm-frontmatter-body')?.textContent || '',
      };
    }
    if (type === 'raw') {
      return { type, text: element.textContent };
    }
    return { type, text: blockText(element), level: Number(element.dataset.level || 0) };
  }

  function blocksFromDom() {
    return Array.from(surface.children).map(blockFromElement);
  }

  function value() {
    return serializeBlocks(blocksFromDom());
  }

  function snapshot() {
    const text = value();
    const before = lastSnapshot;
    if (text !== lastSnapshot) {
      undoStack.push(lastSnapshot);
      if (undoStack.length > 100) undoStack.shift();
      redoStack.length = 0;
      lastSnapshot = text;
      if (before !== text) persistUndo();
    }
    return text;
  }

  function emit() {
    applyDirection(currentBlock());
    refreshTocs();
    const text = snapshot();
    if (onChange) onChange(text);
    return text;
  }

  function undo() {
    if (!undoStack.length) return;
    redoStack.push(value());
    lastSnapshot = undoStack.pop();
    setValue(lastSnapshot, { keepHistory: true });
    persistUndo();
    if (onChange) onChange(lastSnapshot);
  }

  function redo() {
    if (!redoStack.length) return;
    undoStack.push(value());
    lastSnapshot = redoStack.pop();
    setValue(lastSnapshot, { keepHistory: true });
    persistUndo();
    if (onChange) onChange(lastSnapshot);
  }

  function setValue(text, { keepHistory = false } = {}) {
    surface.textContent = '';
    const blocks = parseBlocks(text);
    const visible = blocks.length ? blocks : [{ type: 'paragraph', text: '' }];
    visible.forEach((block) => surface.append(renderBlock(block)));
    refreshTocs();
    if (!keepHistory) {
      lastSnapshot = text;
      undoStack.length = 0;
      redoStack.length = 0;
    }
  }

  /* ---- caret -------------------------------------------------------- */
  /** The table cell the caret sits in, or null when it is outside a table. */
  function cellUnderCaret(block) {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return null;
    let node = selection.anchorNode;
    if (node && node.nodeType === Node.TEXT_NODE) node = node.parentElement;
    while (node && node !== block) {
      if (node.nodeType === Node.ELEMENT_NODE && (node.tagName === 'TD' || node.tagName === 'TH')) return node;
      node = node.parentElement;
    }
    return null;
  }

  function currentBlock() {
    const selection = window.getSelection();
    if (!selection || !selection.rangeCount) return surface.lastElementChild;
    // Walk up to the nearest block, wherever it lives: the surface itself or
    // the body of a toggle.
    let node = selection.anchorNode;
    while (node && node !== surface) {
      if (node.nodeType === Node.ELEMENT_NODE && node.classList?.contains('lm-block')) return node;
      node = node.parentNode;
    }
    return surface.lastElementChild;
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
    if (slash) {
      const query = blockText(currentBlock()).trim();
      if (query.startsWith('/')) openSlash(query.slice(1));
      else closeSlash();
    }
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

    // Notion's own keys, where Notion has them.
    if (meta && event.altKey && /^[0-3]$/.test(event.key)) {
      event.preventDefault();
      const block = currentBlock();
      if (block) {
        if (event.key === '0') {
          retype(block, 'paragraph');
        } else {
          retype(block, 'heading', { level: Number(event.key) });
        }
        snapshot();
        if (onChange) onChange(value());
      }
      return;
    }
    if (meta && event.shiftKey && ['7', '8', '9', 'Q', 'K', 'M'].includes(event.key.toUpperCase())) {
      const key = event.key.toUpperCase();
      const block = currentBlock();
      if (block && (key === '7' || key === '8' || key === '9' || key === 'Q')) {
        event.preventDefault();
        retype(
          block,
          key === '7' ? 'ordered' : key === '8' ? 'bullet' : key === '9' ? 'todo' : 'quote',
        );
        snapshot();
        if (onChange) onChange(value());
        return;
      }
      if (key === 'K') {
        event.preventDefault();
        wrapSelection('[]');
        return;
      }
    }
    if (meta && event.key.toLowerCase() === 'f') {
      event.preventDefault();
      openFind();
      return;
    }
    if (meta && event.key.toLowerCase() === 'e') {
      event.preventDefault();
      wrapSelection('`');
      return;
    }
    if (slash) {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        moveSlash(event.key === 'ArrowDown' ? 1 : -1);
        return;
      }
      if (event.key === 'Enter') {
        const options = Array.from(slash.querySelectorAll('button'));
        if (options[slashIndex]) {
          event.preventDefault();
          options[slashIndex].dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
        }
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        closeSlash();
        return;
      }
    }
    if (event.key === '/' && !event.shiftKey) {
      const block = currentBlock();
      if (block && !blockText(block).trim()) {
        // Only an empty block opens the menu, so a URL is never eaten.
        event.preventDefault();
        openSlash('');
        return;
      }
    }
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
    if (event.key === 'Tab') {
      const block = currentBlock();
      if (block && block.dataset.type === 'table') {
        // Move between cells; a Tab in the last cell adds a row.
        const cells = Array.from(block.querySelectorAll('th, td'));
        const index = cells.indexOf(cellUnderCaret(block));
        event.preventDefault();
        if (index === -1 || (index === cells.length - 1 && !event.shiftKey)) {
          const body = block.querySelector('tbody');
          const width = block.querySelectorAll('tr')[0].children.length;
          const row = document.createElement('tr');
          for (let column = 0; column < width; column += 1) {
            const cell = document.createElement('td');
            cell.textContent = '';
            row.append(cell);
          }
          body.append(row);
          placeCaret(row.children[0], true);
        } else {
          const next = event.shiftKey ? cells[Math.max(0, index - 1)] : cells[index + 1] || cells[0];
          placeCaret(next, true);
        }
        snapshot();
        if (onChange) onChange(value());
        return;
      }
      if (block && ['bullet', 'ordered', 'todo'].includes(block.dataset.type)) {
        // Tab indents one level, Shift+Tab lifts one: the way a list behaves.
        event.preventDefault();
        const level = Math.max(0, Math.min(5, Number(block.dataset.level || 0) + (event.shiftKey ? -1 : 1)));
        block.dataset.level = String(level);
        if (!level) delete block.dataset.level;
        snapshot();
        if (onChange) onChange(value());
        return;
      }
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

  /* ---- HTML on the clipboard to Markdown --------------------------- */
  function htmlToBlocks(html) {
    const box = document.createElement('div');
    box.innerHTML = html;
    const blocks = [];

    const inlineOf = (node) => {
      let out = '';
      node.childNodes.forEach((child) => {
        if (child.nodeType === Node.TEXT_NODE) {
          out += child.nodeValue.replace(/\s+/g, ' ');
          return;
        }
        if (child.nodeType !== Node.ELEMENT_NODE) return;
        const tag = child.tagName.toLowerCase();
        const inner = inlineOf(child);
        if (tag === 'strong' || tag === 'b') out += `**${inner}**`;
        else if (tag === 'em' || tag === 'i') out += `*${inner}*`;
        else if (tag === 'del' || tag === 's' || tag === 'strike') out += `~~${inner}~~`;
        else if (tag === 'code') out += `\`${inner}\``;
        else if (tag === 'a' && child.getAttribute('href')) out += `[${inner}](${child.getAttribute('href')})`;
        else if (tag === 'br') out += '\n';
        else out += inner;
      });
      return out;
    };

    const walk = (node) => {
      node.childNodes.forEach((child) => {
        if (child.nodeType === Node.TEXT_NODE) {
          const text = child.nodeValue.replace(/\s+/g, ' ').trim();
          if (text) blocks.push({ type: 'paragraph', text });
          return;
        }
        if (child.nodeType !== Node.ELEMENT_NODE) return;
        const tag = child.tagName.toLowerCase();
        if (tag === 'h1' || tag === 'h2' || tag === 'h3') {
          blocks.push({ type: 'heading', level: Number(tag[1]), text: inlineOf(child).trim() });
        } else if (tag === 'p' || tag === 'div' || tag === 'section') {
          const text = inlineOf(child).trim();
          if (text) blocks.push({ type: 'paragraph', text });
          walk(child);
        } else if (tag === 'ul' || tag === 'ol') {
          Array.from(child.children).forEach((li) => {
            if (li.tagName.toLowerCase() !== 'li') return;
            const text = inlineOf(li).trim();
            const nested = li.querySelector('ul, ol');
            if (nested) nested.remove();
            blocks.push({
              type: tag === 'ol' ? 'ordered' : 'bullet',
              text: inlineOf(li).trim() || text,
              level: 0,
            });
          });
        } else if (tag === 'blockquote') {
          blocks.push({ type: 'quote', text: inlineOf(child).trim() });
        } else if (tag === 'pre') {
          blocks.push({ type: 'code', language: '', text: child.textContent.replace(/\n$/, '') });
        } else if (tag === 'table') {
          const rows = Array.from(child.querySelectorAll('tr')).map((row) =>
            Array.from(row.querySelectorAll('th, td')).map((cell) => inlineOf(cell).trim()),
          );
          if (rows.length) {
            blocks.push({ type: 'table', header: rows[0], align: [], rows: rows.slice(1) });
          }
        } else if (tag === 'hr') {
          blocks.push({ type: 'divider' });
        } else if (tag === 'img') {
          blocks.push({ type: 'image', alt: child.getAttribute('alt') || '', src: child.getAttribute('src') || '' });
        } else {
          walk(child);
        }
      });
    };

    walk(box);
    return blocks;
  }

  /* ---- find and replace -------------------------------------------- */
  let findBar = null;

  function findMatches(query) {
    if (!query) return [];
    const text = value();
    const matches = [];
    const lowered = text.toLowerCase();
    const needle = query.toLowerCase();
    let index = lowered.indexOf(needle);
    while (index !== -1) {
      matches.push(index);
      index = lowered.indexOf(needle, index + needle.length);
    }
    return matches;
  }

  function openFind() {
    if (findBar) {
      findBar.querySelector('input').focus();
      return;
    }
    findBar = document.createElement('div');
    findBar.className = 'lm-find';
    findBar.innerHTML = `
      <input type="search" placeholder="Find in page" aria-label="Find in page" />
      <input type="text" placeholder="Replace with" aria-label="Replace with" />
      <span class="lm-find-count" aria-live="polite">0</span>
      <button type="button" data-act="next">Next</button>
      <button type="button" data-act="replace">Replace</button>
      <button type="button" data-act="all">Replace all</button>
      <button type="button" data-act="close" aria-label="Close find">×</button>
    `;
    const [findInput, replaceInput] = findBar.querySelectorAll('input');
    const count = findBar.querySelector('.lm-find-count');

    const refresh = () => {
      const total = findMatches(findInput.value).length;
      count.textContent = `${total}`;
      count.dataset.empty = total ? 'false' : 'true';
    };

    const replaceOne = () => {
      const query = findInput.value;
      if (!query) return;
      const text = value();
      const at = text.toLowerCase().indexOf(query.toLowerCase());
      if (at === -1) return;
      const next = text.slice(0, at) + replaceInput.value + text.slice(at + query.length);
      setValue(next);
      emit();
      refresh();
    };

    const replaceAll = () => {
      const query = findInput.value;
      if (!query) return;
      const text = value();
      const pattern = new RegExp(query.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'gi');
      const next = text.replace(pattern, replaceInput.value);
      if (next !== text) {
        setValue(next);
        emit();
      }
      refresh();
    };

    findBar.addEventListener('click', (event) => {
      const action = event.target.closest('[data-act]')?.dataset.act;
      if (!action) return;
      event.preventDefault();
      if (action === 'next') {
        const matches = findMatches(findInput.value);
        if (!matches.length) return;
        // Scroll the first block that holds a match into view.
        const needle = findInput.value.toLowerCase();
        const block = Array.from(surface.children).find((element) =>
          element.textContent.toLowerCase().includes(needle),
        );
        block?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      } else if (action === 'replace') replaceOne();
      else if (action === 'all') replaceAll();
      else if (action === 'close') closeFind();
    });
    findInput.addEventListener('input', refresh);
    findBar.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeFind();
      }
    });
    root.insertBefore(findBar, surface);
    findInput.focus();
  }

  function closeFind() {
    if (findBar) {
      findBar.remove();
      findBar = null;
      surface.focus();
    }
  }

  /* ---- undo that survives a reload --------------------------------- */
  function storageKeyForUndo() {
    return `fono.undo.${window.location.pathname}.${surface.dataset.pageKey || 'page'}`;
  }

  function persistUndo() {
    try {
      window.sessionStorage.setItem(
        storageKeyForUndo(),
        JSON.stringify({ undo: undoStack.slice(-40), redo: redoStack.slice(-20), last: lastSnapshot }),
      );
    } catch {
      /* a blocked storage only means the history is this session's */
    }
  }

  function restoreUndo() {
    try {
      const raw = window.sessionStorage.getItem(storageKeyForUndo());
      if (!raw) return;
      const saved = JSON.parse(raw);
      if (Array.isArray(saved.undo)) undoStack.push(...saved.undo);
      if (Array.isArray(saved.redo)) redoStack.push(...saved.redo);
      if (typeof saved.last === 'string') lastSnapshot = saved.last;
    } catch {
      /* ignore a corrupt entry */
    }
  }

  /* ---- the slash menu ---------------------------------------------- */
  const SLASH_ITEMS = [
    { type: 'paragraph', label: 'Text', key: 'plain' },
    { type: 'heading', level: 1, label: 'Heading 1', key: '#' },
    { type: 'heading', level: 2, label: 'Heading 2', key: '##' },
    { type: 'heading', level: 3, label: 'Heading 3', key: '###' },
    { type: 'bullet', label: 'Bulleted list', key: '- ' },
    { type: 'ordered', label: 'Numbered list', key: '1. ' },
    { type: 'todo', label: 'To-do', key: '[] ' },
    { type: 'quote', label: 'Quote', key: '> ' },
    { type: 'callout', label: 'Callout', key: '[!note]' },
    { type: 'code', label: 'Code block', key: '```' },
    { type: 'toggle', label: 'Toggle', key: '<details>' },
    { type: 'table', label: 'Table', key: 'table' },
    { type: 'divider', label: 'Divider', key: '---' },
    { type: 'math', label: 'Math', key: '$$' },
    { type: 'toc', label: 'Table of contents', key: '[toc]' },
  ];

  let slash = null;
  let slashIndex = 0;

  function closeSlash() {
    if (slash) {
      slash.remove();
      slash = null;
    }
  }

  function openSlash(query = '') {
    const block = currentBlock();
    if (!block) return;
    closeSlash();
    const items = SLASH_ITEMS.filter((item) =>
      item.label.toLowerCase().includes(query.toLowerCase()),
    );
    if (!items.length) return;
    slashIndex = 0;
    slash = document.createElement('div');
    slash.className = 'lm-slash';
    slash.setAttribute('role', 'listbox');
    items.forEach((item, position) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.setAttribute('role', 'option');
      button.setAttribute('aria-selected', position === 0 ? 'true' : 'false');
      const label = document.createElement('span');
      label.textContent = item.label;
      const key = document.createElement('span');
      key.className = 'lm-slash-key';
      key.textContent = item.key;
      button.append(label, key);
      button.addEventListener('mousedown', (event) => {
        event.preventDefault();
        applySlashItem(item, block);
      });
      slash.append(button);
    });
    const rect = block.getBoundingClientRect();
    const host = surface.getBoundingClientRect();
    slash.style.left = `${Math.max(8, rect.left - host.left)}px`;
    slash.style.top = `${rect.bottom - host.top + 4}px`;
    block.append(slash);
  }

  function moveSlash(delta) {
    if (!slash) return;
    const options = Array.from(slash.querySelectorAll('button'));
    slashIndex = (slashIndex + delta + options.length) % options.length;
    options.forEach((option, position) => {
      option.setAttribute('aria-selected', position === slashIndex ? 'true' : 'false');
    });
    options[slashIndex].scrollIntoView({ block: 'nearest' });
  }

  function applySlashItem(item, block) {
    closeSlash();
    const text = blockText(block).replace(/\/.*$/, '').trim();
    block.textContent = '';
    retype(block, item.type, { level: item.level });
    if (item.type === 'toggle') {
      block.querySelector('summary').textContent = text || 'Toggle';
    } else if (item.type === 'code' || item.type === 'math') {
      fillBlock(block, { type: item.type, text: text, language: '' });
    } else if (item.type === 'table') {
      fillBlock(block, { type: 'table', header: ['Column', 'Column'], align: [], rows: [['', '']] });
    } else if (item.type === 'divider' || item.type === 'toc') {
      fillBlock(block, { type: item.type });
    } else if (item.type === 'callout') {
      fillBlock(block, { type: 'callout', kind: 'note', title: text || 'Note', lines: [] });
    } else {
      block.textContent = text;
    }
    placeCaret(block, true);
    snapshot();
    if (onChange) onChange(value());
  }

  /* ---- the block handle ------------------------------------------- */
  let handle = null;

  function showHandle(block) {
    if (!block || readOnly) return;
    if (!handle) {
      handle = document.createElement('button');
      handle.type = 'button';
      handle.className = 'lm-handle';
      handle.textContent = '⠿';
      handle.title = 'Move this block';
      handle.setAttribute('aria-label', 'Move this block');
      handle.addEventListener('mousedown', (event) => event.preventDefault());
      handle.addEventListener('click', () => {
        const target = handle.dataset.block;
        const element = target ? surface.querySelector(`[data-block-id="${target}"]`) : null;
        if (!element) return;
        const previous = element.previousElementSibling;
        if (previous) {
          surface.insertBefore(element, previous);
          snapshot();
          if (onChange) onChange(value());
        }
      });
      root.append(handle);
    }
    if (!block.dataset.blockId) {
      block.dataset.blockId = `b${Math.random().toString(36).slice(2, 9)}`;
    }
    const rect = block.getBoundingClientRect();
    const host = root.getBoundingClientRect();
    handle.dataset.block = block.dataset.blockId;
    handle.style.left = `${Math.max(2, rect.left - host.left - 24)}px`;
    handle.style.top = `${rect.top - host.top + 2}px`;
    handle.hidden = false;
  }

  surface.addEventListener('mouseover', (event) => {
    const block = event.target.closest?.('.lm-block');
    if (block && surface.contains(block)) showHandle(block);
  });

  surface.addEventListener('mouseleave', () => {
    if (handle) handle.hidden = true;
  });

  surface.addEventListener('paste', (event) => {
    const html = event.clipboardData?.getData('text/html');
    const text = event.clipboardData?.getData('text/plain');
    if (text == null && html == null) return;
    event.preventDefault();

    // A web page on the clipboard brings its structure, never its styling: the
    // HTML is read for headings, lists, tables, quotes and code, and everything
    // else is dropped.
    if (html && /<(h[1-3]|ul|ol|table|blockquote|pre|hr)\b/i.test(html)) {
      const blocks = htmlToBlocks(html);
      if (blocks.length) {
        const block = currentBlock();
        const anchor = block || surface.lastElementChild;
        const target = anchor && !blockText(anchor).trim() ? anchor : blockElement('paragraph');
        if (target !== anchor) anchor?.after(target);
        const [first, ...rest] = blocks;
        fillBlock(target, first);
        let cursor = target;
        rest.forEach((entry) => {
          const element = renderBlock(entry);
          cursor.after(element);
          cursor = element;
        });
        placeCaret(cursor, false);
        snapshot();
        if (onChange) onChange(value());
        return;
      }
    }

    const normalized = String(text ?? '').replace(/\r\n?/g, '\n').replace(/\u00a0/g, ' ');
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
  restoreUndo();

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
