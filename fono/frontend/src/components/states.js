/** Loading, empty and error states, used by every view. */

export function renderSkeleton(container, rows = 6) {
  const shell = document.createElement('div');
  shell.className = 'list-shell';
  shell.setAttribute('aria-hidden', 'true');
  for (let index = 0; index < rows; index += 1) {
    const row = document.createElement('div');
    row.className = 'skeleton-row';
    shell.append(row);
  }
  container.textContent = '';
  container.append(shell);
  const status = document.createElement('p');
  status.className = 'visually-hidden';
  status.textContent = 'Loading items…';
  container.append(status);
}

export function renderEmpty(container, { title, message, actionLabel, onAction }) {
  const box = document.createElement('div');
  box.className = 'state';
  const heading = document.createElement('h3');
  heading.textContent = title;
  const text = document.createElement('p');
  text.textContent = message;
  box.append(heading, text);
  if (actionLabel && onAction) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn btn-primary';
    button.textContent = actionLabel;
    button.addEventListener('click', onAction);
    box.append(button);
  }
  container.textContent = '';
  container.append(box);
}

export function renderError(container, { message, onRetry, hint }) {
  const box = document.createElement('div');
  box.className = 'state state-error';
  const heading = document.createElement('h3');
  heading.textContent = 'Something went wrong';
  const text = document.createElement('p');
  text.textContent = message;
  box.append(heading, text);
  if (hint) {
    const hintText = document.createElement('p');
    hintText.className = 'dialog-hint';
    hintText.textContent = hint;
    box.append(hintText);
  }
  if (onRetry) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn';
    button.textContent = 'Try again';
    button.addEventListener('click', onRetry);
    box.append(button);
  }
  container.textContent = '';
  container.append(box);
}
