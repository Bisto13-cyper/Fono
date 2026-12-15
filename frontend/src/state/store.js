/** A tiny observable store. Views subscribe; actions call setState. */

const listeners = new Set();

export const state = {
  ready: false,
  vault: null,
  mode: 'files', // 'files' | 'search' | 'trash' | 'integrations' | 'graph' | 'backups'
  editorOpen: false,
  dataVersion: 0,
  folderId: null, // null means the Vault root
  folder: null,
  breadcrumbs: [],
  items: [],
  pagination: null,
  sort: 'name',
  order: 'asc',
  page: 1,
  pageSize: 25,
  selectionId: null,
  status: 'idle', // 'idle' | 'loading' | 'ready' | 'error'
  error: null,
  trash: { items: [], pagination: null, retentionDays: 30, status: 'idle', error: null },
  search: {
    q: '',
    filters: { tag: null, type: null, inFolder: false, modifiedSince: null },
    results: [],
    pagination: null,
    match: '',
    tookMs: 0,
    status: 'idle',
    error: null,
  },
  library: {
    favorites: [],
    recent: [],
    tags: [],
    templates: [],
    status: 'idle',
    error: null,
  },
  index: { status: null, watcher: null },
  integrations: { status: null, jobs: [], choices: null, error: null },
  graph: { data: null, error: null, focusId: null },
  backups: { data: null, error: null },
  dashboard: { sections: ['favorites', 'recent', 'tags', 'index'] },
  page: null, // the open page's metadata, backlinks and subpages
  busy: false,
};

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setState(patch) {
  Object.assign(state, patch);
  for (const listener of listeners) listener(state);
}

export function selectedItem() {
  if (!state.selectionId) return null;
  return state.items.find((item) => item.id === state.selectionId) || null;
}

const PREF_KEY = 'fono.prefs.v1';

export function loadPrefs() {
  try {
    const raw = window.localStorage.getItem(PREF_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return typeof parsed === 'object' && parsed ? parsed : {};
  } catch {
    return {};
  }
}

export function savePrefs(patch) {
  try {
    const next = { ...loadPrefs(), ...patch };
    window.localStorage.setItem(PREF_KEY, JSON.stringify(next));
  } catch {
    /* storage may be disabled; preferences are a convenience only */
  }
}
