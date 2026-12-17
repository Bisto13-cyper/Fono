/**
 * The editor panel: one open file, its save state, autosave, and the conflict
 * flow when the file changes underneath the editor.
 *
 * Every save goes through PUT /api/files/{id}/content with the version the
 * editor last read, so the server refuses to overwrite a file that changed on
 * disk. Autosave stops the moment a conflict is detected and the user chooses.
 */

import { api } from '../api/client.js';
import { createLiveMarkdownEditor } from '../editors/live-markdown.js';
import { createCsvEditor } from '../editors/csv-editor.js';
import { createCodeEditor } from '../editors/code-editor.js';
import { formatBytes, formatDate, fileKindLabel } from '../utils/format.js';
import { confirmDialog } from '../components/dialogs.js';
import { toast } from '../components/toast.js';
import { renderPagePanel } from './page-panel.js';

const AUTOSAVE_DELAY = 1200;
const POLL_INTERVAL = 5000;

const SAVE_STATES = {
  saved: { label: 'All changes saved', tone: 'ok' },
  dirty: { label: 'Unsaved changes', tone: 'warn' },
  saving: { label: 'Saving…', tone: 'busy' },
  error: { label: 'Save failed', tone: 'error' },
  conflict: { label: 'Changed on disk', tone: 'error' },
};

export class EditorPanel {
  constructor({ host, onClose, onSaved, onOpenItem, pageApi, onLibraryChanged }) {
    this.host = host;
    this.onClose = onClose || (() => {});
    this.onSaved = onSaved || (() => {});
    // Opening another page from a link or a backlink goes through the app.
    this.onOpenItem = onOpenItem || (() => {});
    // Page metadata (title, tags, backlinks) lives behind /api/pages.
    this.pageApi = pageApi || null;
    // Favourites and tags also show in the sidebar, so it is told to refresh.
    this.onLibraryChanged = onLibraryChanged || (() => {});
    this.pageInfo = null;
    this.panelOpen = true;
    this.item = null;
    this.version = null;
    this.dirty = false;
    this.saving = false;
    this.conflict = null;
    this.editor = null;
    this.autosaveTimer = null;
    this.pollTimer = null;
    this.lineEnding = 'lf';
    this.hadBom = false;
    this.open = false;
  }

  isOpen() {
    return this.open;
  }

  async openItem(item) {
    if (this.open && this.item && this.item.id === item.id) return;
    if (!(await this.confirmDiscard())) return;

    this.stopTimers();
    this.item = item;
    this.pageInfo = null;
    this.dirty = false;
    this.saving = false;
    this.conflict = null;
    this.open = true;
    this.host.hidden = false;
    this.renderShell();
    this.setSaveState('saved');

    try {
      const data = await api.getContent(item.id);
      this.data = data;
      this.version = data.version;
      this.lineEnding = data.line_ending;
      this.hadBom = data.had_bom;
      this.renderBody(data);
      this.loadPageInfo();
      this.startPolling();
      if (this.editor && this.editor.focus) this.editor.focus();
    } catch (error) {
      this.renderLoadError(error);
    }
  }

  async close({ force = false } = {}) {
    if (!force && !(await this.confirmDiscard())) return false;
    this.stopTimers();
    this.open = false;
    this.item = null;
    this.editor = null;
    this.dirty = false;
    this.conflict = null;
    this.host.hidden = true;
    this.host.textContent = '';
    this.onClose();
    return true;
  }

  async confirmDiscard() {
    if (!this.dirty) return true;
    return confirmDialog({
      title: 'Discard unsaved changes?',
      message: `"${this.item ? this.item.name : 'This file'}" has changes that are not saved yet.`,
      confirmLabel: 'Discard changes',
      danger: true,
    });
  }

  stopTimers() {
    if (this.autosaveTimer) {
      window.clearTimeout(this.autosaveTimer);
      this.autosaveTimer = null;
    }
    if (this.pollTimer) {
      window.clearInterval(this.pollTimer);
      this.pollTimer = null;
    }
  }

