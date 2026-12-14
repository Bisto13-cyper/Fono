/**
 * Data loading and mutations.
 *
 * Views never call the API directly for writes: they call an action, and the
 * action refreshes the list and the tree through one hook set by app.js.
 */

import { api } from '../api/client.js';
import { state, setState, loadPrefs, savePrefs } from './store.js';

// The dashboard remembers which sections it shows.
export { loadPrefs, savePrefs };

let refreshHook = async () => {};

export function setRefreshHook(fn) {
  refreshHook = fn;
}

export async function bootstrap() {
  try {
    const health = await api.health();
    if (!health.vault_configured) {
      setState({ ready: true, vault: null, status: 'idle' });
      return;
    }
    const vault = await api.getVault();
    const prefs = loadPrefs();
    setState({
      ready: true,
      vault,
      sort: prefs.sort || 'name',
      order: prefs.order || 'asc',
      pageSize: prefs.pageSize || 25,
    });
    await loadFiles({ folderId: prefs.folderId ?? null, page: 1 });
  } catch (error) {
    setState({
      ready: true,
      vault: null,
      status: 'error',
      error: error.message || 'Fono could not start.',
    });
  }
}

export async function openVault(path) {
  setState({ busy: true, error: null });
  try {
    const data = await api.openVault(path);
    setState({ busy: false, vault: data.vault, mode: 'files' });
    await loadFiles({ folderId: null, page: 1 });
    return data;
  } catch (error) {
    setState({ busy: false, error: error.message });
    throw error;
  }
}

export async function closeVault() {
  await api.closeVault();
  setState({
    vault: null,
    items: [],
    breadcrumbs: [],
    pagination: null,
    folderId: null,
    selectionId: null,
    status: 'idle',
    mode: 'files',
  });
  savePrefs({ folderId: null });
}

export async function loadFiles({
  folderId = state.folderId,
  page = 1,
  sort = state.sort,
  order = state.order,
  pageSize = state.pageSize,
} = {}) {
  setState({
    mode: 'files',
    status: 'loading',
    error: null,
    folderId,
    page,
    sort,
    order,
    pageSize,
  });
  try {
    const data = await api.listFiles({
      folder_id: folderId || undefined,
      page,
      page_size: pageSize,
      sort,
      order,
    });
    const resolvedFolderId = data.folder.rel_path === '' ? null : data.folder.id;
    setState({
      status: 'ready',
      dataVersion: state.dataVersion + 1,
      items: data.items,
      pagination: data.pagination,
      folder: data.folder,
      breadcrumbs: data.breadcrumbs,
      folderId: resolvedFolderId,
      selectionId: null,
    });
    savePrefs({ folderId: resolvedFolderId, sort, order, pageSize });
  } catch (error) {
    if (folderId && error.status === 404) {
      // The remembered folder no longer exists; fall back to the Vault root.
      return loadFiles({ folderId: null, page: 1, sort, order, pageSize });
    }
    setState({ status: 'error', error: error.message, items: [], pagination: null });
  }
}

export async function loadTrash(page = 1) {
  setState({ mode: 'trash', status: 'loading', error: null, selectionId: null });
  try {
    const data = await api.listTrash({ page, page_size: state.pageSize });
    setState({
      mode: 'trash',
      status: 'ready',
      dataVersion: state.dataVersion + 1,
      trash: {
        items: data.items,
        pagination: data.pagination,
        retentionDays: data.retention_days,
        status: 'ready',
        error: null,
      },
      pagination: data.pagination,
      page,
    });
  } catch (error) {
    setState({
      mode: 'trash',
      status: 'error',
      error: error.message,
      trash: { ...state.trash, items: [], status: 'error', error: error.message },
    });
  }
}

export async function rescan() {
  const data = await api.rescan();
  await refreshHook();
  return data.scan;
}

// -- mutations ------------------------------------------------------------
export async function createFile({ folderId, name, content = '' }) {
  const item = await api.createFile({ folder_id: folderId || undefined, name, content });
  await refreshHook();
  return item;
}

export async function createFolder({ parentId, name }) {
  const item = await api.createFolder({ parent_id: parentId || undefined, name });
  await refreshHook();
  return item;
}

export async function renameItem(itemId, name) {
  const item = await api.renameItem(itemId, name);
  await refreshHook();
  return item;
}

export async function moveItem(itemId, destinationFolderId) {
  const item = await api.moveItem(itemId, destinationFolderId);
  await refreshHook();
  return item;
}

export async function copyItem(itemId, destinationFolderId) {
  const item = await api.copyItem(itemId, destinationFolderId);
  await refreshHook();
  return item;
}

export async function deleteItem(itemId) {
  const entry = await api.deleteItem(itemId);
  await refreshHook();
  return entry;
}

export async function restoreTrash(trashId) {
  const item = await api.restoreTrash(trashId);
  await refreshHook();
  return item;
}

export async function purgeTrash(trashId) {
  const result = await api.purgeTrash(trashId);
  await loadTrash(state.page);
  return result;
}

