/**
 * Template picker: choose one of the Vault's templates and create a page from
 * it.
 *
 * Templates live in `.fono/templates` inside the Vault, so they are ordinary
 * Markdown files the user can edit with any editor.
 */

function buildDialog() {
  const dialog = document.createElement('dialog');
  dialog.className = 'template-dialog';
  dialog.innerHTML = `
    <div class="dialog-body">
      <h2 class="dialog-title">New page from a template</h2>
      <p class="dialog-hint">Templates are Markdown files in <code>.fono/templates</code>.</p>
      <ul class="template-list" role="list"></ul>
      <div class="dialog-field">
        <label for="fono-template-name">New file name</label>
        <input id="fono-template-name" type="text" autocomplete="off" spellcheck="false" />
      </div>
      <p class="dialog-error" hidden></p>
    </div>
    <div class="dialog-actions">
      <button class="btn" type="button" data-action="cancel">Cancel</button>
      <button class="btn btn-primary" type="button" data-action="ok">Create page</button>
    </div>
  `;
  return dialog;
}

export function templatePickerDialog({ templates, suggestedName = 'Untitled.md' }) {
  const dialog = buildDialog();
  const list = dialog.querySelector('.template-list');
  const nameInput = dialog.querySelector('input');
  const errorBox = dialog.querySelector('.dialog-error');
  nameInput.value = suggestedName;

  let chosen = templates[0] ? templates[0].name : null;

  for (const template of templates) {
    const li = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `template-option${template.name === chosen ? ' is-selected' : ''}`;
    button.dataset.name = template.name;

    const title = document.createElement('span');
    title.className = 'template-name';
    title.textContent = template.title || template.name;

    const preview = document.createElement('span');
    preview.className = 'template-preview';
    preview.textContent = template.preview.replace(/\s+/g, ' ').slice(0, 120);

    button.append(title, preview);
    button.addEventListener('click', () => {
      chosen = template.name;
      for (const other of list.querySelectorAll('.template-option')) {
        other.classList.toggle('is-selected', other === button);
      }
    });
    li.append(button);
    list.append(li);
  }

  document.body.append(dialog);
  dialog.showModal();

  return new Promise((resolve) => {
    let result = null;
    dialog.addEventListener(
      'close',
      () => {
        dialog.remove();
        resolve(result);
      },
      { once: true },
    );
    dialog.querySelector('[data-action="cancel"]').addEventListener('click', () => {
      dialog.close();
    });
    dialog.querySelector('[data-action="ok"]').addEventListener('click', () => {
      const name = nameInput.value.trim();
      if (!chosen) {
        errorBox.hidden = false;
        errorBox.textContent = 'There is no template to use yet.';
        return;
      }
      if (!name) {
        errorBox.hidden = false;
        errorBox.textContent = 'Give the new page a name.';
        nameInput.focus();
        return;
      }
      if (/[\\/:*?"<>|]/.test(name)) {
        errorBox.hidden = false;
        errorBox.textContent = 'A name cannot contain \\ / : * ? " < > |';
        return;
      }
      result = { template: chosen, fileName: name };
      dialog.close();
    });
  });
}
