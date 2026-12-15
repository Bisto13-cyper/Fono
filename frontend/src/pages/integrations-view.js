/**
 * Integrations: Notion and Google Sheets.
 *
 * The screen never shows a credential. It says whether each provider is
 * configured, where the credential came from, and the exact steps to create one.
 * Import and export are separate buttons because they are separate actions.
 */

import { promptDialog, confirmDialog } from '../components/dialogs.js';
import { toast } from '../components/toast.js';

function stateChip(provider) {
  const chip = document.createElement('span');
  const state = provider.state || (provider.configured ? 'configured' : 'unconfigured');
  chip.className = `chip provider-state state-${state}`;
  chip.textContent =
    state === 'connected'
      ? 'Connected'
      : state === 'invalid'
        ? 'Credential refused'
        : provider.configured
          ? 'Configured'
          : 'Not configured';
  return chip;
}

function providerCard(provider, handlers) {
  const card = document.createElement('section');
  card.className = 'provider-card';
  card.dataset.provider = provider.provider;

  const head = document.createElement('header');
  head.className = 'provider-head';
  const name = document.createElement('h2');
  name.className = 'provider-name';
  name.textContent = provider.provider === 'notion' ? 'Notion' : 'Google Sheets';
  head.append(name, stateChip(provider));
  card.append(head);

  const facts = document.createElement('p');
  facts.className = 'provider-facts';
  if (provider.configured) {
    facts.textContent = `Credential found in ${provider.source === 'environment' ? 'the environment' : 'integrations.json'} · fingerprint ${provider.fingerprint}`;
  } else {
    facts.textContent = `Missing: ${provider.missing.join(', ')}. Local features keep working without it.`;
  }
  card.append(facts);

  if (provider.last_error && !provider.testResult) {
    const error = document.createElement('p');
    error.className = 'provider-error';
    error.textContent = `Last error: ${provider.last_error}`;
    card.append(error);
  }

  const steps = document.createElement('details');
  steps.className = 'provider-steps';
  steps.open = !provider.configured;
  const summary = document.createElement('summary');
  summary.textContent = provider.configured
    ? 'How this credential works'
    : 'How to create this credential (step by step)';
  const list = document.createElement('ol');
  const urlPattern = /(https?:\/\/[^\s,)]+)/g;
  const envPattern = /\b(FONO_[A-Z_]+)\b/g;
  for (const step of provider.setup_steps || []) {
    const li = document.createElement('li');
    // Plain text first; links and environment variable names are then made
    // usable, without ever running or copying a secret.
    const parts = step.split(urlPattern);
    parts.forEach((part, index) => {
      if (index % 2 === 1) {
        const link = document.createElement('a');
        link.href = part;
        link.target = '_blank';
        link.rel = 'noreferrer noopener';
        link.textContent = part;
        li.append(link);
      } else {
        li.append(document.createTextNode(part));
      }
    });
    const variables = [...new Set(step.match(envPattern) || [])];
    // One button per name: a step that sets three values should let the user
    // copy each of them on its own.
    for (const variable of variables) {
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'btn btn-ghost step-copy';
      copy.dataset.name = variable;
      copy.textContent = `Copy ${variable}`;
      copy.addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(variable);
          copy.textContent = 'Copied';
          window.setTimeout(() => {
            copy.textContent = `Copy ${variable}`;
          }, 1500);
        } catch {
          copy.textContent = variable;
        }
      });
      li.append(copy);
    }
    list.append(li);
  }
  steps.append(summary, list);

  if (provider.testResult) {
    const result = document.createElement('p');
    result.className = provider.testResult.ok ? 'provider-test-ok' : 'provider-test-fail';
    result.textContent = provider.testResult.ok
      ? `Connection works. ${provider.testResult.summary}`
      : `Connection failed: ${provider.testResult.message}`;
    card.append(result);
    if (provider.testResult.hint) {
      const hint = document.createElement('p');
      hint.className = 'provider-hint-ar';
      hint.lang = 'ar';
      hint.dir = 'rtl';
      hint.textContent = provider.testResult.hint;
      card.append(hint);
    }
  }

  const actions = document.createElement('div');
  actions.className = 'provider-actions';

  const button = (label, action, { primary = false, disabled = false } = {}) => {
    const element = document.createElement('button');
    element.type = 'button';
    element.className = `btn${primary ? ' btn-primary' : ''}`;
    element.textContent = label;
    element.disabled = disabled || !provider.configured;
    if (!provider.configured) element.title = 'Configure this provider first';
    element.addEventListener('click', action);
    actions.append(element);
    return element;
  };

  const test = document.createElement('button');
  test.type = 'button';
  test.className = 'btn';
  test.textContent = provider.testing ? 'Testing…' : 'Test connection';
  test.disabled = !provider.configured || provider.testing;
  test.addEventListener('click', () => handlers.testConnection(provider.provider));
  actions.append(test);

  if (provider.provider === 'notion') {
    button('Browse pages', () => handlers.browseNotion(), { primary: true });
    button('Import a page', () => handlers.importNotion());
    button('Export a page', () => handlers.exportNotion());
  } else {
    button('Browse spreadsheets', () => handlers.browseSheets(), { primary: true });
    button('Import a sheet', () => handlers.importSheet());
    button('Export a CSV', () => handlers.exportCsv());
  }
  card.append(actions);
  // The steps come last: the buttons that use the credential stay reachable
  // even when the whole step list is open.
  card.append(steps);
  return card;
}