  startPolling() {
    this.stopTimers();
    this.pollTimer = window.setInterval(() => this.checkExternalChange(), POLL_INTERVAL);
  }

  async checkExternalChange() {
    if (!this.open || !this.item || this.saving || this.conflict) return;
    try {
      const latest = await api.getVersion(this.item.id);
      if (latest.version === this.version) return;
      if (!this.dirty) {
        await this.reload({ silent: true });
        toast('Reloaded: the file changed on disk.');
      } else {
        this.conflict = latest;
        this.setSaveState('conflict');
        this.renderConflictBanner(
          'This file changed on disk while you were editing. Your unsaved changes are still here.',
        );
      }
    } catch {
      /* a missing file or a network blip: the next save will report it */
    }
  }

  async reload({ silent = false } = {}) {
    if (!this.item) return;
    try {
      const data = await api.getContent(this.item.id);
      this.data = data;
      this.version = data.version;
      this.lineEnding = data.line_ending;
      this.hadBom = data.had_bom;
      this.conflict = null;
      this.dirty = false;
      this.clearBanner();
      this.renderBody(data);
      this.setSaveState('saved');
      if (!silent) toast('Reloaded from disk.');
    } catch (error) {
      toast(error.message, 'error');
    }
  }

  scheduleSave() {
    if (this.autosaveTimer) window.clearTimeout(this.autosaveTimer);
    this.autosaveTimer = window.setTimeout(() => {
      this.save();
    }, AUTOSAVE_DELAY);
  }

  async save({ force = false } = {}) {
    if (!this.item || !this.editor) return null;
    if (this.saving) return null;
    if (!this.dirty && !force) return null;

    if (this.autosaveTimer) {
      window.clearTimeout(this.autosaveTimer);
      this.autosaveTimer = null;
    }

    this.saving = true;
    this.setSaveState('saving');
    const content = this.editor.getValue();
    try {
      const result = await api.saveContent(this.item.id, {
        content,
        base_version: this.version,
        force,
        line_ending: this.lineEnding,
        had_bom: this.hadBom,
      });
      this.version = result.version;
      this.data = result;
      this.dirty = false;
      this.conflict = null;
      this.clearBanner();
      this.setSaveState('saved');
      this.updateMeta(result);
      this.onSaved(result);
      return result;
    } catch (error) {
      if (error.code === 'content_conflict') {
        this.conflict = error.details || {};
        this.setSaveState('conflict');
        this.renderConflictBanner(
          'This file changed on disk since you opened it. Choose what to keep.',
        );
      } else {
        this.setSaveState('error');
        this.renderConflictBanner(error.message || 'Could not save the file.');
      }
      return null;
    } finally {
      this.saving = false;
    }
  }

  markDirty() {
    if (!this.ready) return;
    this.dirty = true;
    if (!this.conflict) this.setSaveState('dirty');
    this.scheduleSave();
  }

