/**
 * Fono frontend entry point.
 *
 * The app owns three regions: the sidebar tree, the breadcrumbs and toolbar,
 * and the content area. It renders from one small store and delegates every
 * write to state/actions.js.
 */

import { api } from './api/client.js';
import { state, subscribe, setState, selectedItem } from './state/store.js';
import * as actions from './state/actions.js';
import { FolderTree } from './file-manager/tree.js';
import { renderFileList } from './file-manager/list.js';
import { renderToolbar } from './file-manager/toolbar.js';
import { renderTrash } from './pages/trash-view.js';
import { renderVaultSetup } from './pages/vault-setup.js';
import { renderBreadcrumbs } from './components/breadcrumbs.js';
import { renderEmpty, renderError, renderSkeleton } from './components/states.js';
import { promptDialog, confirmDialog, folderPickerDialog, filePickerDialog } from './components/dialogs.js';
import { toast, toastError } from './components/toast.js';
import { setupShell } from './layouts/shell.js';
import { EditorPanel } from './pages/editor-panel.js';
import { createSearchBar } from './components/search-bar.js';
import { renderSearchResults } from './pages/search-view.js';
import { renderLibraryPanel } from './components/library-panel.js';
import { templatePickerDialog } from './components/template-picker.js';
import { CommandPalette } from './components/command-palette.js';
import { renderGraph } from './pages/graph-view.js';
import {
  renderBackups,
  askBackupDestination,
  askRestoreDestination,
  askBackupPath,
  confirmRestoreOverActive,
  backupResultToast,
} from './pages/backup-view.js';
import {
  renderIntegrations,
  integrationsError,
  askNotionImport,
  askNotionExport,
  askSheetImport,
  askCsvExport,
} from './pages/integrations-view.js';

const els = {
  app: document.getElementById('app'),
  tree: document.getElementById('tree'),
  breadcrumbs: document.getElementById('breadcrumbs'),
  toolbar: document.getElementById('toolbar'),
  content: document.getElementById('content'),
  pager: document.getElementById('pager'),
  vaultChip: document.getElementById('vault-chip'),
  editor: document.getElementById('editor'),
  navTrash: document.getElementById('nav-trash'),
  navRescan: document.getElementById('nav-rescan'),
  navRebuild: document.getElementById('nav-rebuild'),
  navIntegrations: document.getElementById('nav-integrations'),
  navGraph: document.getElementById('nav-graph'),
  navBackups: document.getElementById('nav-backups'),
  dashToggles: document.getElementById('dash-toggles'),
  dashboard: document.getElementById('dashboard-toggles'),
  navSwitch: document.getElementById('nav-switch'),
  indexStatus: document.getElementById('index-status'),
  searchHost: document.getElementById('topbar-search'),
  searchFilters: document.getElementById('search-filters'),
  searchToggle: document.getElementById('search-toggle'),
  themeToggle: document.getElementById('theme-toggle'),
  favorites: document.getElementById('favorites-list'),
  recent: document.getElementById('recent-list'),
  tags: document.getElementById('tags-list'),
};

let treeVersion = 0;
let progressTimer = null;
let lastTreeKey = null;
let lastContentKey = null;
let shell = null;

const editorPanel = new EditorPanel({
  host: els.editor,
  pageApi: {
    getPage: (id) => api.getPage(id),
    patchPage: (id, patch) => api.patchPage(id, patch),
    addFavorite: (id) => api.addFavorite(id),
    removeFavorite: (id) => api.removeFavorite(id),
    addTag: (id, name) => api.addTag(id, name),
    removeTag: (id, tagId) => api.removeTag(id, tagId),
    listTags: () => api.listTags(),
  },
  onOpenItem: async (entry) => {
    const full = await api.getItem(entry.id).catch(() => null);
    if (full) await openInEditor(full);
  },
  onLibraryChanged: () => actions.loadLibrary(),
  onClose: async () => {
    setState({ editorOpen: false });
    await actions.loadFiles({ folderId: state.folderId, page: state.page });
  },
  onSaved: () => {
    // The list shows size and modified date, so keep it in step with saves.
    actions.loadFiles({ folderId: state.folderId, page: state.page, keepSelection: true });
    actions.loadLibrary();
  },
});

const searchBar = createSearchBar({
  host: els.searchHost,
  filtersHost: els.searchFilters,
  getFilters: () => state.search.filters,
  getFolderName: () => (state.folder && state.folder.name) || 'this folder',
  onSearch: (value) => runSearch(value, 1),
  onClear: () => {
    actions.clearSearch();
    if (state.vault) actions.loadFiles({ folderId: state.folderId, page: 1 });
  },
  onFilters: (patch) => {
    actions.setSearchFilters(patch);
  },
});

const tree = new FolderTree({
  root: els.tree,
  onSelect: (folderId) => {
    navigate(folderId);
  },
  getCurrentFolderId: () => state.folderId,
});

actions.setRefreshHook(async () => {
  await actions.loadFiles({ folderId: state.folderId, page: state.page });
  treeVersion += 1;
  await tree.reload();
});

async function runSearch(query, page = 1) {
  if (!state.vault) return;
  await actions.search(query, { page });
  searchBar.renderFilters();
}

async function handleSearchOpen(hit) {
  if (hit.kind === 'folder') {
    await actions.loadFiles({ folderId: hit.id, page: 1 });
    return;
  }
  const item = await api.getItem(hit.id).catch(() => null);
  if (item) await openInEditor(item);
}

async function handleTagFilter(name) {
  const active = state.search.filters.tag === name;
  if (active) {
    await actions.setSearchFilters({ tag: null });
    if (!state.search.q) return;
    await runSearch(state.search.q, 1);
    return;
  }
  await actions.setSearchFilters({ tag: name });
  const query = state.search.q || '';
  searchBar.setValue(query);
  await runSearch(query, 1);
}