/**
 * The export panel: one row per destination, each saying in plain words what
 * goes into the file and what stays behind, then a picker and a result line.
 */
function exportRow({ title, format, includes, leavesOut, hint, onPick }) {
  const row = document.createElement('div');
  row.className = 'export-row';
  row.dataset.format = format;

  const head = document.createElement('div');
  head.className = 'export-head';
  const name = document.createElement('h4');
  name.textContent = title;
  const badge = document.createElement('span');
  badge.className = 'export-badge';
  badge.textContent = format === 'google_sheets' ? 'Google Sheets' : format === 'notion' ? 'Notion' : 'This machine';
  head.append(name, badge);

  const list = document.createElement('dl');
  list.className = 'export-facts';
  const fact = (label, text, className) => {
    const dt = document.createElement('dt');
    dt.textContent = label;
    const dd = document.createElement('dd');
    dd.className = className;
    dd.textContent = text;
    list.append(dt, dd);
  };
  fact('Goes in', includes, 'export-in');
  fact('Stays out', leavesOut, 'export-out');
  if (hint) fact('Note', hint, 'export-note');

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn btn-primary export-run';
  button.textContent = `Export with ${title.toLowerCase()}`;
  button.addEventListener('click', () => onPick(row));

  const result = document.createElement('p');
  result.className = 'export-result';
  result.hidden = true;

  row.append(head, list, button, result);
  return row;
}

export function renderExportPanel(container, { files, busy, handlers }) {
  const section = document.createElement('section');
  section.className = 'export-panel';

  const title = document.createElement('h3');
  title.className = 'section-title';
  title.textContent = 'Export';

  const intro = document.createElement('p');
  intro.className = 'export-intro';
  intro.textContent =
    files.length
      ? `${files.length} file(s) in this Vault can be exported. Pick a destination, then a file: you see exactly what goes in before anything is written.`
      : 'Nothing to export yet: a page needs to be .md, .csv or .html.';

  section.append(title, intro);

  const rows = [
    {
      title: 'Markdown file',
      format: 'markdown',
      includes: 'The page text, its links, tables, toggles and images as Markdown, plus a small frontmatter block with the page id.',
      leavesOut: 'Other pages, the index, your tags outside the frontmatter, and anything in Trash.',
      hint: 'A copy lands in the folder you choose; the original page is not moved.',
      run: handlers.exportMarkdown,
    },
    {
      title: 'Google Sheets',
      format: 'google_sheets',
      includes: 'The rows of a .csv file, header included, into the sheet and tab you name.',
      leavesOut: 'Formatting, formulas and other tabs of that spreadsheet are untouched.',
      hint: 'Append adds rows; replace clears the sheet first and keeps the old values in the job record.',
      run: handlers.exportSheets,
    },
    {
      title: 'Notion page',
      format: 'notion',
      includes: 'A new Notion page under the parent you name: headings, lists, quotes, code and toggles.',
      leavesOut: 'Local images are not uploaded; they stay as local paths in the page text.',
      run: handlers.exportNotion,
    },
  ];

  for (const row of rows) {
    section.append(
      exportRow({
        ...row,
        onPick: async (element) => {
          const result = element.querySelector('.export-result');
          result.hidden = false;
          result.textContent = 'Choosing a file…';
          const outcome = await row.run();
          if (!outcome) {
            result.hidden = true;
            return;
          }
          result.textContent = outcome;
        },
      }),
    );
  }
  section.dataset.busy = busy ? 'true' : 'false';
  container.append(section);
  return section;
}

