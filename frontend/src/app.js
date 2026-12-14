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
import { promptDialog, confirmDialog, folderPickerDialog } from './components/dialogs.js';
import { toast, toastError } from './components/toast.js';
import { setupShell } from './layouts/shell.js';
import { EditorPanel } from './pages/editor-panel.js';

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
  navSwitch: document.getElementById('nav-switch'),
};

let treeVersion = 0;
let lastTreeKey = null;
let lastContentKey = null;
let shell = null;

const editorPanel = new EditorPanel({
  host: els.editor,
  onClose: async () => {
    setState({ editorOpen: false });
    await actions.loadFiles({ folderId: state.folderId, page: state.page });
  },
  onSaved: () => {
    // The list shows size and modified date, so keep it in step with saves.
    actions.loadFiles({ folderId: state.folderId, page: state.page, keepSelection: true });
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
  els.navSwitch.disabled = !hasVault;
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
  els.pager.hidden = editing;
  els.toolbar.hidden = editing;
  renderTreeIfNeeded();
  if (editing) return;

  renderToolbar(els.toolbar, {
    mode: state.mode,
    selection: selectedItem(),
    busy: state.busy,
    handlers: {
      newFile: handleNewFile,
      newFolder: handleNewFolder,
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
  els.navSwitch.addEventListener('click', handleSwitchVault);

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

async function start() {
  shell = setupShell();
  bindStaticHandlers();
  subscribe(render);
  render();
  await actions.bootstrap();
  if (state.vault) {
    treeVersion += 1;
    await tree.reload();
  }
  render();
}

start();