  // -- rendering ---------------------------------------------------------
  renderShell() {
    this.host.textContent = '';
    const shell = document.createElement('section');
    shell.className = 'editor-panel';

    const header = document.createElement('header');
    header.className = 'editor-header';

    const back = document.createElement('button');
    back.type = 'button';
    back.className = 'btn btn-ghost';
    back.textContent = 'Back to files';
    back.addEventListener('click', () => this.close());

    const titles = document.createElement('div');
    titles.className = 'editor-titles';
    const name = document.createElement('h2');
    name.className = 'editor-title';
    // An Arabic title puts its punctuation on the right; the browser decides.
    name.setAttribute('dir', 'auto');
    name.textContent = this.item.name;
    const meta = document.createElement('p');
    meta.className = 'editor-meta';
    meta.dataset.role = 'meta';
    titles.append(name, meta);

    const state = document.createElement('span');
    state.className = 'save-state';
    state.dataset.role = 'save-state';
    state.dataset.tone = 'ok';
    state.textContent = SAVE_STATES.saved.label;

    const actions = document.createElement('div');
    actions.className = 'editor-actions';
    const saveButton = document.createElement('button');
    saveButton.type = 'button';
    saveButton.className = 'btn btn-primary';
    saveButton.textContent = 'Save';
    saveButton.addEventListener('click', () => this.save({ force: Boolean(this.conflict) }));
    actions.append(saveButton);

    header.append(back, titles, state, actions);

    const banner = document.createElement('div');
    banner.className = 'conflict-banner';
    banner.dataset.role = 'banner';
    banner.hidden = true;

    // History: every save kept the text it replaced, as a file in the Vault.
    const historyButton = document.createElement('button');
    historyButton.type = 'button';
    historyButton.className = 'btn btn-ghost';
    historyButton.dataset.role = 'history-button';
    historyButton.textContent = 'History';
    historyButton.setAttribute('aria-expanded', 'false');
    historyButton.addEventListener('click', () => this.toggleHistory());

    const panelButton = document.createElement('button');
    panelButton.type = 'button';
    panelButton.className = 'btn btn-ghost';
    panelButton.textContent = 'Page details';
    panelButton.setAttribute('aria-expanded', this.panelOpen ? 'true' : 'false');
    panelButton.addEventListener('click', () => this.togglePanel());
    actions.prepend(panelButton);
    actions.prepend(historyButton);

    const body = document.createElement('div');
    body.className = 'editor-body';
    body.dataset.role = 'body';

    const panel = document.createElement('aside');
    panel.className = 'page-panel';
    panel.dataset.role = 'page-panel';
    panel.setAttribute('aria-label', 'Page details');
    panel.hidden = !this.panelOpen;

    const history = document.createElement('aside');
    history.className = 'history-panel';
    history.dataset.role = 'history-panel';
    history.setAttribute('aria-label', 'Version history');
    history.hidden = true;

    const split = document.createElement('div');
    split.className = 'editor-split';
    split.append(body, history, panel);

    shell.append(header, banner, split);
    this.host.append(shell);

    this.els = {
      shell,
      header,
      titles,
      name,
      meta,
      state,
      saveButton,
      banner,
      body,
      panel,
      panelButton,
    };
    this.updateMeta(this.data);
  }

  updateMeta(data) {
    if (!this.els) return;
    const item = this.item;
    const size = data && data.size_bytes != null ? data.size_bytes : item.size_bytes;
    const modified = (data && data.modified_at) || item.modified_at;
    this.els.meta.textContent = `${item.rel_path} · ${fileKindLabel(item)} · ${formatBytes(
      size,
    )} · edited ${formatDate(modified)}`;
  }

  setSaveState(key) {
    const config = SAVE_STATES[key] || SAVE_STATES.saved;
    if (!this.els) return;
    this.els.state.textContent = config.label;
    this.els.state.dataset.tone = config.tone;
    this.els.state.dataset.state = key;
  }

  renderConflictBanner(message) {
    if (!this.els) return;
    const banner = this.els.banner;
    banner.hidden = false;
    banner.textContent = '';

    const text = document.createElement('p');
    text.textContent = message;
    banner.append(text);

    const actions = document.createElement('div');
    actions.className = 'conflict-actions';

    const reloadButton = document.createElement('button');
    reloadButton.type = 'button';
    reloadButton.className = 'btn';
    reloadButton.textContent = 'Reload from disk';
    reloadButton.addEventListener('click', async () => {
      this.dirty = false;
      await this.reload();
    });

    const keepButton = document.createElement('button');
    keepButton.type = 'button';
    keepButton.className = 'btn btn-primary';
    keepButton.textContent = 'Save mine anyway';
    keepButton.addEventListener('click', () => {
      this.dirty = true;
      this.save({ force: true });
    });

    actions.append(reloadButton, keepButton);
    banner.append(actions);
  }

  clearBanner() {
    if (!this.els) return;
    this.els.banner.hidden = true;
    this.els.banner.textContent = '';
  }

  renderLoadError(error) {
    const body = this.els.body;
    body.textContent = '';
    const box = document.createElement('div');
    box.className = 'state state-error';
    const heading = document.createElement('h3');
    heading.textContent = 'Could not open this file';
    const text = document.createElement('p');
    text.textContent = error.message || 'Unknown error.';
    box.append(heading, text);
    body.append(box);
    this.setSaveState('error');
  }