const palette = new CommandPalette({
  getActions: () => [
    { label: 'New file', hint: 'Create a file in this folder', run: handleNewFile },
    { label: 'New folder', hint: 'Create a folder here', run: handleNewFolder },
    { label: 'New page from template', hint: 'Templates', run: handleNewFromTemplate },
    { label: 'Search this Vault', hint: 'Full-text search', run: () => searchBar.focus() },
    { label: 'Open the graph', hint: 'Links between pages', run: openGraph },
    { label: 'Backup and restore', hint: 'Copy or restore this Vault', run: openBackups },
    { label: 'Rebuild index', hint: 'Re-derive search, tags and links', run: handleRebuildIndex },
    { label: 'Rescan Vault', hint: 'Pick up external changes now', run: handleRescan },
    { label: 'Integrations', hint: 'Notion and Google Sheets', run: openIntegrations },
    { label: 'Trash', hint: 'Deleted files', run: () => actions.loadTrash(1) },
    { label: 'Change Vault', hint: 'Open another folder', run: handleSwitchVault },
  ],
  onOpenItem: async (entry) => {
    if (entry.isFolder) {
      await actions.loadFiles({ folderId: entry.id, page: 1 });
      return;
    }
    const item = await api.getItem(entry.id).catch(() => null);
    if (item) await openInEditor(item);
  },
});

async function openGraph(focusId = null) {
  if (state.editorOpen) {
    const closed = await editorPanel.close();
    if (!closed) return;
  }
  setState({ mode: 'graph', graph: { ...state.graph, focusId } });
  await loadGraph(focusId);
}

async function loadGraph(focusId = state.graph.focusId) {
  try {
    const data = await api.graph({ limit: 300, focus_id: focusId || undefined });
    setState({ graph: { data, error: null, focusId } });
  } catch (error) {
    setState({ graph: { data: null, error: error.message, focusId } });
  }
}

async function openBackups() {
  if (state.editorOpen) {
    const closed = await editorPanel.close();
    if (!closed) return;
  }
  setState({ mode: 'backups' });
  await loadBackups();
}

async function loadBackups() {
  try {
    const data = await api.listBackups();
    setState({ backups: { data, error: null } });
  } catch (error) {
    setState({ backups: { data: null, error: error.message } });
  }
}

async function handleCreateBackup() {
  await runBackup(null);
}

async function handleCreateBackupElsewhere() {
  const destination = await askBackupDestination();
  if (destination === null || !destination.trim()) return;
  await runBackup(destination.trim());
}

async function runBackup(destination) {
  await withBusy(async () => {
    const result = await api.createBackup({
      destination: destination || undefined,
      label: 'manual',
    });
    backupResultToast(result, 'backup');
    await loadBackups();
    if (destination) {
      // A backup outside .fono/backups is still this Vault's backup: show it.
      const current = state.backups.data || { backups: [], root: '' };
      setState({
        backups: {
          data: {
            backups: [
              {
                path: result.path,
                name: result.path.split('/').pop(),
                manifest: result.manifest,
                valid: true,
              },
              ...current.backups,
            ],
            root: current.root,
          },
          error: null,
        },
      });
    }
    return result;
  });
}

async function runRestore(path) {
  const destination = await askRestoreDestination();
  if (destination === null) return;
  const target = destination.trim();
  if (!target) {
    toast('Give the folder to restore into.', 'warn');
    return;
  }
  const overActive =
    state.vault && target.replace(/\/+$/, '') === state.vault.root_path.replace(/\/+$/, '');
  let confirmed = false;
  if (overActive) {
    confirmed = await confirmRestoreOverActive();
    if (!confirmed) return;
  }
  await withBusy(async () => {
    const result = await api.restoreBackup({
      path,
      destination: target,
      confirm_overwrite_active: confirmed,
      overwrite_destination: confirmed,
    });
    backupResultToast(result, 'restore');
    await loadBackups();
    return result;
  });
}

async function handleRestoreFrom() {
  const path = await askBackupPath();
  if (path === null || !path.trim()) return;
  const report = await withBusy(() => api.validateBackup(path.trim()));
  if (!report) return;
  if (!report.valid) {
    toast(`That backup did not validate: ${report.problems.join(' ')}`, 'error', 8000);
    return;
  }
  await runRestore(path.trim());
}

async function handleValidateBackup(path) {
  const target = path || (await askBackupPath());
  if (!target) return;
  const report = await withBusy(() => api.validateBackup(target.trim()));
  if (!report) return;
  if (report.valid) {
    toast(`Backup is valid: ${report.manifest.files} files, schema ${report.manifest.schema_version}.`);
  } else {
    toast(`Invalid: ${report.problems.join(' ')}`, 'error', 8000);
  }
}

function renderDashboardToggles() {
  if (!els.dashToggles) return;
  els.dashToggles.textContent = '';
  const sections = [
    ['favorites', 'Favourites'],
    ['recent', 'Recent'],
    ['tags', 'Tags'],
    ['index', 'Index status'],
  ];
  for (const [key, label] of sections) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `chip${state.dashboard.sections.includes(key) ? ' chip-active' : ''}`;
    button.textContent = label;
    button.setAttribute('aria-pressed', state.dashboard.sections.includes(key) ? 'true' : 'false');
    button.addEventListener('click', () => {
      const current = state.dashboard.sections;
      const next = current.includes(key)
        ? current.filter((entry) => entry !== key)
        : [...current, key];
      setState({ dashboard: { sections: next } });
      actions.savePrefs({ dashboardSections: next });
      applyDashboardVisibility();
    });
    els.dashToggles.append(button);
  }
}