export async function purgeExpired() {
  const result = await api.purgeExpired();
  await loadTrash(1);
  return result;
}

// -- phase 3: search ------------------------------------------------------
const TYPE_MAP = {
  markdown: 'md',
  csv: 'csv',
  html: 'html',
  other: null,
};

function modifiedSinceValue(choice) {
  if (!choice) return undefined;
  const days = { week: 7, month: 30, year: 365 }[choice];
  if (!days) return undefined;
  const date = new Date(Date.now() - days * 24 * 60 * 60 * 1000);
  return date.toISOString().slice(0, 10);
}

export async function search(query, { page = 1, filters = state.search.filters } = {}) {
  const q = String(query == null ? '' : query).trim();
  setState({ mode: 'search', search: { ...state.search, q, status: 'loading', error: null } });
  if (!q) {
    setState({
      mode: 'search',
      search: {
        ...state.search,
        q: '',
        results: [],
        pagination: null,
        status: 'idle',
        error: null,
      },
    });
    return;
  }
  try {
    const data = await api.search({
      q,
      page,
      page_size: state.pageSize,
      tag: filters.tag || undefined,
      type: TYPE_MAP[filters.type] === null ? undefined : TYPE_MAP[filters.type] || undefined,
      folder_id: filters.inFolder && state.folderId ? state.folderId : undefined,
      modified_since: modifiedSinceValue(filters.modifiedSince),
    });
    setState({
      mode: 'search',
      dataVersion: state.dataVersion + 1,
      search: {
        q,
        filters,
        results: data.results,
        pagination: data.pagination,
        match: data.match,
        tookMs: data.took_ms,
        status: 'ready',
        error: null,
      },
    });
  } catch (error) {
    setState({
      mode: 'search',
      search: { ...state.search, status: 'error', error: error.message, results: [] },
    });
  }
}

export async function setSearchFilters(patch) {
  const filters = { ...state.search.filters, ...patch };
  setState({ search: { ...state.search, filters } });
  if (state.search.q) await search(state.search.q, { page: 1, filters });
}

export function clearSearch() {
  setState({
    mode: 'files',
    search: { ...state.search, q: '', results: [], pagination: null, status: 'idle' },
  });
}

// -- phase 3: library (favourites, recent, tags, templates) ---------------
export async function loadLibrary() {
  if (!state.vault) return;
  try {
    const [favorites, recent, tags, templates] = await Promise.all([
      api.listFavorites(),
      api.listRecent(),
      api.listTags(),
      api.listTemplates(),
    ]);
    setState({
      library: {
        favorites: favorites.items || [],
        recent: recent.items || [],
        tags: tags.tags || [],
        templates: templates.templates || [],
        status: 'ready',
        error: null,
      },
    });
  } catch (error) {
    setState({
      library: { ...state.library, status: 'error', error: error.message },
    });
  }
}

export async function loadIndexStatus() {
  if (!state.vault) return null;
  try {
    const status = await api.indexStatus();
    setState({ index: { status, watcher: status.watcher } });
    return status;
  } catch {
    return null;
  }
}

export async function rebuildIndex() {
  const data = await api.rebuildIndex();
  await refreshHook();
  await loadLibrary();
  await loadIndexStatus();
  return data;
}

export async function tickWatcher() {
  const data = await api.watcherTick();
  await loadIndexStatus();
  if (data.changes && (data.changes.added || data.changes.changed || data.changes.removed)) {
    await refreshHook();
    await loadLibrary();
  }
  return data;
}

// -- phase 3: one page ----------------------------------------------------
export async function loadPage(itemId) {
  try {
    const page = await api.getPage(itemId);
    setState({ page });
    return page;
  } catch (error) {
    setState({ page: null });
    return null;
  }
}

export async function updatePage(itemId, patch) {
  const page = await api.patchPage(itemId, patch);
  setState({ page });
  await loadLibrary();
  return page;
}

export async function toggleFavorite(itemId) {
  const page = state.page && state.page.item.id === itemId ? state.page : null;
  const isFavorite = page ? page.favorite : false;
  if (isFavorite) await api.removeFavorite(itemId);
  else await api.addFavorite(itemId);
  await loadLibrary();
  const refreshed = await loadPage(itemId);
  return refreshed;
}

export async function addTag(itemId, name) {
  await api.addTag(itemId, name);
  await loadLibrary();
  return loadPage(itemId);
}

export async function removeTag(itemId, tagId) {
  await api.removeTag(itemId, tagId);
  await loadLibrary();
  return loadPage(itemId);
}

export async function recordRecent(itemId) {
  try {
    await api.touchRecent(itemId);
    await loadLibrary();
  } catch {
    /* a recent list is a convenience: never block opening a page on it */
  }
}

// -- phase 3: templates ---------------------------------------------------
export async function applyTemplate(name, { fileName, folderId }) {
  const result = await api.useTemplate(name, {
    file_name: fileName,
    folder_id: folderId || undefined,
  });
  await refreshHook();
  await loadLibrary();
  return result;
}