  renderBody(data) {
    const body = this.els.body;
    body.textContent = '';
    this.editor = null;
    this.ready = false;
    this.updateMeta(data);

    const item = this.item;
    const ext = (item.ext || '').toLowerCase();
    const assetUrl = (relative) =>
      `/api/files/${encodeURIComponent(item.id)}/asset?path=${encodeURIComponent(relative)}`;

    const notEditable = () => {
      const box = document.createElement('div');
      box.className = 'state';
      const heading = document.createElement('h3');
      heading.textContent = data.is_text ? 'Too large to edit here' : 'Preview only';
      const text = document.createElement('p');
      text.textContent =
        data.reason || 'This file type is not edited in Fono. You can open or download it.';
      const link = document.createElement('a');
      link.className = 'btn';
      link.href = `/api/files/${encodeURIComponent(item.id)}/raw`;
      link.textContent = 'Download / open';
      link.setAttribute('download', item.name);
      box.append(heading, text, link);
      body.append(box);
    };

    if (!data.is_text) {
      if (['.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.avif', '.svg'].includes(ext)) {
        const wrap = document.createElement('div');
        wrap.className = 'image-viewer';
        const image = document.createElement('img');
        image.src = `/api/files/${encodeURIComponent(item.id)}/raw`;
        image.alt = item.name;
        const caption = document.createElement('p');
        caption.className = 'editor-meta';
        caption.textContent = `${formatBytes(data.size_bytes)} · ${item.mime_type || 'image'}`;
        wrap.append(image, caption);
        body.append(wrap);
        this.setSaveState('saved');
        return;
      }
      notEditable();
      return;
    }

    if (!data.editable) {
      notEditable();
      return;
    }

    const onChange = () => this.markDirty();

    if (ext === '.md' || ext === '.markdown') {
      // The live editor: the page is formatted as you type, and the file stays
      // ordinary Markdown.
      this.editor = createLiveMarkdownEditor({
        initial: data.content,
        onChange,
        onSave: () => this.save(),
        assetUrl,
        onRequestImage: () => this.pickImage(),
        onNavigateLink: (target) => this.followLink(target),
      });
    } else if (ext === '.csv' || ext === '.tsv') {
      this.editor = createCsvEditor({
        initial: data.content,
        onChange,
        onSave: () => this.save(),
      });
    } else if (ext === '.html' || ext === '.htm') {
      this.editor = createCodeEditor({
        initial: data.content,
        kind: 'html',
        onChange,
        onSave: () => this.save(),
        assetUrl,
      });
    } else if (ext === '.json') {
      this.editor = createCodeEditor({
        initial: data.content,
        kind: 'json',
        onChange,
        onSave: () => this.save(),
      });
      const formatButton = document.createElement('button');
      formatButton.type = 'button';
      formatButton.className = 'btn editor-format';
      formatButton.textContent = 'Format JSON';
      formatButton.addEventListener('click', () => {
        this.editor.format();
        this.markDirty();
      });
      this.els.header.querySelector('.editor-actions').prepend(formatButton);
    } else {
      this.editor = createCodeEditor({
        initial: data.content,
        kind: 'text',
        onChange,
        onSave: () => this.save(),
      });
    }

    body.append(this.editor.element);
    this.ready = true;
  }

  // -- page details ------------------------------------------------------
  /** Put an earlier version back into the editor and save it. */
  async restoreVersion(content) {
    if (!this.editor) return null;
    if (this.editor.setValue) this.editor.setValue(content);
    this.dirty = true;
    const result = await this.save({ force: false });
    return result;
  }

