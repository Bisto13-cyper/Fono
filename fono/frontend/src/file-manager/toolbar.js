/** The action bar above the list. Every action also exists in the row menu. */

export function renderToolbar(container, { mode, selection, busy, handlers }) {
  container.textContent = '';

  const group = document.createElement('div');
  group.className = 'toolbar-group';

  const add = (label, action, { primary = false, disabled = false } = {}) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `btn${primary ? ' btn-primary' : ''}`;
    button.textContent = label;
    button.disabled = disabled || busy;
    button.addEventListener('click', () => action());
    group.append(button);
    return button;
  };

  if (mode === 'trash') {
    add('Back to files', handlers.backToFiles);
    add('Empty expired items', handlers.purgeExpired);
    container.append(group);
    return;
  }

  const hasSelection = Boolean(selection);

  add('New file', handlers.newFile, { primary: true });
  add('From template', handlers.newFromTemplate);
  add('New folder', handlers.newFolder);
  add('Rename', handlers.rename, { disabled: !hasSelection });
  add('Move', handlers.move, { disabled: !hasSelection });
  add('Copy', handlers.copy, { disabled: !hasSelection });
  add('Delete', handlers.delete, { disabled: !hasSelection });

  container.append(group);

  const spacer = document.createElement('div');
  spacer.className = 'toolbar-spacer';
  container.append(spacer);

  const note = document.createElement('span');
  note.className = 'selection-note';
  note.textContent = selection
    ? `${selection.kind === 'folder' ? 'Folder' : 'File'}: ${selection.name}`
    : 'Select an item to rename, move, copy or delete it.';
  container.append(note);
}
