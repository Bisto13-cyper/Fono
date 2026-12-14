/** First run: choose a folder that already exists to use as the Vault. */

export function renderVaultSetup(container, { onSubmit, error, busy }) {
  container.textContent = '';

  const wrapper = document.createElement('div');
  wrapper.className = 'setup';

  const title = document.createElement('h1');
  title.textContent = 'Open a Vault';
  const intro = document.createElement('p');
  intro.textContent =
    'Fono keeps your notes, tables and files as ordinary files in one folder on this computer. Pick that folder to begin. Fono never moves your files anywhere else.';

  const card = document.createElement('div');
  card.className = 'setup-card';

  const label = document.createElement('label');
  label.className = 'dialog-field';
  const labelText = document.createElement('span');
  labelText.textContent = 'Folder path';
  const input = document.createElement('input');
  input.type = 'text';
  input.placeholder = 'C:\\Users\\you\\FonoVault  or  /Users/you/FonoVault';
  input.autocomplete = 'off';
  input.spellcheck = false;
  input.id = 'vault-path';
  labelText.setAttribute('for', 'vault-path');
  label.append(labelText, input);

  const hint = document.createElement('p');
  hint.className = 'setup-hint';
  hint.textContent =
    'The folder must already exist and be writable. Create it first (Windows: right-click > New > Folder, macOS: File > New Folder), then paste its full path here.';

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn btn-primary';
  button.textContent = busy ? 'Opening…' : 'Open this folder';
  button.disabled = Boolean(busy);

  const submit = () => {
    const value = input.value.trim();
    if (!value) {
      input.focus();
      return;
    }
    onSubmit(value);
  };

  button.addEventListener('click', submit);
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') submit();
  });

  card.append(label, hint, button);

  if (error) {
    const errorBox = document.createElement('p');
    errorBox.className = 'dialog-error';
    errorBox.textContent = error;
    card.append(errorBox);
  }

  wrapper.append(title, intro, card);
  container.append(wrapper);
  window.setTimeout(() => input.focus(), 30);
}