export function renderIntegrations(container, { status, jobs, busy, handlers }) {
  container.textContent = '';

  const intro = document.createElement('div');
  intro.className = 'state integrations-intro';
  const heading = document.createElement('h2');
  heading.textContent = 'Integrations';
  const text = document.createElement('p');
  text.textContent =
    'Import and export are separate actions. Nothing is overwritten without asking, and a replaced local file is backed up first. Credentials stay on this machine and are never shown here.';
  intro.append(heading, text);
  container.append(intro);

  if (!status) {
    const note = document.createElement('p');
    note.className = 'panel-empty';
    note.textContent = 'Loading integration status…';
    container.append(note);
    return;
  }

  if (handlers.exportMarkdown) {
    renderExportPanel(container, {
      files: handlers.exportFiles || [],
      busy,
      handlers,
    });
  }

  if (status.progress) {
    const progress = document.createElement('div');
    progress.className = 'integration-progress';
    const label = document.createElement('span');
    const { done, total, step } = status.progress;
    label.textContent = `${step || 'working'}${total ? ` · ${done}/${total}` : ''}`;
    const bar = document.createElement('progress');
    bar.max = Math.max(total || 1, 1);
    bar.value = Math.min(done || 0, bar.max);
    progress.append(label, bar);
    container.append(progress);
  }

  const grid = document.createElement('div');
  grid.className = 'provider-grid';
  for (const provider of status.providers) {
    grid.append(providerCard(provider, handlers));
  }
  container.append(grid);

  const historyTitle = document.createElement('h3');
  historyTitle.className = 'section-title';
  historyTitle.textContent = 'Recent import and export jobs';
  container.append(historyTitle);

  if (!jobs || !jobs.length) {
    const note = document.createElement('p');
    note.className = 'panel-empty';
    note.textContent = 'No imports or exports yet.';
    container.append(note);
    return;
  }

  const list = document.createElement('ul');
  list.className = 'job-list';
  for (const job of jobs) {
    const li = document.createElement('li');
    li.className = `job job-${job.status}`;
    const main = document.createElement('div');
    main.className = 'job-main';
    const summary = document.createElement('span');
    summary.className = 'job-summary';
    summary.textContent = job.summary || `${job.direction} ${job.kind}`;
    const meta = document.createElement('span');
    meta.className = 'job-meta';
    const when = job.created_at ? new Date(job.created_at).toLocaleString() : '';
    meta.textContent = `${job.provider} · ${job.direction} · ${job.status}${job.warnings ? ` · ${job.warnings} warning(s)` : ''} · ${when}`;
    main.append(summary, meta);
    li.append(main);
    if (job.backup_path) {
      const backup = document.createElement('span');
      backup.className = 'job-backup';
      backup.textContent = `backup: ${job.backup_path}`;
      li.append(backup);
    }
    list.append(li);
  }
  container.append(list);
}

