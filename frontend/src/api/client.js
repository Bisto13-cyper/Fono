/**
 * The only place that talks to the Fono API.
 *
 * Every call returns parsed JSON or throws an Error carrying the server's
 * `code`, `message` and `details`, so views can show a real message instead of
 * "something failed".
 */

const BASE = '/api';

export class ApiError extends Error {
  constructor(message, { status, code, details } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code || 'unknown_error';
    this.details = details || {};
  }
}

async function request(path, { method = 'GET', body, params } = {}) {
  const url = new URL(BASE + path, window.location.origin);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === '') continue;
      url.searchParams.set(key, String(value));
    }
  }

  const init = { method, headers: { Accept: 'application/json' } };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }

  let response;
  try {
    response = await fetch(url, init);
  } catch (networkError) {
    throw new ApiError('Fono could not reach its local server.', {
      code: 'network_error',
      details: { reason: String(networkError) },
    });
  }

  const text = await response.text();
  let payload = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (!response.ok) {
    const error = payload && payload.error ? payload.error : {};
    throw new ApiError(error.message || `Request failed (${response.status}).`, {
      status: response.status,
      code: error.code,
      details: error.details,
    });
  }
  return payload;
}

export const api = {
  health: () => request('/health'),

  getVault: () => request('/vault'),
  openVault: (path) => request('/vault/open', { method: 'POST', body: { path } }),
  closeVault: () => request('/vault/close', { method: 'POST' }),

  listFiles: (params) => request('/files', { params }),
  getContent: (id) => request(`/files/${encodeURIComponent(id)}/content`),
  saveContent: (id, payload) =>
    request(`/files/${encodeURIComponent(id)}/content`, { method: 'PUT', body: payload }),
  getVersion: (id) => request(`/files/${encodeURIComponent(id)}/version`),
  listVersions: (id) => request(`/files/${encodeURIComponent(id)}/versions`),
  readVersion: (id, name) =>
    request(`/files/${encodeURIComponent(id)}/versions/${encodeURIComponent(name)}`),
  uploadAttachment: async (pageId, file, name) => {
    const form = new FormData();
    form.append('page_id', pageId);
    form.append('file', file, file.name);
    if (name) form.append('name', name);
    const response = await fetch(new URL(`${BASE}/attachments`, window.location.origin), {
      method: 'POST',
      body: form,
    });
    const text = await response.text();
    let payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch {
        payload = null;
      }
    }
    if (!response.ok) {
      const error = (payload && payload.error) || {};
      throw new ApiError(error.message || 'The upload failed.', {
        status: response.status,
        code: error.code,
        details: error.details,
      });
    }
    return payload;
  },
  getItem: (id) => request(`/files/${encodeURIComponent(id)}`),
  createFile: (payload) => request('/files', { method: 'POST', body: payload }),
  createFolder: (payload) => request('/folders', { method: 'POST', body: payload }),
  tree: (parentId) => request('/folders/tree', { params: { parent_id: parentId } }),

  renameItem: (id, name) =>
    request(`/items/${encodeURIComponent(id)}`, { method: 'PATCH', body: { name } }),
  moveItem: (id, destinationFolderId) =>
    request(`/items/${encodeURIComponent(id)}/move`, {
      method: 'POST',
      body: { destination_folder_id: destinationFolderId },
    }),
  copyItem: (id, destinationFolderId) =>
    request(`/items/${encodeURIComponent(id)}/copy`, {
      method: 'POST',
      body: { destination_folder_id: destinationFolderId },
    }),
  deleteItem: (id) =>
    request(`/items/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  listTrash: (params) => request('/trash', { params }),
  restoreTrash: (id) =>
    request(`/trash/${encodeURIComponent(id)}/restore`, { method: 'POST' }),
  purgeTrash: (id) =>
    request(`/trash/${encodeURIComponent(id)}`, {
      method: 'DELETE',
      body: { confirm: true },
    }),
  purgeExpired: () =>
    request('/trash/purge-expired', { method: 'POST', body: { confirm: true } }),

  rescan: () => request('/index/rescan', { method: 'POST' }),

  // -- phase 3: search, pages, tags, favourites, recent, templates ---------
  search: (params) => request('/search', { params }),
  getPage: (id) => request(`/pages/${encodeURIComponent(id)}`),
  patchPage: (id, payload) =>
    request(`/pages/${encodeURIComponent(id)}`, { method: 'PATCH', body: payload }),
  backlinks: (id) => request(`/pages/${encodeURIComponent(id)}/backlinks`),

  listTags: () => request('/tags'),
  tagItems: (name, params) =>
    request(`/tags/${encodeURIComponent(name)}/items`, { params }),
  addTag: (itemId, name) =>
    request(`/items/${encodeURIComponent(itemId)}/tags`, {
      method: 'POST',
      body: { name },
    }),
  removeTag: (itemId, tagId) =>
    request(`/items/${encodeURIComponent(itemId)}/tags/${encodeURIComponent(tagId)}`, {
      method: 'DELETE',
    }),

  listFavorites: () => request('/favorites'),
  addFavorite: (id) => request(`/favorites/${encodeURIComponent(id)}`, { method: 'POST' }),
  removeFavorite: (id) =>
    request(`/favorites/${encodeURIComponent(id)}`, { method: 'DELETE' }),

  listRecent: () => request('/recent'),
  touchRecent: (id) => request(`/recent/${encodeURIComponent(id)}`, { method: 'POST' }),

  listTemplates: () => request('/templates'),
  createTemplate: (payload) => request('/templates', { method: 'POST', body: payload }),
  useTemplate: (name, payload) =>
    request(`/templates/${encodeURIComponent(name)}/use`, { method: 'POST', body: payload }),

  indexStatus: () => request('/index/status'),
  rebuildIndex: () => request('/index/rebuild', { method: 'POST' }),
  watcherStatus: () => request('/watcher'),
  watcherTick: () => request('/watcher/tick', { method: 'POST' }),

  // -- phase 4: integrations ----------------------------------------------
  integrations: () => request('/integrations'),
  integrationJobs: (params) => request('/integrations/jobs', { params }),
  integrationChoices: () => request('/integrations/choices'),
  exportCandidates: () => request('/integrations/export/candidates'),
  testIntegration: (provider) =>
    request(`/integrations/${encodeURIComponent(provider)}/test`, { method: 'POST' }),
  integrationJob: (id) => request(`/integrations/jobs/${encodeURIComponent(id)}`),
  integrationLogs: (params) => request('/integrations/logs', { params }),
  notionPages: (query) => request('/integrations/notion/pages', { params: { query } }),
  notionImport: (payload) =>
    request('/integrations/notion/import', { method: 'POST', body: payload }),
  notionExport: (payload) =>
    request('/integrations/notion/export', { method: 'POST', body: payload }),
  sheetsList: () => request('/integrations/sheets/spreadsheets'),
  sheetsTabs: (id) => request(`/integrations/sheets/${encodeURIComponent(id)}/tabs`),
  sheetsImport: (payload) =>
    request('/integrations/sheets/import', { method: 'POST', body: payload }),
  sheetsExport: (payload) =>
    request('/integrations/sheets/export', { method: 'POST', body: payload }),

  // -- phase 5: graph, backups, recovery ----------------------------------
  graph: (params) => request('/graph/overview', { params }),
  listBackups: () => request('/backups'),
  createBackup: (payload) => request('/backups', { method: 'POST', body: payload }),
  validateBackup: (path) => request('/backups/validate', { method: 'POST', body: { path } }),
  restoreBackup: (payload) => request('/backups/restore', { method: 'POST', body: payload }),
  rebuildDatabase: (path) =>
    request('/recovery/rebuild-database', { method: 'POST', body: { path } }),
};
