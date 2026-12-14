/** A small popup menu anchored to a button. Always visible, never hover-only. */

let openMenu = null;

export function closeMenu() {
  if (!openMenu) return;
  openMenu.element.remove();
  document.removeEventListener('pointerdown', openMenu.onPointerDown, true);
  document.removeEventListener('keydown', openMenu.onKeyDown, true);
  window.removeEventListener('resize', closeMenu);
  openMenu = null;
}

export function showMenu(anchor, items) {
  closeMenu();

  const element = document.createElement('div');
  element.className = 'menu';
  element.setAttribute('role', 'menu');

  for (const item of items) {
    if (item === 'separator') {
      const sep = document.createElement('div');
      sep.className = 'menu-sep';
      element.append(sep);
      continue;
    }
    const button = document.createElement('button');
    button.type = 'button';
    button.setAttribute('role', 'menuitem');
    button.textContent = item.label;
    button.disabled = Boolean(item.disabled);
    if (item.danger) button.classList.add('danger');
    button.addEventListener('click', () => {
      closeMenu();
      item.onSelect();
    });
    element.append(button);
  }

  document.body.append(element);

  const rect = anchor.getBoundingClientRect();
  const width = element.offsetWidth;
  const height = element.offsetHeight;
  let left = Math.min(rect.right - width, window.innerWidth - width - 8);
  left = Math.max(8, left);
  let top = rect.bottom + 6;
  if (top + height > window.innerHeight - 8) {
    top = Math.max(8, rect.top - height - 6);
  }
  element.style.left = `${left}px`;
  element.style.top = `${top}px`;

  const onPointerDown = (event) => {
    if (!element.contains(event.target)) closeMenu();
  };
  const onKeyDown = (event) => {
    if (event.key === 'Escape') closeMenu();
  };
  document.addEventListener('pointerdown', onPointerDown, true);
  document.addEventListener('keydown', onKeyDown, true);
  window.addEventListener('resize', closeMenu);

  openMenu = { element, onPointerDown, onKeyDown };
  const firstButton = element.querySelector('button:not(:disabled)');
  if (firstButton) firstButton.focus();
}