function applyDashboardVisibility() {
  const sections = state.dashboard.sections;
  const map = {
    favorites: 'favorites-list',
    recent: 'recent-list',
    tags: 'tags-list',
    index: 'index-status',
  };
  for (const [key, id] of Object.entries(map)) {
    const node = document.getElementById(id);
    if (!node) continue;
    const hidden = !sections.includes(key);
    node.hidden = hidden;
    const heading = node.previousElementSibling;
    if (heading && heading.classList.contains('sidebar-title')) heading.hidden = hidden;
    const section = node.closest('.sidebar-section');
    if (section) section.hidden = hidden;
  }
}

async function openIntegrations() {
  if (state.editorOpen) {
    const closed = await editorPanel.close();
    if (!closed) return;
  }
  setState({ mode: 'integrations', search: { ...state.search, q: '' } });
  await loadIntegrations();
}

async function loadIntegrations() {
  try {
    const [status, jobs, choices, candidates] = await Promise.all([
      api.integrations(),
      api.integrationJobs({ limit: 10 }),
      api.integrationChoices().catch(() => ({ notion: {}, google_sheets: {} })),
      api.exportCandidates().catch(() => ({ files: [] })),
    ]);
    // Keep the per-provider test result and testing flag across a reload.
    const previous = state.integrations.status ? state.integrations.status.providers : [];
    const providers = status.providers.map((provider) => {
      const before = previous.find((entry) => entry.provider === provider.provider);
      return {
        ...provider,
        testResult: before ? before.testResult : null,
        testing: before ? before.testing : false,
      };
    });
    setState({
      integrations: {
        status: { ...status, providers, progress: state.integrations.status?.progress || null },
        jobs: jobs.jobs,
        choices,
        exportFiles: candidates.files || [],
        error: null,
      },
    });
  } catch (error) {
    setState({ integrations: { status: null, jobs: [], choices: null, error: error.message } });
  }
}

function setProviderTestResult(provider, patch) {
  if (!state.integrations.status) return;
  const providers = state.integrations.status.providers.map((entry) =>
    entry.provider === provider ? { ...entry, ...patch } : entry,
  );
  setState({
    integrations: {
      ...state.integrations,
      status: { ...state.integrations.status, providers },
    },
  });
}


/** The files that can leave the Vault, filtered to one destination. */
function exportFilesFor(format) {
  const files = state.integrations.exportFiles || [];
  return files.filter((file) => (file.formats || []).includes(format));
}