  /** Open or close the history panel, loading the versions each time. */
  async toggleHistory() {
    const scope = this.els?.shell || this.host;
    const panel = scope?.querySelector('[data-role="history-panel"]');
    const button = scope?.querySelector('[data-role="history-button"]');
    if (!panel) return;
    const open = panel.hidden;
    panel.hidden = !open;
    button?.setAttribute('aria-expanded', open ? 'true' : 'false');
    if (!open) return;
    panel.textContent = 'Loading…';
    let body;
    try {
      body = await api.listVersions(this.item.id);
    } catch (error) {
      panel.textContent = error.message;
      return;
    }
    const versions = body.versions || [];
    panel.textContent = '';

    const title = document.createElement('h3');
    title.className = 'history-title';
    title.textContent = 'History';
    const note = document.createElement('p');
    note.className = 'history-note';
    note.textContent = versions.length
      ? `${versions.length} saved version(s), kept as files in .fono/versions. Click one to see it.`
      : 'No earlier version yet. The next save keeps the text it replaces.';
    panel.append(title, note);

    const list = document.createElement('div');
    list.className = 'history-list';
    versions.forEach((version) => {
      const row = document.createElement('button');
      row.type = 'button';
      row.className = 'history-row';
      row.dataset.name = version.name;
      const when = document.createElement('span');
      when.className = 'history-when';
      const stamp = version.saved_at || '';
      when.textContent = stamp.length >= 15
        ? `${stamp.slice(0, 4)}-${stamp.slice(4, 6)}-${stamp.slice(6, 8)} ${stamp.slice(9, 11)}:${stamp.slice(11, 13)}:${stamp.slice(13, 15)}`
        : stamp;
      const size = document.createElement('span');
      size.className = 'history-size';
      size.textContent = version.size_bytes < 1024
        ? `${version.size_bytes} B`
        : `${Math.round(version.size_bytes / 1024)} KB`;
      row.append(when, size);
      row.addEventListener('click', () => this.previewVersion(version.name, list, panel));
      list.append(row);
    });
    panel.append(list);
  }

  async previewVersion(name, list, panel) {
    let body;
    try {
      body = await api.readVersion(this.item.id, name);
    } catch (error) {
      return;
    }
    list.querySelectorAll('.history-row').forEach((row) => {
      row.classList.toggle('is-chosen', row.dataset.name === name);
    });
    let preview = panel.querySelector('.history-preview');
    if (!preview) {
      preview = document.createElement('div');
      preview.className = 'history-preview';
      panel.append(preview);
    }
    preview.textContent = '';
    const text = document.createElement('pre');
    text.className = 'history-text';
    text.textContent = body.content.slice(0, 4000);
    const actions = document.createElement('div');
    actions.className = 'history-actions';
    const restore = document.createElement('button');
    restore.type = 'button';
    restore.className = 'btn btn-primary';
    restore.textContent = 'Restore this version';
    restore.addEventListener('click', async () => {
      restore.disabled = true;
      restore.textContent = 'Restoring…';
      const saved = await this.restoreVersion(body.content);
      restore.textContent = saved ? 'Restored' : 'Could not restore';
    });
    actions.append(restore);
    preview.append(text, actions);
  }

  togglePanel() {
    this.panelOpen = !this.panelOpen;
    if (!this.els) return;
    this.els.panel.hidden = !this.panelOpen;
    this.els.panelButton.setAttribute('aria-expanded', this.panelOpen ? 'true' : 'false');
    if (this.panelOpen) this.renderPagePanel();
  }

  async loadPageInfo() {
    if (!this.pageApi || !this.item) return;
    // Only Markdown pages have page metadata; asking for a CSV's page would be
    // a 404 in the browser console for nothing.
    const ext = (this.item.ext || '').toLowerCase();
    if (this.item.kind === 'file' && ext !== '.md' && ext !== '.markdown') {
      // A CSV or an image has no page: hide the panel instead of showing an
      // empty one.
      this.pageInfo = null;
      if (this.els) {
        this.els.panel.hidden = true;
        this.els.panelButton.hidden = true;
      }
      return;
    }
    if (this.els) this.els.panelButton.hidden = false;
    const wanted = this.item.id;
    try {
      const info = await this.pageApi.getPage(wanted);
      // The item may have changed while this was in flight.
      if (!this.item || this.item.id !== wanted) return;
      this.pageInfo = info;
    } catch {
      // Not every file is a page (a CSV, an image); the panel just stays empty.
      if (!this.item || this.item.id !== wanted) return;
      this.pageInfo = null;
    }
    if (this.pageInfo && this.pageInfo.page && this.els) {
      // A page with a title of its own shows that title, not the file name.
      this.els.name.textContent = this.pageInfo.page.title;
    }
    this.renderPagePanel();
  }

