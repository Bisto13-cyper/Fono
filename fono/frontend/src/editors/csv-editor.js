/**
 * CSV table editor.
 *
 * Row 0 is treated as the header row, which is what makes a spreadsheet feel
 * like a table. Everything else is data. Cells are textareas so a field that
 * contains a newline can be read and edited without being flattened, and the
 * file is written back with `serializeCsv`, which quotes exactly the fields
 * that need it.
 */

import { normalizeRows, parseCsv, serializeCsv } from './csv.js';
import { showMenu } from '../components/menu.js';

export function createCsvEditor({ initial = '', onChange, onSave }) {
  const parsed = parseCsv(initial);
  const state = {
    rows: parsed.rows.length ? normalizeRows(parsed.rows) : [['Column 1']],
    delimiter: parsed.delimiter,
    hadBom: parsed.hadBom,
    filter: '',
    sort: null, // { column, direction }
    // Columns hidden from the grid. This is a view setting: the file keeps
    // every column, and "Show all" brings them back.
    hidden: new Set(),
    columnFilter: '',
  };

  const element = document.createElement('div');
  element.className = 'csv-editor';

  const toolbar = document.createElement('div');
  toolbar.className = 'csv-toolbar';

  const gridWrap = document.createElement('div');
  gridWrap.className = 'csv-grid-wrap';
  const table = document.createElement('table');
  table.className = 'csv-grid';
  gridWrap.append(table);

  const status = document.createElement('p');
  status.className = 'editor-status';

  element.append(toolbar, gridWrap, status);

  const button = (label, onClick, { primary = false, title = '' } = {}) => {
    const el = document.createElement('button');
    el.type = 'button';
    el.className = `btn${primary ? ' btn-primary' : ''}`;
    el.textContent = label;
    if (title) el.title = title;
    el.addEventListener('click', onClick);
    return el;
  };

  const fileInput = document.createElement('input');
  fileInput.type = 'file';
  fileInput.accept = '.csv,text/csv,text/plain';
  fileInput.hidden = true;
  fileInput.addEventListener('change', async () => {
    const file = fileInput.files && fileInput.files[0];
    if (!file) return;
    const text = await file.text();
    const imported = parseCsv(text);
    state.rows = normalizeRows(imported.rows.length ? imported.rows : [['Column 1']]);
    state.delimiter = imported.delimiter;
    state.hadBom = imported.hadBom;
    state.sort = null;
    render();
    emit();
    status.textContent = `Imported ${state.rows.length - 1} row(s) from ${file.name}`;
    fileInput.value = '';
  });

  toolbar.append(
    button('Add row', () => {
      state.rows.push(new Array(columnCount()).fill(''));
      render();
      emit();
    }),
    button('Add column', () => {
      state.rows = state.rows.map((row) => [...row, '']);
      state.rows[0][state.rows[0].length - 1] = `Column ${columnCount()}`;
      render();
      emit();
    }),
    button('Import CSV', () => fileInput.click()),
    button('Export CSV', () => download()),
    fileInput,
  );

  const filterInput = document.createElement('input');
  filterInput.type = 'search';
  filterInput.className = 'csv-filter';
  filterInput.placeholder = 'Filter rows…';
  filterInput.setAttribute('aria-label', 'Filter rows');
  filterInput.addEventListener('input', () => {
    state.filter = filterInput.value.trim().toLowerCase();
    render();
  });
  toolbar.append(filterInput);

  const columnBar = document.createElement('div');
  columnBar.className = 'csv-column-bar';
  columnBar.setAttribute('role', 'group');
  columnBar.setAttribute('aria-label', 'Show or hide columns');
  element.insertBefore(columnBar, gridWrap);

  function columnCount() {
    return Math.max(1, state.rows[0] ? state.rows[0].length : 1);
  }

  function visibleRowIndexes() {
    const indexes = [];
    for (let i = 1; i < state.rows.length; i += 1) {
      if (!state.filter) {
        indexes.push(i);
        continue;
      }
      const row = state.rows[i];
      if (row.some((cell) => String(cell).toLowerCase().includes(state.filter))) {
        indexes.push(i);
      }
    }
    return indexes;
  }

  function emit(notify = true) {
    const text = serializeCsv(state.rows, { delimiter: state.delimiter });
    if (notify) onChange(text);
  }

  function download() {
    const text = serializeCsv(state.rows, { delimiter: state.delimiter });
    const blob = new Blob([state.hadBom ? `\ufeff${text}` : text], {
      type: 'text/csv;charset=utf-8',
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = 'table.csv';
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
    status.textContent = 'Exported a copy as table.csv';
  }

  function sortBy(column, direction) {
    const body = state.rows.slice(1);
    const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
    body.sort((a, b) => {
      const left = String(a[column] ?? '');
      const right = String(b[column] ?? '');
      const result = collator.compare(left, right);
      return direction === 'desc' ? -result : result;
    });
    state.rows = [state.rows[0], ...body];
    state.sort = { column, direction };
    render();
    emit();
  }

  function render() {
    table.textContent = '';
    const columns = columnCount();

    const thead = document.createElement('thead');
    const headRow = document.createElement('tr');
    const corner = document.createElement('th');
    corner.className = 'csv-corner';
    corner.textContent = '#';
    headRow.append(corner);

    for (let column = 0; column < columns; column += 1) {
      if (state.hidden.has(column)) continue;
      const th = document.createElement('th');
      const cellWrap = document.createElement('div');
      cellWrap.className = 'csv-head-cell';

      const input = document.createElement('input');
      input.type = 'text';
      input.value = state.rows[0][column] ?? '';
      input.className = 'csv-head-input';
      input.setAttribute('aria-label', `Column ${column + 1} name`);
      input.addEventListener('input', () => {
        state.rows[0][column] = input.value;
        emit();
      });
      cellWrap.append(input);

      const menu = document.createElement('button');
      menu.type = 'button';
      menu.className = 'row-menu-btn csv-col-menu';
      menu.textContent = '⋮';
      menu.setAttribute('aria-label', `Column ${column + 1} actions`);
      menu.addEventListener('click', (event) => {
        event.stopPropagation();
        showMenu(menu, [
          { label: 'Sort A → Z', onSelect: () => sortBy(column, 'asc') },
          { label: 'Sort Z → A', onSelect: () => sortBy(column, 'desc') },
          'separator',
          {
            label: 'Insert column left',
            onSelect: () => {
              state.rows = state.rows.map((row, index) => {
                const next = [...row];
                next.splice(column, 0, index === 0 ? `Column ${columns + 1}` : '');
                return next;
              });
              render();
              emit();
            },
          },
          {
            label: 'Insert column right',
            onSelect: () => {
              state.rows = state.rows.map((row, index) => {
                const next = [...row];
                next.splice(column + 1, 0, index === 0 ? `Column ${columns + 1}` : '');
                return next;
              });
              render();
              emit();
            },
          },
          {
            label: 'Move column left',
            disabled: column === 0,
            onSelect: () => moveColumn(column, -1),
          },
          {
            label: 'Move column right',
            disabled: column === columns - 1,
            onSelect: () => moveColumn(column, 1),
          },
          'separator',
          {
            label: 'Hide this column',
            disabled: columns - state.hidden.size <= 1,
            onSelect: () => {
              state.hidden.add(column);
              render();
            },
          },
          'separator',
          {
            label: 'Delete column',
            danger: true,
            disabled: columns === 1,
            onSelect: () => {
              state.rows = state.rows.map((row) => row.filter((_, i) => i !== column));
              render();
              emit();
            },
          },
        ]);
      });
      cellWrap.append(menu);
      th.append(cellWrap);
      headRow.append(th);
    }
    thead.append(headRow);
    table.append(thead);

    const tbody = document.createElement('tbody');
    const indexes = visibleRowIndexes();
    for (const rowIndex of indexes) {
      const tr = document.createElement('tr');

      const indexCell = document.createElement('td');
      indexCell.className = 'csv-row-index';
      const rowMenu = document.createElement('button');
      rowMenu.type = 'button';
      rowMenu.className = 'row-menu-btn';
      rowMenu.textContent = '⋮';
      rowMenu.setAttribute('aria-label', `Row ${rowIndex} actions`);
      rowMenu.addEventListener('click', (event) => {
        event.stopPropagation();
        showMenu(rowMenu, [
          {
            label: 'Insert row above',
            onSelect: () => {
              state.rows.splice(rowIndex, 0, new Array(columns).fill(''));
              render();
              emit();
            },
          },
          {
            label: 'Insert row below',
            onSelect: () => {
              state.rows.splice(rowIndex + 1, 0, new Array(columns).fill(''));
              render();
              emit();
            },
          },
          {
            label: 'Move row up',
            disabled: rowIndex <= 1,
            onSelect: () => moveRow(rowIndex, -1),
          },
          {
            label: 'Move row down',
            disabled: rowIndex >= state.rows.length - 1,
            onSelect: () => moveRow(rowIndex, 1),
          },
          'separator',
          {
            label: 'Delete row',
            danger: true,
            onSelect: () => {
              state.rows.splice(rowIndex, 1);
              if (state.rows.length === 0) state.rows = [new Array(columns).fill('')];
              render();
              emit();
            },
          },
        ]);
      });
      indexCell.append(rowMenu);
      tr.append(indexCell);

      for (let column = 0; column < columns; column += 1) {
        if (state.hidden.has(column)) continue;
        const td = document.createElement('td');
        const cell = document.createElement('textarea');
        cell.className = 'csv-cell';
        cell.rows = 1;
        cell.value = state.rows[rowIndex][column] ?? '';
        cell.setAttribute('aria-label', `Row ${rowIndex}, ${state.rows[0][column] || `column ${column + 1}`}`);
        cell.addEventListener('input', () => {
          state.rows[rowIndex][column] = cell.value;
          autoGrow(cell);
          emit();
        });
        cell.addEventListener('keydown', (event) => {
          if (event.key === 'Tab') {
            event.preventDefault();
            const cells = Array.from(table.querySelectorAll('textarea.csv-cell'));
            const position = cells.indexOf(cell);
            const next = cells[position + (event.shiftKey ? -1 : 1)];
            if (next) next.focus();
          }
          if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 's') {
            event.preventDefault();
            if (onSave) onSave();
          }
        });
        autoGrow(cell);
        td.append(cell);
        tr.append(td);
      }
      tbody.append(tr);
    }
    table.append(tbody);

    // scrollHeight is only reliable once the table is laid out.
    window.requestAnimationFrame(() => {
      table.querySelectorAll('textarea.csv-cell').forEach(autoGrow);
    });

    columnBar.textContent = '';
    const label = document.createElement('span');
    label.className = 'csv-column-label';
    label.textContent = 'Columns:';
    columnBar.append(label);
    for (let column = 0; column < columns; column += 1) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = `chip${state.hidden.has(column) ? '' : ' chip-active'}`;
      chip.textContent = state.rows[0][column] || `Column ${column + 1}`;
      chip.setAttribute('aria-pressed', state.hidden.has(column) ? 'false' : 'true');
      chip.title = state.hidden.has(column) ? 'Hidden: click to show' : 'Shown: click to hide';
      chip.disabled = !state.hidden.has(column) && columns - state.hidden.size <= 1;
      chip.addEventListener('click', () => {
        if (state.hidden.has(column)) state.hidden.delete(column);
        else state.hidden.add(column);
        render();
      });
      columnBar.append(chip);
    }
    if (state.hidden.size) {
      const showAll = document.createElement('button');
      showAll.type = 'button';
      showAll.className = 'btn btn-ghost csv-show-all';
      showAll.textContent = 'Show all';
      showAll.addEventListener('click', () => {
        state.hidden.clear();
        render();
      });
      columnBar.append(showAll);
    }

    const hiddenNote = state.hidden.size ? ` · ${state.hidden.size} column(s) hidden` : '';
    const filterNote = state.filter
      ? ` · filter shows ${indexes.length} of ${state.rows.length - 1}`
      : '';
    status.textContent = `${state.rows.length - 1} row(s) · ${columns} column(s)${hiddenNote}${filterNote} · delimiter "${state.delimiter === '\t' ? 'tab' : state.delimiter}"${
      state.filter ? ` · filtered` : ''
    }`;
  }

  /** Grow a cell to its content so a multi-line field is never clipped. */
  function autoGrow(cell) {
    cell.style.height = 'auto';
    cell.style.height = `${Math.max(34, Math.min(cell.scrollHeight, 200))}px`;
  }

  function moveColumn(column, delta) {
    const target = column + delta;
    if (target < 0 || target >= columnCount()) return;
    state.rows = state.rows.map((row) => {
      const next = [...row];
      [next[column], next[target]] = [next[target], next[column]];
      return next;
    });
    render();
    emit();
  }

  function moveRow(rowIndex, delta) {
    const target = rowIndex + delta;
    if (target < 1 || target >= state.rows.length) return;
    const rows = state.rows.slice();
    [rows[rowIndex], rows[target]] = [rows[target], rows[rowIndex]];
    state.rows = rows;
    render();
    emit();
  }

  render();
  // Draw the initial table without telling the panel the file was edited.
  emit(false);

  return {
    element,
    getValue: () => serializeCsv(state.rows, { delimiter: state.delimiter }),
    focus: () => {
      const first = table.querySelector('textarea.csv-cell');
      if (first) first.focus();
    },
  };
}
