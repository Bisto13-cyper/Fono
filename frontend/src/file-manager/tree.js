/**
 * Lazy folder tree.
 *
 * One request per expanded folder: the tree never asks for the whole Vault.
 * Children are cached until the tree is reloaded after a structural change.
 */

import { api } from '../api/client.js';

export class FolderTree {
  constructor({ root, onSelect, getCurrentFolderId }) {
    this.root = root;
    this.onSelect = onSelect;
    this.getCurrentFolderId = getCurrentFolderId;
    this.cache = new Map(); // parentId ('' for root) -> folders[]
    this.expanded = new Set();
    this.loading = new Set();
  }

  key(parentId) {
    return parentId || 'root';
  }

  async load(parentId) {
    const key = this.key(parentId);
    this.loading.add(key);
    this.render();
    try {
      const data = await api.tree(parentId);
      this.cache.set(key, data.folders);
      return data.folders;
    } finally {
      this.loading.delete(key);
    }
  }

  /** Reload the tree, keeping the folders the user had open. */
  async reload() {
    this.cache.clear();
    try {
      await this.load(null);
      for (const id of Array.from(this.expanded)) {
        await this.load(id);
      }
    } catch (error) {
      this.root.textContent = '';
      const message = document.createElement('p');
      message.className = 'tree-empty';
      message.textContent = error.message || 'Could not load folders.';
      this.root.append(message);
      return;
    }
    this.render();
  }

  async expand(folderId) {
    this.expanded.add(folderId);
    if (!this.cache.has(this.key(folderId))) {
      try {
        await this.load(folderId);
      } catch (error) {
        this.expanded.delete(folderId);
        throw error;
      }
    }
    this.render();
  }

  collapse(folderId) {
    this.expanded.delete(folderId);
    this.render();
  }

  render() {
    const current = this.getCurrentFolderId();
    this.root.textContent = '';

    const rootRow = this.buildRow(
      { id: null, name: 'All files', rel_path: '', has_children: true },
      { isRoot: true, current, depth: 0 },
    );
    const rootItem = document.createElement('li');
    rootItem.setAttribute('role', 'treeitem');
    rootItem.setAttribute('aria-expanded', 'true');
    rootItem.append(rootRow);

    const childrenHost = document.createElement('ul');
    childrenHost.setAttribute('role', 'group');
    rootItem.append(childrenHost);

    const rootList = document.createElement('ul');
    rootList.append(rootItem);
    this.root.append(rootList);

    this.renderChildren(childrenHost, null, current, 1);
  }

  renderChildren(host, parentId, current, depth) {
    host.textContent = '';
    const key = this.key(parentId);

    if (this.loading.has(key) && !this.cache.has(key)) {
      const loading = document.createElement('li');
      loading.className = 'tree-loading';
      loading.textContent = 'Loading…';
      host.append(loading);
      return;
    }

    const folders = this.cache.get(key);
    if (!folders) return;

    if (folders.length === 0) {
      const empty = document.createElement('li');
      empty.className = 'tree-empty';
      empty.textContent = 'No subfolders';
      host.append(empty);
      return;
    }

    for (const folder of folders) {
      const row = this.buildRow(folder, { current, depth });
      const item = document.createElement('li');
      item.setAttribute('role', 'treeitem');
      item.setAttribute('aria-expanded', this.expanded.has(folder.id) ? 'true' : 'false');
      item.append(row);
      if (this.expanded.has(folder.id)) {
        const sublist = document.createElement('ul');
        sublist.setAttribute('role', 'group');
        item.append(sublist);
        this.renderChildren(sublist, folder.id, current, depth + 1);
      }
      host.append(item);
    }
  }

  buildRow(folder, { isRoot = false, current, depth }) {
    const row = document.createElement('div');
    row.className = 'tree-row';
    if (folder.id && folder.id === current) row.dataset.current = 'true';

    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'tree-toggle';
    const expanded = this.expanded.has(folder.id);
    toggle.textContent = expanded ? '▾' : '▸';
    toggle.setAttribute(
      'aria-label',
      `${expanded ? 'Collapse' : 'Expand'} ${folder.name}`,
    );
    toggle.disabled = !folder.has_children && !isRoot;
    toggle.addEventListener('click', async (event) => {
      event.stopPropagation();
      if (expanded) {
        this.collapse(folder.id);
      } else {
        await this.expand(folder.id);
      }
    });
    row.append(toggle);

    const label = document.createElement('button');
    label.type = 'button';
    label.className = 'tree-label';
    label.textContent = isRoot ? 'All files' : folder.name;
    if (folder.id && folder.id === current) label.dataset.current = 'true';
    label.title = folder.rel_path || 'Vault root';
    label.addEventListener('click', () => {
      this.onSelect(folder.id);
      if (folder.has_children && !this.expanded.has(folder.id)) {
        this.expand(folder.id).catch(() => {});
      }
    });
    row.append(label);

    return row;
  }
}
