/**
 * Data loading and mutations.
 *
 * Views never call the API directly for writes: they call an action, and the
 * action refreshes the list and the tree through one hook set by app.js.
 */

import { api } from '../api/client.js';
import { state, setState, loadPrefs, savePrefs } from './store.js';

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