/** Ask for the ids an import or export needs, then run it. */
export async function askNotionImport({ lastPageId = '' } = {}) {
  const pageId = await promptDialog({
    title: 'Import a Notion page',
    label: 'Notion page id or URL',
    value: lastPageId || '',
    hint: 'Paste the page link (app.notion.com/p/... or notion.so/...) or just its 32-character id. Share the page with your integration in Notion first, otherwise Notion answers 404.',
    confirmLabel: 'Next',
  });
  if (!pageId) return null;
  const replace = await confirmDialog({
    title: 'Replace a local copy?',
    message:
      'If this page was imported before, importing again overwrites the local file. Choose Cancel to keep the existing copy.',
    confirmLabel: 'Replace if it exists',
    danger: true,
  });
  return { page_id: pageId.trim(), replace: Boolean(replace) };
}

export async function askNotionExport() {
  const itemId = await promptDialog({
    title: 'Export a page to Notion',
    label: 'Local page id',
    value: '',
    hint: 'Copy the id from the page URL in Fono, or use the page menu.',
    confirmLabel: 'Next',
  });
  if (!itemId) return null;
  const parent = await promptDialog({
    title: 'Parent Notion page',
    label: 'Parent page id',
    value: '',
    hint: 'Fono creates a new page inside it. Nothing existing is changed.',
    confirmLabel: 'Export',
  });
  if (!parent) return null;
  return { item_id: itemId.trim(), parent_page_id: parent.trim() };
}

export async function askSheetImport({ lastSpreadsheetId = '', lastSheet = '' } = {}) {
  const spreadsheetId = await promptDialog({
    title: 'Import a Google Sheet',
    label: 'Spreadsheet id',
    value: lastSpreadsheetId || '',
    hint: 'The long id in the sheet URL between /d/ and /edit. The last one you used is filled in.',
    confirmLabel: 'Next',
  });
  if (!spreadsheetId) return null;
  const sheet = await promptDialog({
    title: 'Which sheet?',
    label: 'Sheet (tab) name',
    value: lastSheet || 'Sheet1',
    confirmLabel: 'Next',
  });
  if (!sheet) return null;
  const replace = await confirmDialog({
    title: 'Replace a local file?',
    message: 'If a CSV with that name exists, it is backed up and then overwritten.',
    confirmLabel: 'Replace if it exists',
    danger: true,
  });
  return { spreadsheet_id: spreadsheetId.trim(), sheet: sheet.trim(), replace: Boolean(replace) };
}

export async function askCsvExport({ lastSpreadsheetId = '', lastSheet = '', itemId = '' } = {}) {
  // When the export panel already picked the file, do not ask for its id again.
  let chosen = itemId;
  if (!chosen) {
    chosen = await promptDialog({
      title: 'Export a CSV',
      label: 'Local CSV item id',
      value: '',
      confirmLabel: 'Next',
    });
  }
  if (!chosen) return null;
  const spreadsheetId = await promptDialog({
    title: 'Destination spreadsheet',
    label: 'Spreadsheet id',
    value: lastSpreadsheetId || '',
    confirmLabel: 'Next',
  });
  if (!spreadsheetId) return null;
  const sheet = await promptDialog({
    title: 'Destination sheet',
    label: 'Sheet (tab) name',
    value: lastSheet || 'Sheet1',
    confirmLabel: 'Next',
  });
  if (!sheet) return null;
  const replace = await confirmDialog({
    title: 'Append or replace?',
    message:
      'Append adds rows below what is already in the sheet. Replace clears it first, and the old values are saved in the job record.',
    confirmLabel: 'Replace the sheet',
    cancelLabel: 'Append instead',
  });
  return {
    item_id: chosen.trim(),
    spreadsheet_id: spreadsheetId.trim(),
    sheet: sheet.trim(),
    mode: replace ? 'replace' : 'append',
    confirm_replace: Boolean(replace),
  };
}

export function integrationsError(container, message) {
  container.textContent = '';
  const box = document.createElement('div');
  box.className = 'state state-error';
  const heading = document.createElement('h3');
  heading.textContent = 'Integrations are unavailable';
  const text = document.createElement('p');
  text.textContent = message;
  box.append(heading, text);
  container.append(box);
  toast(message, 'error');
}
