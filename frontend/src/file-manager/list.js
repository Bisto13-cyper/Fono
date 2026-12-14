/** The file list: sortable columns, selection, and a per-row action menu. */

import { formatBytes, formatDate, typeLabel, fileKindLabel } from '../utils/format.js';
import { showMenu } from '../components/menu.js';

const COLUMNS = [
  { key: 'name', label: 'Name', className: 'col-name' },
  { key: 'type', label: 'Type', className: 'col-type' },
  { key: 'size', label: 'Size', className: 'col-size' },
  { key: 'modified', label: 'Modified', className: 'col-modified' },
];

function rowActionsFor(item) {
  const actions = [];
  actions.push({ key: 'open', label: item.kind === 'folder' ? 'Open folder' : 'Open' });
  actions.push({ key: 'rename', label: 'Rename' });
  actions.push({ key: 'move', label: 'Move to…' });
  actions.push({ key: 'copy', label: 'Copy to…' });
  actions.push({ key: 'delete', label: 'Delete to Trash', danger: true });
  return actions;
}

export function renderFileList(container, options) {
  const { items, sort, order, selectionId, onSelect, onOpen, onSort, onAction } = options;

  const shell = document.createElement('div');
  shell.className = 'list-shell';
  const scroll = document.createElement('div');
  scroll.className = 'list-scroll';

  const table = document.createElement('table');
  table.className = 'file-list';

  const thead = document.createElement('thead');
  const headRow = document.createElement('tr');
  for (const column of COLUMNS) {
    const th = document.createElement('th');
    th.scope = 'col';
    th.className = column.className;
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'sort-btn';
    const isActive = sort === column.key;
    if (isActive) {
      button.setAttribute('aria-sort', order === 'asc' ? 'ascending' : 'descending');
    }
    button.textContent = column.label;
    const arrow = document.createElement('span');
    arrow.className = 'sort-arrow';
    arrow.setAttribute('aria-hidden', 'true');
    button.append(arrow);
    button.addEventListener('click', () => onSort(column.key));
    th.append(button);
    headRow.append(th);
  }
  const actionsHead = document.createElement('th');
  actionsHead.scope = 'col';
  actionsHead.className = 'cell-actions';
  const srOnly = document.createElement('span');
  srOnly.className = 'visually-hidden';
  srOnly.textContent = 'Actions';
  actionsHead.append(srOnly);
  headRow.append(actionsHead);
  thead.append(headRow);

  const tbody = document.createElement('tbody');
  for (const item of items) {
    const tr = document.createElement('tr');
    tr.tabIndex = 0;
    tr.dataset.id = item.id;
    tr.setAttribute('aria-selected', item.id === selectionId ? 'true' : 'false');
    tr.addEventListener('click', () => onSelect(item));
    tr.addEventListener('dblclick', () => onOpen(item));
    tr.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') {
        event.preventDefault();
        onOpen(item);
      }
    });

    const nameCell = document.createElement('td');
    nameCell.className = 'col-name';
    const nameWrap = document.createElement('div');
    nameWrap.className = 'cell-name';
    const icon = document.createElement('span');
    icon.className = 'type-icon';
    icon.dataset.kind = item.kind;
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = typeLabel(item);
    const name = document.createElement('span');
    name.className = 'name-text';
    name.textContent = item.name;
    name.title = item.rel_path;
    nameWrap.append(icon, name);
    if (item.is_folder_index) {
      const badge = document.createElement('span');
      badge.className = 'badge badge-page';
      badge.textContent = 'index';
      nameWrap.append(badge);
    }
    nameCell.append(nameWrap);

    const typeCell = document.createElement('td');
    typeCell.className = 'cell-muted col-type';
    typeCell.textContent = fileKindLabel(item);

    const sizeCell = document.createElement('td');
    sizeCell.className = 'cell-muted col-size';
    sizeCell.textContent = item.kind === 'folder' ? '—' : formatBytes(item.size_bytes);

    const modifiedCell = document.createElement('td');
    modifiedCell.className = 'cell-muted col-modified';
    modifiedCell.textContent = formatDate(item.modified_at);

    const actionsCell = document.createElement('td');
    actionsCell.className = 'cell-actions';
    const menuButton = document.createElement('button');
    menuButton.type = 'button';
    menuButton.className = 'row-menu-btn';
    menuButton.setAttribute('aria-label', `Actions for ${item.name}`);
    menuButton.setAttribute('aria-haspopup', 'menu');
    menuButton.textContent = '⋮';
    menuButton.addEventListener('click', (event) => {
      event.stopPropagation();
      onSelect(item);
      showMenu(
        menuButton,
        rowActionsFor(item).map((action) => ({
          label: action.label,
          danger: action.danger,
          onSelect: () => onAction(action.key, item),
        })),
      );
    });
    actionsCell.append(menuButton);

    tr.append(nameCell, typeCell, sizeCell, modifiedCell, actionsCell);
    tbody.append(tr);
  }

  table.append(thead, tbody);
  scroll.append(table);
  shell.append(scroll);
  container.textContent = '';
  container.append(shell);
}
