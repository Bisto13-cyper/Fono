/**
 * Backup and restore.
 *
 * The screen shows the backups Fono made, lets the user make one, validate one,
 * and restore one into a folder they choose. Restoring over the open Vault is
 * refused by the server unless it is confirmed here first, in a separate dialog.
 */

import { promptDialog, confirmDialog } from '../components/dialogs.js';
import { toast } from '../components/toast.js';

export function renderBackups(container, { backups, busy, handlers }) {
  container.textContent = '';

  const intro = document.createElement('div');
  intro.className = 'state integrations-intro';
  const heading = document.createElement('h2');
  heading.textContent = 'Backup and restore';
  const text = document.createElement('p');
  text.textContent =
    'A backup is a folder holding a copy of every file, a consistent copy of the database, and a manifest with checksums. A restore is validated before anything is written.';
  intro.append(heading, text);
  container.append(intro);

  const actions = document.createElement('div');
  actions.className = 'provider-actions';
  const make = document.createElement('button');
  make.type = 'button';
  make.className = 'btn btn-primary';
  make.textContent = 'Back up now';
  make.title = 'Writes a backup inside .fono/backups';
  make.disabled = busy;
  make.addEventListener('click', () => handlers.createBackup());
  const makeElsewhere = document.createElement('button');
  makeElsewhere.type = 'button';
  makeElsewhere.className = 'btn';
  makeElsewhere.textContent = 'Back up to a folder…';
  makeElsewhere.disabled = busy;
  makeElsewhere.addEventListener('click', () => handlers.createBackupElsewhere());
  const restoreFrom = document.createElement('button');
  restoreFrom.type = 'button';
  restoreFrom.className = 'btn';
  restoreFrom.textContent = 'Restore from a folder…';
  restoreFrom.disabled = busy;
  restoreFrom.addEventListener('click', () => handlers.restoreFrom());
  const validate = document.createElement('button');
  validate.type = 'button';
  validate.className = 'btn';
  validate.textContent = 'Validate a backup…';
  validate.disabled = busy;
  validate.addEventListener('click', () => handlers.validate());
  actions.append(make, makeElsewhere, restoreFrom, validate);
  container.append(actions);

  const listTitle = document.createElement('h3');
  listTitle.className = 'section-title';
  listTitle.textContent = 'Backups Fono made for this Vault';
  container.append(listTitle);

  if (!backups || !backups.backups || !backups.backups.length) {
    const empty = document.createElement('p');
    empty.className = 'panel-empty';
    empty.textContent = `No backups yet. Fono writes them under ${backups ? backups.root : '.fono/backups'}.`;
    container.append(empty);
    return;
  }

  const list = document.createElement('ul');
  list.className = 'job-list';
  for (const entry of backups.backups) {
    const manifest = entry.manifest || {};
    const li = document.createElement('li');
    li.className = `job${entry.valid ? '' : ' job-failed'}`;

    const main = document.createElement('div');
    main.className = 'job-main';
    const name = document.createElement('span');
    name.className = 'job-summary';
    name.textContent = `${entry.name} · ${manifest.files ?? '?'} files · ${manifest.bytes ?? 0} bytes`;
    const meta = document.createElement('span');
    meta.className = 'job-meta';
    meta.textContent = `${manifest.created_at || 'unknown date'} · schema ${manifest.schema_version ?? '?'} · ${manifest.app_version || '?'}`;
    main.append(name, meta);
    li.append(main);

    const row = document.createElement('div');
    row.className = 'provider-actions';
    const restore = document.createElement('button');
    restore.type = 'button';
    restore.className = 'btn';
    restore.textContent = 'Restore this backup';
    restore.disabled = busy || !entry.valid;
    restore.addEventListener('click', () => handlers.restore(entry));
    const check = document.createElement('button');
    check.type = 'button';
    check.className = 'btn btn-ghost';
    check.textContent = 'Validate';
    check.addEventListener('click', () => handlers.validate(entry.path));
    row.append(restore, check);
    li.append(row);
    list.append(li);
  }
  container.append(list);
}

export async function askBackupDestination() {
  return promptDialog({
    title: 'Back up this Vault',
    label: 'Destination folder (absolute path, must be empty)',
    value: '',
    hint: 'Leave it empty to let Fono use .fono/backups inside the Vault.',
    confirmLabel: 'Back up',
  });
}

export async function askRestoreDestination() {
  return promptDialog({
    title: 'Restore into a folder',
    label: 'Absolute path for the restored Vault',
    value: '',
    hint: 'Use a new or empty folder. Your current Vault is not touched.',
    confirmLabel: 'Restore',
  });
}

export async function askBackupPath() {
  return promptDialog({
    title: 'Validate a backup',
    label: 'Path to a backup folder',
    value: '',
    hint: 'The folder that contains manifest.json.',
    confirmLabel: 'Validate',
  });
}

export async function confirmRestoreOverActive() {
  return confirmDialog({
    title: 'Restore over the open Vault?',
    message:
      'This replaces every file in the Vault Fono has open. Fono does not delete anything it did not restore, but anything newer in the Vault will be overwritten. This cannot be undone.',
    confirmLabel: 'Restore over the open Vault',
    danger: true,
  });
}

export function backupResultToast(result, kind) {
  if (kind === 'backup') {
    toast(`Backup written to ${result.path} (${result.files_copied} files).`);
  } else if (kind === 'restore') {
    toast(`Restored ${result.files_restored} files into ${result.path}. ${result.next_step}`, 'info', 8000);
  }
}
