/** Breadcrumb trail for the current folder. */

export function renderBreadcrumbs(container, { crumbs, vaultName, onNavigate }) {
  container.textContent = '';
  if (!crumbs || crumbs.length === 0) return;

  crumbs.forEach((crumb, index) => {
    const isLast = index === crumbs.length - 1;
    if (index > 0) {
      const separator = document.createElement('span');
      separator.className = 'crumb-sep';
      separator.setAttribute('aria-hidden', 'true');
      separator.textContent = '/';
      container.append(separator);
    }

    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'crumb';
    button.textContent = crumb.rel_path === '' ? vaultName || 'Vault' : crumb.name;
    if (isLast) {
      button.setAttribute('aria-current', 'page');
    } else {
      button.addEventListener('click', () => onNavigate(crumb));
    }
    container.append(button);
  });
}
