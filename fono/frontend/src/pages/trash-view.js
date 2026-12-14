/** Trash view: what was deleted, where it came from, and how to get it back. */

import { formatBytes, formatDate } from '../utils/format.js';

export function renderTrash(container, { items, onRestore, onPurge }) {
  const shell = document.createElement('div');
  shell.className = 'list-shell';
  const scroll = document.createElement('div');
  scroll.className = 'list-scroll';

  const table = document.createElement('table');
  table.className = 'file-list';
  table.innerHTML = `
    <thead>
      <tr>
        <th scope="col" class="col-name">Item</th>
        <th scope="col" class="col-type">Original location</th>
        <th scope="col" class="col-size">Size</th>
        <th scope="col" class="col-modified">Deleted</th>
        <th scope="col" class="cell-actions"><span class="visually-hidden">Actions</span></th>
      </tr>
    </thead>
  `;

  const tbody = document.createElement('tbody');
  for (const entry of items) {
    const tr = document.createElement('tr');

    const nameCell = document.createElement('td');
    nameCell.className = 'col-name';
    const wrap = document.createElement('div');
    wrap.className = 'cell-name';
    const icon = document.createElement('span');
    icon.className = 'type-icon';
    icon.dataset.kind = entry.kind;
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = entry.kind === 'folder' ? 'DIR' : 'FILE';
    const name = document.createElement('span');
    name.className = 'name-text';
    name.textContent = entry.name;
    wrap.append(icon, name);
    if (entry.expired) {
      const badge = document.createElement('span');
      badge.className = 'badge';
      badge.textContent = 'expired';
      wrap.append(badge);
    }
    if (!entry.payload_present) {
      const badge = document.createElement('span');
      badge.className = 'badge';
      badge.textContent = 'missing';
      wrap.append(badge);
    }
    nameCell.append(wrap);

    const pathCell = document.createElement('td');
    pathCell.className = 'cell-muted col-type';
    pathCell.textContent = entry.original_rel_path;

    const sizeCell = document.createElement('td');
    sizeCell.className = 'cell-muted col-size';
    sizeCell.textContent = formatBytes(entry.size_bytes);

    const deletedCell = document.createElement('td');
    deletedCell.className = 'cell-muted col-modified';
    deletedCell.textContent = formatDate(entry.deleted_at);

    const actionsCell = document.createElement('td');
    actionsCell.className = 'cell-actions';
    const restore = document.createElement('button');
    restore.type = 'button';
    restore.className = 'btn btn-ghost';
    restore.textContent = 'Restore';
    restore.disabled = !entry.payload_present;
    restore.addEventListener('click', () => onRestore(entry));
    const purge = document.createElement('button');
    purge.type = 'button';
    purge.className = 'btn btn-ghost';
    purge.style.color = 'var(--danger)';
    purge.textContent = 'Delete forever';
    purge.addEventListener('click', () => onPurge(entry));
    actionsCell.append(restore, purge);

    tr.append(nameCell, pathCell, sizeCell, deletedCell, actionsCell);
    tbody.append(tr);
  }

  table.append(tbody);
  scroll.append(table);
  shell.append(scroll);
  container.textContent = '';
  container.append(shell);
}
