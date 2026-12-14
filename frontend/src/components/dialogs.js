/**
 * Modal helpers built on the native <dialog> element, so focus handling,
 * Escape and the backdrop come from the browser and work on touch devices.
 *
 * Each helper returns a Promise that resolves when the dialog closes.
 */

function mount(dialog) {
  document.body.append(dialog);
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener(
      'close',
      () => {
        const value = dialog.returnValue;
        dialog.remove();
        resolve(value);
      },
      { once: true },
    );
  });
}

function buildDialog(html) {
  const dialog = document.createElement('dialog');
  dialog.innerHTML = html;
  return dialog;
}

export function promptDialog({
  title,
  label,
  value = '',
  hint = '',
  confirmLabel = 'Save',
  validate = null,
}) {
  const dialog = buildDialog(`
    <div class="dialog-body">
      <h2 class="dialog-title"></h2>
      <div class="dialog-field">
        <label for="fono-prompt-input"></label>
        <input id="fono-prompt-input" type="text" autocomplete="off" spellcheck="false" />
      </div>
      <p class="dialog-hint"></p>
      <p class="dialog-error" hidden></p>
    </div>
    <div class="dialog-actions">
      <button class="btn" type="button" data-action="cancel">Cancel</button>
      <button class="btn btn-primary" type="button" data-action="ok"></button>
    </div>
  `);

  dialog.querySelector('.dialog-title').textContent = title;
  dialog.querySelector('label').textContent = label;
  dialog.querySelector('.dialog-hint').textContent = hint;
  dialog.querySelector('[data-action="ok"]').textContent = confirmLabel;

  const input = dialog.querySelector('input');
  const errorBox = dialog.querySelector('.dialog-error');
  input.value = value;

  const submit = () => {
    const next = input.value.trim();
    if (!next) {
      errorBox.textContent = 'A name is required.';
      errorBox.hidden = false;
      input.focus();
      return;
    }
    if (validate) {
      const message = validate(next);
      if (message) {
        errorBox.textContent = message;
        errorBox.hidden = false;
        input.focus();
        return;
      }
    }
    dialog.returnValue = next;
    dialog.close();
  };

  dialog.querySelector('[data-action="ok"]').addEventListener('click', submit);
  dialog.querySelector('[data-action="cancel"]').addEventListener('click', () => {
    dialog.returnValue = '';
    dialog.close();
  });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      submit();
    }
  });

  const closed = mount(dialog);
  window.setTimeout(() => {
    input.focus();
    input.select();
  }, 30);

  return closed.then((result) => result || null);
}

export function confirmDialog({
  title,
  message,
  confirmLabel = 'Confirm',
  cancelLabel = 'Cancel',
  danger = false,
}) {
  const dialog = buildDialog(`
    <div class="dialog-body">
      <h2 class="dialog-title"></h2>
      <p class="dialog-text"></p>
    </div>
    <div class="dialog-actions">
      <button class="btn" type="button" data-action="cancel">Cancel</button>
      <button class="btn" type="button" data-action="ok"></button>
    </div>
  `);
  dialog.querySelector('.dialog-title').textContent = title;
  dialog.querySelector('.dialog-text').textContent = message;

  const ok = dialog.querySelector('[data-action="ok"]');
  ok.textContent = confirmLabel;
  ok.classList.add(danger ? 'btn-danger' : 'btn-primary');

  ok.addEventListener('click', () => {
    dialog.returnValue = 'yes';
    dialog.close();
  });
  dialog.querySelector('[data-action="cancel"]').addEventListener('click', () => {
    dialog.returnValue = '';
    dialog.close();
  });

  return mount(dialog).then((result) => result === 'yes');
}

/**
 * Pick a destination folder by walking the tree one level at a time.
 * Clicking a folder opens it; the primary button confirms the folder shown.
 */
export function folderPickerDialog({
  title,
  message,
  loadTree,
  initialFolderId = null,
  isDisabled = null,
  confirmLabel = 'Choose this folder',
}) {
  const dialog = buildDialog(`
    <div class="dialog-body">
      <h2 class="dialog-title"></h2>
      <p class="dialog-text"></p>
      <div class="breadcrumbs" data-role="path"></div>
      <div class="folder-picker" data-role="folders"></div>
      <p class="dialog-error" hidden data-role="error"></p>
    </div>
    <div class="dialog-actions">
      <button class="btn" type="button" data-action="cancel">Cancel</button>
      <button class="btn btn-primary" type="button" data-action="ok"></button>
    </div>
  `);

  dialog.querySelector('.dialog-title').textContent = title;
  dialog.querySelector('.dialog-text').textContent = message;
  dialog.querySelector('[data-action="ok"]').textContent = confirmLabel;

  const pathBox = dialog.querySelector('[data-role="path"]');
  const listBox = dialog.querySelector('[data-role="folders"]');
  const errorBox = dialog.querySelector('[data-role="error"]');

  let currentId = initialFolderId;
  let chosenId = initialFolderId;

  async function render() {
    listBox.textContent = 'Loading…';
    errorBox.hidden = true;
    try {
      const data = await loadTree(currentId);
      chosenId = data.parent.id;
      pathBox.textContent = '';
      const crumb = document.createElement('span');
      crumb.className = 'crumb';
      crumb.setAttribute('aria-current', 'page');
      crumb.textContent = data.parent.rel_path || 'Vault root';
      pathBox.append(crumb);

      listBox.textContent = '';
      if (data.folders.length === 0) {
        const empty = document.createElement('p');
        empty.className = 'tree-empty';
        empty.textContent = 'No subfolders here. Choose this folder instead.';
        listBox.append(empty);
        return;
      }
      for (const folder of data.folders) {
        const row = document.createElement('div');
        row.className = 'tree-row';
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'tree-label';
        button.textContent = folder.name;
        button.disabled = isDisabled ? Boolean(isDisabled(folder)) : false;
        button.addEventListener('click', () => {
          currentId = folder.id;
          render();
        });
        row.append(button);
        listBox.append(row);
      }
    } catch (error) {
      errorBox.textContent = error.message || 'Could not load folders.';
      errorBox.hidden = false;
    }
  }

  dialog.querySelector('[data-action="cancel"]').addEventListener('click', () => {
    dialog.returnValue = '';
    dialog.close();
  });
  dialog.querySelector('[data-action="ok"]').addEventListener('click', () => {
    dialog.returnValue = chosenId || 'root';
    dialog.close();
  });

  render();
  return mount(dialog).then((result) => result || null);
}
