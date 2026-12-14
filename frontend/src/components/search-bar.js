/**
 * The global search bar and its filters.
 *
 * Typing runs a search after a short pause; Enter runs it immediately. The
 * filters are plain buttons and selects so they work on a phone as well as a
 * desktop, and each one shows the current choice in its label.
 */

const TYPE_LABELS = {
  markdown: 'Markdown',
  csv: 'CSV',
  html: 'HTML',
};

const MODIFIED_LABELS = {
  week: 'Last 7 days',
  month: 'Last 30 days',
  year: 'Last year',
};

export function createSearchBar({
  host,
  filtersHost,
  onSearch,
  onClear,
  onFilters,
  getFilters,
  getFolderName,
}) {
  host.textContent = '';
  filtersHost.textContent = '';

  const form = document.createElement('form');
  form.className = 'search-form';
  form.setAttribute('role', 'search');

  const input = document.createElement('input');
  input.type = 'search';
  input.className = 'search-input';
  input.id = 'global-search';
  input.placeholder = 'Search titles, text, tags and paths';
  input.setAttribute('aria-label', 'Search this Vault');
  input.autocomplete = 'off';
  input.spellcheck = false;

  const submit = document.createElement('button');
  submit.type = 'submit';
  submit.className = 'btn btn-primary search-submit';
  submit.textContent = 'Search';

  form.append(input, submit);
  host.append(form);

  let timer = null;
  input.addEventListener('input', () => {
    if (timer) window.clearTimeout(timer);
    const value = input.value;
    if (!value.trim()) {
      onClear();
      return;
    }
    timer = window.setTimeout(() => onSearch(value), 320);
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      input.value = '';
      onClear();
      input.blur();
    }
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (timer) window.clearTimeout(timer);
    if (input.value.trim()) onSearch(input.value);
  });

  const renderFilters = () => {
    const filters = getFilters();
    filtersHost.textContent = '';
    filtersHost.hidden = false;

    const chip = (label, active, onClick, title) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = `chip${active ? ' chip-active' : ''}`;
      button.textContent = label;
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
      if (title) button.title = title;
      button.addEventListener('click', onClick);
      filtersHost.append(button);
      return button;
    };

    const inFolderLabel = filters.inFolder && getFolderName() ? `In ${getFolderName()}` : 'This folder';
    chip(inFolderLabel, Boolean(filters.inFolder), () => onFilters({ inFolder: !filters.inFolder }), 'Limit to the folder you are viewing');

    const type = document.createElement('select');
    type.className = 'chip-select';
    type.setAttribute('aria-label', 'File type');
    for (const [value, label] of [['', 'Any type'], ...Object.entries(TYPE_LABELS)]) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      option.selected = (filters.type || '') === value;
      type.append(option);
    }
    type.addEventListener('change', () => onFilters({ type: type.value || null }));
    filtersHost.append(type);

    const modified = document.createElement('select');
    modified.className = 'chip-select';
    modified.setAttribute('aria-label', 'Modified date');
    for (const [value, label] of [['', 'Any time'], ...Object.entries(MODIFIED_LABELS)]) {
      const option = document.createElement('option');
      option.value = value;
      option.textContent = label;
      option.selected = (filters.modifiedSince || '') === value;
      modified.append(option);
    }
    modified.addEventListener('change', () => onFilters({ modifiedSince: modified.value || null }));
    filtersHost.append(modified);

    if (filters.tag) {
      chip(`#${filters.tag}`, true, () => onFilters({ tag: null }), 'Remove the tag filter');
    }
  };

  renderFilters();

  return {
    focus: () => input.focus(),
    setValue: (value) => {
      input.value = value;
    },
    renderFilters,
  };
}
