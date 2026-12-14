/**
 * Search results.
 *
 * Each hit shows what matched, where it lives, and the excerpt the server
 * built with `<mark>` around the words. The markup is inserted with
 * innerHTML because it comes from the server's own snippet function, and every
 * other field is set with textContent.
 */

import { formatDate, formatBytes } from '../utils/format.js';

function hitRow(hit, { onOpen, onTagClick }) {
  const li = document.createElement('li');
  li.className = 'hit';
  li.dataset.id = hit.id;

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'hit-main';
  button.addEventListener('click', () => onOpen(hit));

  const head = document.createElement('div');
  head.className = 'hit-head';

  const icon = document.createElement('span');
  icon.className = 'hit-icon';
  icon.textContent = hit.is_page ? '▤' : hit.kind === 'folder' ? '▸' : '▪';
  icon.setAttribute('aria-hidden', 'true');

  const title = document.createElement('span');
  title.className = 'hit-title';
  if (hit.title_snippet && hit.title_snippet.includes('<mark>')) {
    title.innerHTML = hit.title_snippet;
  } else {
    title.textContent = hit.title;
  }

  const path = document.createElement('span');
  path.className = 'hit-path';
  path.textContent = hit.rel_path;

  head.append(icon, title, path);

  const snippet = document.createElement('p');
  snippet.className = 'hit-snippet';
  if (hit.snippet) {
    snippet.innerHTML = hit.snippet;
  } else {
    snippet.textContent = 'Matched the name or path.';
    snippet.classList.add('hit-snippet-muted');
  }

  const meta = document.createElement('p');
  meta.className = 'hit-meta';
  const bits = [];
  if (hit.kind === 'folder') bits.push('Folder');
  else if (hit.ext) bits.push(hit.ext.replace('.', '').toUpperCase());
  if (hit.size_bytes) bits.push(formatBytes(hit.size_bytes));
  if (hit.modified_at) bits.push(`edited ${formatDate(hit.modified_at)}`);
  meta.textContent = bits.join(' · ');

  button.append(head, snippet, meta);
  li.append(button);
  return li;
}

export function renderSearchResults(container, { search, onOpen, onPage, busy }) {
  container.textContent = '';

  if (search.status === 'idle') {
    const box = document.createElement('div');
    box.className = 'state';
    const heading = document.createElement('h3');
    heading.textContent = 'Search the whole Vault';
    const text = document.createElement('p');
    text.textContent =
      'Type in the search box above. Fono looks in titles, Markdown and text content, CSV cells, tags and paths.';
    box.append(heading, text);
    container.append(box);
    return;
  }

  if (search.status === 'loading') {
    const box = document.createElement('div');
    box.className = 'state';
    box.textContent = 'Searching…';
    container.append(box);
    return;
  }

  if (search.status === 'error') {
    const box = document.createElement('div');
    box.className = 'state state-error';
    const heading = document.createElement('h3');
    heading.textContent = 'The search did not run';
    const text = document.createElement('p');
    text.textContent = search.error;
    box.append(heading, text);
    container.append(box);
    return;
  }

  const summary = document.createElement('p');
  summary.className = 'search-summary';
  const total = search.pagination ? search.pagination.total : search.results.length;
  summary.textContent = `${total} result${total === 1 ? '' : 's'} for “${search.q}” · ${search.tookMs} ms · query ${search.match}`;
  container.append(summary);

  if (!search.results.length) {
    const box = document.createElement('div');
    box.className = 'state';
    const heading = document.createElement('h3');
    heading.textContent = 'Nothing matched';
    const text = document.createElement('p');
    text.textContent = 'Try fewer words, or clear a filter.';
    box.append(heading, text);
    container.append(box);
    return;
  }

  const list = document.createElement('ul');
  list.className = 'hit-list';
  for (const hit of search.results) {
    list.append(hitRow(hit, { onOpen }));
  }
  container.append(list);

  if (search.pagination && search.pagination.total_pages > 1) {
    const pager = document.createElement('div');
    pager.className = 'search-pager';
    const prev = document.createElement('button');
    prev.type = 'button';
    prev.className = 'btn';
    prev.textContent = 'Previous';
    prev.disabled = !search.pagination.has_previous || busy;
    prev.addEventListener('click', () => onPage(search.pagination.page - 1));
    const info = document.createElement('span');
    info.className = 'selection-note';
    info.textContent = `Page ${search.pagination.page} of ${search.pagination.total_pages}`;
    const next = document.createElement('button');
    next.type = 'button';
    next.className = 'btn';
    next.textContent = 'Next';
    next.disabled = !search.pagination.has_more || busy;
    next.addEventListener('click', () => onPage(search.pagination.page + 1));
    pager.append(prev, info, next);
    container.append(pager);
  }
}
