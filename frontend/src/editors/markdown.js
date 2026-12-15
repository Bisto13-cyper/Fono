/**
 * A small Markdown renderer for the live preview.
 *
 * Why it exists: the app has no build step and must work offline, so a
 * Markdown library cannot be pulled from a CDN or bundled without adding a
 * bundler. This renderer covers what the specification asks a page to support -
 * headings, lists, checklists, tables, links, images, fenced code, quotes,
 * rules, bold/italic/code/strike - and it escapes every character that came
 * from the file, so raw HTML in a page is shown as text instead of running.
 *
 * Not supported on purpose: inline HTML, footnotes, definition lists, math.
 * Anything it does not understand is rendered as plain text.
 */

const ESCAPE_MAP = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
};

export function escapeHtml(text) {
  return String(text).replace(/[&<>"']/g, (char) => ESCAPE_MAP[char]);
}

/** Only these URL shapes are turned into links. Everything else is shown as text. */
export function safeUrl(raw) {
  const url = String(raw || '').trim();
  if (!url) return null;
  if (/^(https?:|mailto:)/i.test(url)) return url;
  if (url.startsWith('#') || url.startsWith('/') || url.startsWith('./') || url.startsWith('../')) {
    return url;
  }
  // A bare relative path such as assets/logo.png or Notes/Ideas.md
  if (!/^[a-z][a-z0-9+.-]*:/i.test(url)) return url;
  return null;
}

function inline(text, ctx) {
  const codes = [];
  let working = String(text).replace(/`([^`]+)`/g, (_match, code) => {
    codes.push(code);
    return `\u0000${codes.length - 1}\u0000`;
  });

  working = escapeHtml(working);

  // Images before links: ![alt](src)
  working = working.replace(/!\[([^\]]*)\]\(([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\)/g, (match, alt, src) => {
    const url = safeUrl(src);
    if (!url) return match;
    const resolved = ctx.assetUrl ? ctx.assetUrl(url) : url;
    return `<img src="${escapeHtml(resolved)}" alt="${alt}" loading="lazy">`;
  });

  // Wiki links first: [[Ideas]] or [[Ideas|my label]].
  working = working.replace(/\[\[([^\]|]+)(?:\|([^\]]+))?\]\]/g, (match, target, label) => {
    const clean = String(target).trim();
    if (!clean) return match;
    const text = label ? label.trim() : clean;
    return `<a href="#wiki:${encodeURIComponent(clean)}" data-internal="1" class="wiki-link">${escapeHtml(
      text,
    )}</a>`;
  });

  working = working.replace(/\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\)/g, (match, label, href) => {
    const url = safeUrl(href);
    if (!url) return match;
    const external = /^https?:/i.test(url);
    // A link that points inside the Vault is marked so the preview can open it
    // in Fono instead of navigating the browser away from the app.
    const internal = !external && !url.startsWith('#');
    const attrs = external
      ? ' target="_blank" rel="noreferrer noopener"'
      : internal
        ? ' data-internal="1"'
        : '';
    return `<a href="${escapeHtml(url)}"${attrs}>${label}</a>`;
  });

  working = working.replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, (_match, prefix, url) => {
    return `${prefix}<a href="${url}" target="_blank" rel="noreferrer noopener">${url}</a>`;
  });

  working = working.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  working = working.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  working = working.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
  working = working.replace(/(^|[^_])_([^_\n]+)_/g, '$1<em>$2</em>');
  working = working.replace(/~~([^~]+)~~/g, '<del>$1</del>');

  return working.replace(/\u0000(\d+)\u0000/g, (_match, index) => {
    return `<code>${escapeHtml(codes[Number(index)])}</code>`;
  });
}

function splitTableRow(line) {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

function isTableDivider(line) {
  return /^\s*\|?[\s:-]*-[\s|:-]*\|?\s*$/.test(line) && line.includes('-');
}

export function renderMarkdown(source, options = {}) {
  const ctx = { assetUrl: options.assetUrl };
  let text = String(source == null ? '' : source).replace(/\r\n?/g, '\n');
  // A YAML frontmatter block is metadata, not page text: the preview hides it
  // and the page panel shows the tags it contains.
  if (text.startsWith('---\n')) {
    const close = text.indexOf('\n---', 3);
    if (close !== -1) {
      const after = text.indexOf('\n', close + 4);
      text = after === -1 ? '' : text.slice(after + 1);
    }
  }
  const lines = text.split('\n');
  const out = [];
  let index = 0;

  const paragraph = [];
  const flushParagraph = () => {
    if (!paragraph.length) return;
    const text = paragraph.join('\n').trim();
    if (text) out.push(`<p>${inline(text, ctx).replace(/\n/g, '<br>')}</p>`);
    paragraph.length = 0;
  };

  while (index < lines.length) {
    const line = lines[index];

    // Fenced code
    const fence = line.match(/^\s*(```+|~~~+)\s*([\w+-]*)\s*$/);
    if (fence) {
      flushParagraph();
      const marker = fence[1];
      const language = fence[2] || '';
      const body = [];
      index += 1;
      while (index < lines.length && !lines[index].trim().startsWith(marker)) {
        body.push(lines[index]);
        index += 1;
      }
      index += 1;
      const cls = language ? ` class="language-${escapeHtml(language)}"` : '';
      out.push(`<pre><code${cls}>${escapeHtml(body.join('\n'))}</code></pre>`);
      continue;
    }

    // Heading
    const heading = line.match(/^(#{1,6})\s+(.*)$/);
    if (heading) {
      flushParagraph();
      const level = heading[1].length;
      out.push(`<h${level}>${inline(heading[2].trim(), ctx)}</h${level}>`);
      index += 1;
      continue;
    }

    // Horizontal rule
    if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(line)) {
      flushParagraph();
      out.push('<hr>');
      index += 1;
      continue;
    }

    // Table
    if (line.includes('|') && index + 1 < lines.length && isTableDivider(lines[index + 1])) {
      flushParagraph();
      const header = splitTableRow(line);
      index += 2;
      const rows = [];
      while (index < lines.length && lines[index].includes('|') && lines[index].trim() !== '') {
        rows.push(splitTableRow(lines[index]));
        index += 1;
      }
      const head = header.map((cell) => `<th>${inline(cell, ctx)}</th>`).join('');
      const body = rows
        .map(
          (row) =>
            `<tr>${row.map((cell) => `<td>${inline(cell, ctx)}</td>`).join('')}</tr>`,
        )
        .join('');
      out.push(`<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`);
      continue;
    }

    // Blockquote
    if (/^\s*>\s?/.test(line)) {
      flushParagraph();
      const body = [];
      while (index < lines.length && /^\s*>\s?/.test(lines[index])) {
        body.push(lines[index].replace(/^\s*>\s?/, ''));
        index += 1;
      }
      out.push(`<blockquote>${renderMarkdown(body.join('\n'), options)}</blockquote>`);
      continue;
    }

    // Lists (unordered, ordered, checklists)
    const listMatch = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
    if (listMatch) {
      flushParagraph();
      const ordered = /\d/.test(listMatch[2]);
      const items = [];
      let baseIndent = listMatch[1].length;
      while (index < lines.length) {
        const current = lines[index].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
        if (!current) break;
        if (current[1].length < baseIndent) break;
        if (current[1].length > baseIndent) {
          // Nested list: render the rest recursively.
          const nested = [];
          while (index < lines.length) {
            const inner = lines[index].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
            if (!inner || inner[1].length <= baseIndent) break;
            nested.push(lines[index].slice(baseIndent + 2));
            index += 1;
          }
          if (items.length) {
            items[items.length - 1].children = renderMarkdown(nested.join('\n'), options);
          }
          continue;
        }
        let content = current[3];
        let marker = '';
        const check = content.match(/^\[( |x|X)\]\s+(.*)$/);
        if (check) {
          const checked = check[1].toLowerCase() === 'x';
          marker = `<input type="checkbox" disabled${checked ? ' checked' : ''}> `;
          content = check[2];
        }
        items.push({ html: `${marker}${inline(content, ctx)}`, children: '' });
        index += 1;
      }
      const tag = ordered ? 'ol' : 'ul';
      const cls = items.some((item) => item.html.startsWith('<input')) ? ' class="checklist"' : '';
      const rendered = items
        .map((item) => `<li>${item.html}${item.children || ''}</li>`)
        .join('');
      out.push(`<${tag}${cls}>${rendered}</${tag}>`);
      continue;
    }

    if (line.trim() === '') {
      flushParagraph();
      index += 1;
      continue;
    }

    paragraph.push(line);
    index += 1;
  }

  flushParagraph();
  return out.join('\n');
}