  renderPagePanel() {
    if (!this.els || !this.els.panel) return;
    renderPagePanel(this.els.panel, {
      page: this.pageInfo,
      handlers: {
        onPatch: async (patch) => {
          try {
            this.pageInfo = await this.pageApi.patchPage(this.item.id, patch);
            if (this.pageInfo && this.pageInfo.page) {
              this.els.name.textContent = this.pageInfo.page.title;
            }
            this.renderPagePanel();
            toast('Page updated.');
          } catch (error) {
            toast(error.message || 'Could not update the page.', 'error');
          }
        },
        onToggleFavorite: async () => {
          try {
            const isFavorite = Boolean(this.pageInfo && this.pageInfo.favorite);
            if (isFavorite) await this.pageApi.removeFavorite(this.item.id);
            else await this.pageApi.addFavorite(this.item.id);
            await this.loadPageInfo();
            this.onLibraryChanged();
            toast(isFavorite ? 'Removed from favourites.' : 'Added to favourites.');
          } catch (error) {
            toast(error.message || 'Could not change the favourite.', 'error');
          }
        },
        onAddTag: async (name) => {
          try {
            await this.pageApi.addTag(this.item.id, name);
            await this.loadPageInfo();
            this.onLibraryChanged();
          } catch (error) {
            toast(error.message || 'Could not add the tag.', 'error');
          }
        },
        onRemoveTag: async (name) => {
          const tag = (this.pageInfo.tags || []).includes(name) ? name : null;
          if (!tag) return;
          try {
            const tags = await this.pageApi.listTags();
            const entry = (tags.tags || []).find((row) => row.name === name);
            if (!entry) return;
            await this.pageApi.removeTag(this.item.id, entry.id);
            await this.loadPageInfo();
            this.onLibraryChanged();
          } catch (error) {
            toast(error.message || 'Could not remove the tag.', 'error');
          }
        },
        onOpenItem: (entry) => {
          if (entry && entry.id) this.onOpenItem({ id: entry.id, name: entry.title });
        },
      },
    });
  }

  /** Follow an internal link from the preview. */
  async followLink(target) {
    let links = (this.pageInfo && this.pageInfo.outgoing_links) || [];
    const wanted = String(target || '').trim();
    const decoded = (() => {
      try {
        return decodeURIComponent(wanted);
      } catch {
        return wanted;
      }
    })();
    const clean = decoded.replace(/^\.\//, '').split('#')[0];
    const pick = () =>
      links.find((link) => link.raw_target === decoded) ||
      links.find((link) => link.raw_target === clean) ||
      links.find((link) => link.raw_target.toLowerCase() === clean.toLowerCase());

    let match = pick();
    if (!match) {
      // The panel may not have loaded yet: ask the server before giving up.
      await this.loadPageInfo();
      links = (this.pageInfo && this.pageInfo.outgoing_links) || [];
      match = pick();
    }
    if (match && match.resolved && match.target_id) {
      this.onOpenItem({ id: match.target_id, name: match.target_title });
      return;
    }
    toast(`"${clean}" is not a page in this Vault yet.`, 'warn');
  }

  // -- image insertion ---------------------------------------------------
  pickImage() {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/*';
    input.addEventListener('change', async () => {
      const file = input.files && input.files[0];
      if (!file) return;
      try {
        const result = await api.uploadAttachment(this.item.id, file);
        if (this.editor && this.editor.insertImage) {
          this.editor.insertImage(result.markdown_path, file.name.replace(/\.[^.]+$/, ''));
          this.markDirty();
        } else if (this.editor && this.editor.insert) {
          this.editor.insert(result.markdown_snippet);
          this.markDirty();
        }
        toast(`Added ${result.markdown_path}`);
      } catch (error) {
        toast(error.message || 'Could not add the image.', 'error');
      }
    });
    input.click();
  }
}