function humanSize(bytes) {
  if (!bytes && bytes !== 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

async function pickExportFile(format, title) {
  const files = exportFilesFor(format);
  if (!files.length) {
    toast(`Nothing in this Vault can be exported as ${format.replace('_', ' ')} yet.`, 'warn');
    return null;
  }
  return filePickerDialog({
    title,
    message: 'The file you pick is only read. Nothing in the Vault changes.',
    files,
  });
}

/** Copy a page as Markdown into a folder the user picks. */
async function handleExportMarkdown() {
  const file = await pickExportFile('markdown', 'Export a page as Markdown');
  if (!file) return '';
  const folderId = await pickImportFolder();
  const body = await api.getContent(file.id);
  const result = await withBusy(async () => {
    const created = await api.createFile({
      folder_id: folderId || undefined,
      name: file.name,
      content: body.content,
    });
    return created;
  });
  if (!result) return '';
  await actions.loadFiles({ folderId: state.folderId, page: 1 });
  return `Saved ${result.rel_path} · ${humanSize(result.size_bytes)} · ${body.content.split('\n').length} lines. The original page is untouched.`;
}

/** Send a table to Google Sheets, with the same picker and a plain result. */
async function handleExportSheetsFromPanel() {
  const file = await pickExportFile('google_sheets', 'Export a table to Google Sheets');
  if (!file) return '';
  const request = await askCsvExport({
    lastSpreadsheetId: (state.integrations.choices?.google_sheets || {}).last_spreadsheet_id || '',
    lastSheet: (state.integrations.choices?.google_sheets || {}).last_sheet || '',
    itemId: file.id,
  });
  if (!request) return '';
  const result = await withBusy(async () => api.sheetsExport(request));
  if (!result) return '';
  await loadIntegrations();
  return `${result.mode === 'replace' ? 'Replaced' : 'Appended to'} ${file.name}: ${result.rows} row(s). The other tabs were not touched.`;
}

/** Send a page to Notion, from the same panel. */
async function handleExportNotionFromPanel() {
  const file = await pickExportFile('notion', 'Export a page to Notion');
  if (!file) return '';
  const parent = await promptDialog({
    title: 'Parent Notion page',
    label: 'Parent page link or id',
    value: (state.integrations.choices?.notion || {}).last_parent_page_id || '',
    hint: 'Paste the parent page link. Fono extracts the id for you.',
    confirmLabel: 'Create the page',
  });
  if (!parent) return '';
  const result = await withBusy(async () =>
    api.notionExport({ item_id: file.id, parent_page_id: parent.trim() }),
  );
  if (!result) return '';
  await loadIntegrations();
  return `Created "${result.title || file.name}" in Notion: ${result.url}`;
}

async function handleTestConnection(provider) {
  setProviderTestResult(provider, { testing: true, testResult: null });
  try {
    const body = await api.testIntegration(provider);
    const detail = body.detail || {};
    const summary = detail.first_pages
      ? `It can see pages such as ${detail.first_pages.join(', ')}.`
      : detail.first_spreadsheets
        ? `It can see spreadsheets such as ${detail.first_spreadsheets.join(', ')}.`
        : 'The provider accepted the credential.';
    setProviderTestResult(provider, {
      testing: false,
      testResult: { ok: true, summary },
    });
  } catch (error) {
    setProviderTestResult(provider, {
      testing: false,
      testResult: {
        ok: false,
        message: error.message,
        hint: (error.details && error.details.hint_ar) || '',
      },
    });
  }
  await loadIntegrations();

}

/** Poll the newest job while an import or export is in flight. */
function startProgressPolling() {
  stopProgressPolling();
  progressTimer = window.setInterval(async () => {
    try {
      const jobs = await api.integrationJobs({ limit: 1 });
      const job = jobs.jobs && jobs.jobs[0];
      if (!job || !state.integrations.status) return;
      const progress = job.detail && job.detail.progress;
      setState({
        integrations: {
          ...state.integrations,
          status: {
            ...state.integrations.status,
            progress: progress || { done: 0, total: 0, step: `job ${job.status}` },
          },
        },
      });
    } catch {
      /* a failed poll must not break the import */
    }
  }, 700);
}

function stopProgressPolling() {
  if (progressTimer) {
    window.clearInterval(progressTimer);
    progressTimer = null;
  }
  if (state.integrations.status) {
    setState({
      integrations: {
        ...state.integrations,
        status: { ...state.integrations.status, progress: null },
      },
    });
  }
}

async function pickImportFolder() {
  if (state.folderId) return state.folderId;
  const destination = await folderPickerDialog({
    title: 'Where should the import go?',
    message: 'Choose a folder for the imported page, or use the Vault root.',
    confirmLabel: 'Use this folder',
    loadTree: (parentId) => api.tree(parentId),
  });
  return destination === null ? undefined : destination;
}

async function afterIntegration(result, message) {
  await loadIntegrations();
  if (result && result.item) {
    await actions.loadFiles({ folderId: state.folderId, page: 1 });
  }
  toast(message, result && result.warnings ? 'warn' : 'info', 6000);
}

async function handleNotionImport() {
  const choices = (state.integrations.choices && state.integrations.choices.notion) || {};
  const request = await askNotionImport({ lastPageId: choices.last_page_id || '' });
  if (!request) return;
  const folderId = await pickImportFolder();
  await withBusy(async () => {
    startProgressPolling();
    try {
      const result = await api.notionImport({
        page_id: request.page_id,
        folder_id: folderId || undefined,
        replace: request.replace,
      });
      const warnings = result.warnings
        ? ` ${result.warnings} block(s) could not be converted.`
        : '';
      await afterIntegration(result, `Imported ${result.item.name}.${warnings}`);
      return result;
    } finally {
      stopProgressPolling();
    }
  });
}

async function handleNotionExport() {
  const request = await askNotionExport();
  if (!request) return;
  await withBusy(async () => {
    const result = await api.notionExport(request);
    await afterIntegration(result, `Created a Notion page: ${result.url}`);
    return result;
  });
}

async function handleSheetImport() {
  const choices = (state.integrations.choices && state.integrations.choices.google_sheets) || {};
  const request = await askSheetImport({
    lastSpreadsheetId: choices.last_spreadsheet_id || '',
    lastSheet: choices.last_sheet || '',
  });
  if (!request) return;
  const folderId = await pickImportFolder();
  await withBusy(async () => {
    startProgressPolling();
    try {
      const result = await api.sheetsImport({ ...request, folder_id: folderId || undefined });
      await afterIntegration(result, `Imported ${result.rows} row(s) into ${result.item.name}.`);
      return result;
    } finally {
      stopProgressPolling();
    }
  });
}

async function handleCsvExport() {
  const choices = (state.integrations.choices && state.integrations.choices.google_sheets) || {};
  const request = await askCsvExport({
    lastSpreadsheetId: choices.last_spreadsheet_id || '',
    lastSheet: choices.last_sheet || '',
  });
  if (!request) return;
  await withBusy(async () => {
    const result = await api.sheetsExport(request);
    await afterIntegration(
      result,
      `${result.mode === 'replace' ? 'Replaced' : 'Appended'} ${result.rows} row(s) in the sheet.`,
    );
    return result;
  });
}

async function handleRebuildIndex() {
  const confirmed = await confirmDialog({
    title: 'Rebuild the index?',
    message:
      'Fono re-reads every file and rebuilds search, tags, links and page metadata. Your files are not changed.',
    confirmLabel: 'Rebuild index',
  });
  if (!confirmed) return;
  const result = await withBusy(() => actions.rebuildIndex());
  if (result) {
    toast(
      `Index rebuilt: ${result.index.items} items, ${result.index.fts_rows} search rows in ${result.derived.duration_ms} ms.`,
    );
  }
}

async function handleNewFromTemplate() {
  await actions.loadLibrary();
  const templates = state.library.templates;
  if (!templates.length) {
    toast('No templates in this Vault yet.', 'warn');
    return;
  }
  const choice = await templatePickerDialog({
    templates,
    suggestedName: `${new Date().toISOString().slice(0, 10)}.md`,
  });
  if (!choice) return;
  await withBusy(async () => {
    const result = await actions.applyTemplate(choice.template, {
      fileName: choice.fileName,
      folderId: state.folderId,
    });
    await actions.loadFiles({ folderId: state.folderId, page: 1 });
    return result;
  }, `Created ${choice.fileName} from ${choice.template}`);
}

function renderIndexStatus() {
  const status = state.index.status;
  const watcher = state.index.watcher;
  if (!status) {
    els.indexStatus.textContent = 'Index status unavailable.';
    return;
  }
  const watched = watcher && watcher.running ? `watching · ${watcher.files_watched} files` : 'watcher off';
  const when = watcher && watcher.last_change_at ? ` · last change ${new Date(watcher.last_change_at).toLocaleTimeString()}` : '';
  els.indexStatus.textContent = `${status.items} items · ${status.fts_rows} indexed · ${status.tags} tags · ${watched}${when}`;
}

/* ---------------------------------------------------------------- actions */

/**
 * Move to a folder, leaving the editor first. The editor asks before throwing
 * away unsaved changes, and a cancelled prompt keeps the user where they were.
 */
async function navigate(folderId) {
  if (state.editorOpen) {
    const closed = await editorPanel.close();
    if (!closed) return;
  }
  await actions.loadFiles({ folderId, page: 1 });
}

async function withBusy(fn, successMessage) {
  setState({ busy: true });
  try {
    const result = await fn();
    if (successMessage) toast(successMessage);
    return result;
  } catch (error) {
    toastError(error);
    return null;
  } finally {
    setState({ busy: false });
  }
}

async function handleNewFile() {
  const name = await promptDialog({
    title: 'New file',
    label: 'File name (include the extension)',
    value: 'Untitled.md',
    hint: 'Fono creates the file inside the folder you are viewing.',
    confirmLabel: 'Create file',
    validate: (value) =>
      /[\\/:*?"<>|]/.test(value) ? 'A name cannot contain \\ / : * ? " < > |' : null,
  });
  if (!name) return;
  await withBusy(
    () => actions.createFile({ folderId: state.folderId, name, content: '' }),
    `Created ${name}`,
  );
}

async function handleNewFolder() {
  const name = await promptDialog({
    title: 'New folder',
    label: 'Folder name',
    value: 'New folder',
    confirmLabel: 'Create folder',
    validate: (value) =>
      /[\\/:*?"<>|]/.test(value) ? 'A name cannot contain \\ / : * ? " < > |' : null,
  });
  if (!name) return;
  await withBusy(
    () => actions.createFolder({ parentId: state.folderId, name }),
    `Created folder ${name}`,
  );
}

async function handleRename() {
  const item = selectedItem();
  if (!item) return;
  const name = await promptDialog({
    title: 'Rename',
    label: 'New name',
    value: item.name,
    hint: item.kind === 'folder' ? 'Everything inside keeps its place.' : '',
    confirmLabel: 'Rename',
  });
  if (!name || name === item.name) return;
  await withBusy(() => actions.renameItem(item.id, name), `Renamed to ${name}`);
}

async function handleMove() {
  const item = selectedItem();
  if (!item) return;
  const destination = await folderPickerDialog({
    title: 'Move',
    message: `Choose a destination folder for "${item.name}".`,
    confirmLabel: 'Move here',
    loadTree: (parentId) => api.tree(parentId),
    isDisabled: (folder) =>
      item.kind === 'folder' &&
      (folder.rel_path === item.rel_path || folder.rel_path.startsWith(`${item.rel_path}/`)),
  });
  if (!destination) return;
  await withBusy(() => actions.moveItem(item.id, destination), `Moved ${item.name}`);
}

async function handleCopy() {
  const item = selectedItem();
  if (!item) return;
  const destination = await folderPickerDialog({
    title: 'Copy',
    message: `Choose where the copy of "${item.name}" should go.`,
    confirmLabel: 'Copy here',
    loadTree: (parentId) => api.tree(parentId),
    isDisabled: (folder) =>
      item.kind === 'folder' &&
      (folder.rel_path === item.rel_path || folder.rel_path.startsWith(`${item.rel_path}/`)),
  });
  if (!destination) return;
  await withBusy(() => actions.copyItem(item.id, destination), `Copied ${item.name}`);
}

async function handleDelete() {
  const item = selectedItem();
  if (!item) return;
  const confirmed = await confirmDialog({
    title: `Move "${item.name}" to Trash?`,
    message:
      item.kind === 'folder'
        ? 'The folder and everything inside it moves to Trash. You can restore it later.'
        : 'The file moves to Trash. You can restore it later.',
    confirmLabel: 'Move to Trash',
    danger: true,
  });
  if (!confirmed) return;
  await withBusy(() => actions.deleteItem(item.id), `${item.name} moved to Trash`);
}

async function handleItemAction(action, item) {
  setState({ selectionId: item.id });
  switch (action) {
    case 'open':
      if (item.kind === 'folder') {
        await actions.loadFiles({ folderId: item.id, page: 1 });
      } else {
        await openInEditor(item);
      }
      return;
    case 'rename':
      return handleRename();
    case 'move':
      return handleMove();
    case 'copy':
      return handleCopy();
    case 'delete':
      return handleDelete();
    default:
      return undefined;
  }
}

async function openInEditor(item) {
  setState({ editorOpen: true, selectionId: item.id });
  await editorPanel.openItem(item);
  // "Recent" is a record of what was opened, so it is written after the open.
  actions.recordRecent(item.id);
}

async function handleOpenItem(item) {
  if (item.kind === 'folder') {
    await actions.loadFiles({ folderId: item.id, page: 1 });
  } else {
    await openInEditor(item);
  }
}

async function handleRestore(entry) {
  await withBusy(async () => {
    const item = await actions.restoreTrash(entry.id);
    // Stay in Trash so several items can be restored in a row.
    await actions.loadTrash(state.page);
    if (item.note) toast(item.note, 'warn', 6000);
    return item;
  }, `${entry.name} restored`);
}

async function handlePurge(entry) {
  const confirmed = await confirmDialog({
    title: `Delete "${entry.name}" forever?`,
    message: 'This cannot be undone. The file leaves the Vault and the Trash.',
    confirmLabel: 'Delete forever',
    danger: true,
  });
  if (!confirmed) return;
  await withBusy(() => actions.purgeTrash(entry.id), `${entry.name} deleted forever`);
}

async function handlePurgeExpired() {
  const confirmed = await confirmDialog({
    title: 'Delete expired Trash items?',
    message: `Items older than ${state.trash.retentionDays} days are removed permanently. This cannot be undone.`,
    confirmLabel: 'Delete expired items',
    danger: true,
  });
  if (!confirmed) return;
  const result = await withBusy(() => actions.purgeExpired());
  if (result) toast(`Removed ${result.count} expired item(s).`);
}

async function handleRescan() {
  const scan = await withBusy(() => actions.rescan());
  if (scan) {
    toast(
      `Rescan done: ${scan.scanned} items, ${scan.added} added, ${scan.updated} updated, ${scan.removed} removed.`,
    );
  }
}

async function handleSwitchVault() {
  const confirmed = await confirmDialog({
    title: 'Change Vault?',
    message:
      'Fono closes this Vault and shows the folder chooser. Your files are not touched or moved.',
    confirmLabel: 'Change Vault',
  });
  if (!confirmed) return;
  await withBusy(() => actions.closeVault());
  tree.cache.clear();
  tree.expanded.clear();
  lastTreeKey = null;
  lastContentKey = null;
}

async function handleOpenVault(path) {
  try {
    const data = await actions.openVault(path);
    if (data && data.scan) {
      toast(`Vault opened. Indexed ${data.scan.scanned} items.`);
    }
    treeVersion += 1;
    lastTreeKey = null;
    await tree.reload();
    await actions.loadLibrary();
    await actions.loadIndexStatus();
  } catch {
    /* the setup screen shows the error message */
  }
}

/* ---------------------------------------------------------------- render */

function renderSortState() {
  return `${state.sort}:${state.order}`;
}

function contentKey() {
  return [
    state.mode,
    state.integrations.status ? state.integrations.status.providers.length : 0,
    // The test button and the progress bar change without changing the number
    // of providers, so their state belongs in the key too; otherwise the
    // screen keeps showing the old card after a test finishes.
    state.integrations.status
      ? state.integrations.status.providers
          .map(
            (provider) =>
              `${provider.provider}:${provider.state}:${provider.testing ? 'testing' : 'idle'}:${
                provider.testResult ? (provider.testResult.ok ? 'ok' : 'fail') : '-'
              }`,
          )
          .join('|')
      : '',
    state.integrations.status && state.integrations.status.progress
      ? `${state.integrations.status.progress.done}/${state.integrations.status.progress.total}`
      : '',
    state.graph.data ? state.graph.data.returned_nodes : 0,
    state.backups.data ? state.backups.data.backups.length : 0,
    state.dashboard.sections.join(','),
    state.integrations.jobs.length,
    state.search.q,
    state.search.status,
    state.search.results.length,
    JSON.stringify(state.search.filters),
    state.status,
    state.folderId,
    state.page,
    renderSortState(),
    state.pageSize,
    state.dataVersion,
    state.items.length,
    state.trash.items.length,
    state.error || '',
  ].join('|');
}

function renderPager() {
  els.pager.textContent = '';
  const pagination = state.pagination;
  if (!pagination || state.status !== 'ready' || state.mode === 'trash') return;
  if (pagination.total === 0) return;

  const prev = document.createElement('button');
  prev.type = 'button';
  prev.className = 'btn';
  prev.textContent = 'Previous';
  prev.disabled = !pagination.has_previous || state.busy;
  prev.addEventListener('click', () =>
    actions.loadFiles({ folderId: state.folderId, page: Math.max(1, state.page - 1) }),
  );

  const next = document.createElement('button');
  next.type = 'button';
  next.className = 'btn';
  next.textContent = 'Next';
  next.disabled = !pagination.has_more || state.busy;
  next.addEventListener('click', () =>
    actions.loadFiles({ folderId: state.folderId, page: state.page + 1 }),
  );

  const info = document.createElement('span');
  const pageCount = Math.max(1, pagination.total_pages);
  info.textContent = `Page ${pagination.page} of ${pageCount} · ${pagination.total} item${
    pagination.total === 1 ? '' : 's'
  }`;

  const sizeLabel = document.createElement('label');
  sizeLabel.className = 'selection-note';
  sizeLabel.textContent = 'Per page ';
  const select = document.createElement('select');
  for (const size of [25, 50, 100]) {
    const option = document.createElement('option');
    option.value = String(size);
    option.textContent = String(size);
    option.selected = size === state.pageSize;
    select.append(option);
  }
  select.addEventListener('change', () => {
    actions.loadFiles({ folderId: state.folderId, page: 1, pageSize: Number(select.value) });
  });
  sizeLabel.append(select);

  els.pager.append(prev, next, info, sizeLabel);
}

function renderSidebar() {
  const hasVault = Boolean(state.vault);
  els.navTrash.disabled = !hasVault;
  els.navRescan.disabled = !hasVault;
  els.navRebuild.disabled = !hasVault;
  els.navIntegrations.disabled = !hasVault;
  els.navGraph.disabled = !hasVault;
  els.navBackups.disabled = !hasVault;
  if (els.dashboard) els.dashboard.hidden = !hasVault;
  renderDashboardToggles();
  applyDashboardVisibility();
  els.navSwitch.disabled = !hasVault;
  els.searchHost.hidden = !hasVault;
  renderLibraryPanel({
    favoritesEl: els.favorites,
    recentEl: els.recent,
    tagsEl: els.tags,
    library: state.library,
    activeTag: state.search.filters.tag,
    onOpen: async (entry) => {
      const item = await api.getItem(entry.id).catch(() => null);
      if (item) await handleOpenItem(item);
    },
    onTag: handleTagFilter,
  });
  renderIndexStatus();
  els.vaultChip.hidden = !hasVault;
  els.vaultChip.textContent = hasVault ? state.vault.name : '';
  els.vaultChip.title = hasVault ? state.vault.root_path : '';
}

function renderTreeIfNeeded() {
  if (!state.vault) {
    els.tree.textContent = '';
    lastTreeKey = null;
    return;
  }
  const key = `${state.folderId}|${treeVersion}`;
  if (key === lastTreeKey) return;
  lastTreeKey = key;
  tree.render();
}

function renderContent() {
  const key = contentKey();
  if (key === lastContentKey && state.status === 'ready') {
    // Only the selection changed: update rows in place so focus survives.
    for (const row of els.content.querySelectorAll('tbody tr[data-id]')) {
      row.setAttribute(
        'aria-selected',
        row.dataset.id === state.selectionId ? 'true' : 'false',
      );
    }
    return;
  }
  lastContentKey = key;

  if (state.mode === 'trash') {
    if (state.trash.status === 'loading') {
      renderSkeleton(els.content);
      return;
    }
    if (state.trash.error) {
      renderError(els.content, {
        message: state.trash.error,
        onRetry: () => actions.loadTrash(state.page),
      });
      return;
    }
    if (state.trash.items.length === 0) {
      renderEmpty(els.content, {
        title: 'Trash is empty',
        message: 'Files you delete appear here, and you can restore them until you delete them forever.',
        actionLabel: 'Back to files',
        onAction: () => actions.loadFiles({ folderId: state.folderId, page: 1 }),
      });
      return;
    }
    renderTrash(els.content, {
      items: state.trash.items,
      onRestore: handleRestore,
      onPurge: handlePurge,
    });
    return;
  }

  if (state.mode === 'graph') {
    if (state.graph.error) {
      integrationsError(els.content, state.graph.error);
      return;
    }
    renderGraph(els.content, {
      graph: state.graph.data,
      focusId: state.graph.focusId,
      onOpen: async (node) => {
        if (node.kind === 'folder') {
          await actions.loadFiles({ folderId: node.id, page: 1 });
          return;
        }
        const item = await api.getItem(node.id).catch(() => null);
        if (item) await openInEditor(item);
      },
    });
    return;
  }

  if (state.mode === 'backups') {
    renderBackups(els.content, {
      backups: state.backups.data,
      busy: state.busy,
      handlers: {
        createBackup: handleCreateBackup,
        createBackupElsewhere: handleCreateBackupElsewhere,
        restoreFrom: handleRestoreFrom,
        validate: handleValidateBackup,
        restore: (entry) => runRestore(entry.path),
      },
    });
    return;
  }

  if (state.mode === 'integrations') {
    if (state.integrations.error) {
      integrationsError(els.content, state.integrations.error);
      return;
    }
    renderIntegrations(els.content, {
      status: state.integrations.status,
      jobs: state.integrations.jobs,
      busy: state.busy,
      handlers: {
        browseNotion: handleNotionImport,
        importNotion: handleNotionImport,
        exportNotion: handleNotionExport,
        browseSheets: handleSheetImport,
        importSheet: handleSheetImport,
        exportCsv: handleCsvExport,
        testConnection: handleTestConnection,
        exportFiles: state.integrations.exportFiles || [],
        exportMarkdown: handleExportMarkdown,
        exportSheets: handleExportSheetsFromPanel,
        exportNotion: handleExportNotionFromPanel,
      },
    });
    return;
  }

  if (state.mode === 'search') {
    renderSearchResults(els.content, {
      search: state.search,
      busy: state.busy,
      onOpen: handleSearchOpen,
      onPage: (page) => runSearch(state.search.q, page),
    });
    return;
  }

  if (state.status === 'loading') {
    renderSkeleton(els.content);
    return;
  }
  if (state.status === 'error') {
    renderError(els.content, {
      message: state.error,
      hint: 'If the Vault is on a removable drive, reconnect it and try again.',
      onRetry: () => actions.loadFiles({ folderId: state.folderId, page: state.page }),
    });
    return;
  }
  if (state.items.length === 0) {
    renderEmpty(els.content, {
      title: 'This folder is empty',
      message: 'Create a file or a folder here, or drag files into the Vault with your file manager.',
      actionLabel: 'New file',
      onAction: handleNewFile,
    });
    return;
  }

  renderFileList(els.content, {
    items: state.items,
    sort: state.sort,
    order: state.order,
    selectionId: state.selectionId,
    onSelect: (item) => setState({ selectionId: item.id }),
    onOpen: handleOpenItem,
    onSort: (column) => {
      const order = state.sort === column && state.order === 'asc' ? 'desc' : 'asc';
      actions.loadFiles({ folderId: state.folderId, page: 1, sort: column, order });
    },
    onAction: handleItemAction,
  });
}

function renderSetup() {
  renderVaultSetup(els.content, {
    onSubmit: handleOpenVault,
    error: state.error,
    busy: state.busy,
  });
  els.breadcrumbs.textContent = '';
  els.toolbar.textContent = '';
  els.pager.textContent = '';
}

function render() {
  els.app.dataset.state = state.vault ? state.status : 'setup';
  renderSidebar();

  if (!state.vault) {
    renderSetup();
    renderTreeIfNeeded();
    return;
  }

  if (state.mode === 'trash') {
    els.breadcrumbs.textContent = '';
    const crumb = document.createElement('span');
    crumb.className = 'crumb';
    crumb.setAttribute('aria-current', 'page');
    crumb.textContent = 'Trash';
    els.breadcrumbs.append(crumb);
  } else if (state.mode === 'graph' || state.mode === 'backups') {
    els.breadcrumbs.textContent = '';
    const crumb = document.createElement('span');
    crumb.className = 'crumb';
    crumb.setAttribute('aria-current', 'page');
    crumb.textContent = state.mode === 'graph' ? 'Graph' : 'Backup and restore';
    els.breadcrumbs.append(crumb);
  } else if (state.mode === 'integrations') {
    els.breadcrumbs.textContent = '';
    const crumb = document.createElement('span');
    crumb.className = 'crumb';
    crumb.setAttribute('aria-current', 'page');
    crumb.textContent = 'Integrations';
    els.breadcrumbs.append(crumb);
  } else if (state.mode === 'search') {
    els.breadcrumbs.textContent = '';
    const crumb = document.createElement('span');
    crumb.className = 'crumb';
    crumb.setAttribute('aria-current', 'page');
    crumb.textContent = state.search.q ? `Search: ${state.search.q}` : 'Search';
    els.breadcrumbs.append(crumb);
  } else {
    renderBreadcrumbs(els.breadcrumbs, {
      crumbs: state.breadcrumbs,
      vaultName: state.vault.name,
      onNavigate: (crumb) => navigate(crumb.rel_path === '' ? null : crumb.id),
    });
  }

  // The editor takes over the main column; the list stays untouched underneath.
  const editing = state.editorOpen;
  els.content.hidden = editing;
  els.pager.hidden =
    editing ||
    state.mode === 'search' ||
    state.mode === 'integrations' ||
    state.mode === 'graph' ||
    state.mode === 'backups';
  els.toolbar.hidden =
    editing ||
    state.mode === 'search' ||
    state.mode === 'integrations' ||
    state.mode === 'graph' ||
    state.mode === 'backups';
  els.searchFilters.hidden = state.mode !== 'search';
  renderTreeIfNeeded();
  if (editing) return;

  renderToolbar(els.toolbar, {
    mode: state.mode,
    selection: selectedItem(),
    busy: state.busy,
    handlers: {
      newFile: handleNewFile,
      newFolder: handleNewFolder,
      newFromTemplate: handleNewFromTemplate,
      rename: handleRename,
      move: handleMove,
      copy: handleCopy,
      delete: handleDelete,
      backToFiles: () => navigate(state.folderId),
      purgeExpired: handlePurgeExpired,
    },
  });

  renderContent();
  renderPager();
  renderTreeIfNeeded();
}

/* ---------------------------------------------------------------- startup */

function bindStaticHandlers() {
  els.navTrash.addEventListener('click', async () => {
    if (state.editorOpen) {
      const closed = await editorPanel.close();
      if (!closed) return;
    }
    await actions.loadTrash(1);
  });
  els.navRescan.addEventListener('click', handleRescan);
  els.navRebuild.addEventListener('click', handleRebuildIndex);
  els.navIntegrations.addEventListener('click', openIntegrations);
  els.navGraph.addEventListener('click', () => openGraph());
  els.navBackups.addEventListener('click', openBackups);
  els.navSwitch.addEventListener('click', handleSwitchVault);
  els.searchToggle.addEventListener('click', () => {
    searchBar.focus();
  });
  setupTheme();
  document.addEventListener('keydown', (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      if (!state.vault || palette.isOpen()) return;
      palette.build();
    }
  });

  // A dirty editor is a real unsaved change, so warn before leaving the page.
  window.addEventListener('beforeunload', (event) => {
    if (editorPanel && editorPanel.dirty) {
      event.preventDefault();
      event.returnValue = '';
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && state.editorOpen && !document.querySelector('dialog[open]')) {
      editorPanel.close();
      return;
    }
    if (event.key !== 'Delete' && event.key !== 'F2') return;
    const active = document.activeElement;
    if (!active || !active.closest('tbody')) return;
    const row = active.closest('tr[data-id]');
    if (!row) return;
    const item = state.items.find((entry) => entry.id === row.dataset.id);
    if (!item) return;
    event.preventDefault();
    setState({ selectionId: item.id });
    if (event.key === 'Delete') handleDelete();
    else handleRename();
  });
}

/* ---- theme ---------------------------------------------------------- */

const THEME_ORDER = ['dark', 'light', 'auto'];
const THEME_LABEL = { dark: 'Dark', light: 'Light', auto: 'System' };

function readThemeChoice() {
  try {
    return localStorage.getItem('fono.theme') || 'dark';
  } catch (error) {
    return 'dark';
  }
}

function resolveTheme(choice) {
  if (choice !== 'auto') return choice;
  return window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
}

function applyTheme(choice) {
  const resolved = resolveTheme(choice);
  document.documentElement.dataset.theme = resolved === 'light' ? 'light' : 'dark';
  if (!els.themeToggle) return;
  els.themeToggle.textContent = THEME_LABEL[choice] || 'Dark';
  els.themeToggle.setAttribute(
    'aria-label',
    `Theme: ${(THEME_LABEL[choice] || 'Dark').toLowerCase()}. Click to change.`,
  );
  els.themeToggle.dataset.choice = choice;
}

function setupTheme() {
  if (!els.themeToggle) return;
  applyTheme(readThemeChoice());
  els.themeToggle.addEventListener('click', () => {
    const current = els.themeToggle.dataset.choice || 'dark';
    const next = THEME_ORDER[(THEME_ORDER.indexOf(current) + 1) % THEME_ORDER.length];
    try {
      localStorage.setItem('fono.theme', next);
    } catch (error) { /* storage off: the choice lasts this session only */ }
    applyTheme(next);
  });
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (readThemeChoice() === 'auto') applyTheme('auto');
  });
}

async function start() {
  shell = setupShell();
  bindStaticHandlers();
  subscribe(render);
  render();
  await actions.bootstrap();
  if (state.vault) {
    const prefs = actions.loadPrefs ? actions.loadPrefs() : {};
    if (Array.isArray(prefs.dashboardSections)) {
      setState({ dashboard: { sections: prefs.dashboardSections } });
    }
    treeVersion += 1;
    await tree.reload();
    await actions.loadLibrary();
    await actions.loadIndexStatus();
  }
  render();
  if (state.vault) {
    window.setInterval(() => {
      actions.loadIndexStatus();
    }, 15000);
  }
}

start();
