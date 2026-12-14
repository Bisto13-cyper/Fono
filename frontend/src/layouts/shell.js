/** Mobile drawer behaviour for the sidebar. */

export function setupShell() {
  const app = document.getElementById('app');
  const toggle = document.getElementById('menu-toggle');
  const scrim = document.getElementById('scrim');
  const sidebar = document.getElementById('sidebar');

  const isOpen = () => app.dataset.drawer === 'open';

  const open = () => {
    app.dataset.drawer = 'open';
    scrim.hidden = false;
    toggle.setAttribute('aria-expanded', 'true');
  };

  const close = () => {
    delete app.dataset.drawer;
    scrim.hidden = true;
    toggle.setAttribute('aria-expanded', 'false');
  };

  toggle.addEventListener('click', () => {
    if (isOpen()) close();
    else open();
  });
  scrim.addEventListener('click', close);
  sidebar.addEventListener('click', (event) => {
    const target = event.target;
    if (target.closest('.tree-label') || target.closest('.nav-btn')) {
      if (window.matchMedia('(max-width: 860px)').matches) close();
    }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isOpen()) close();
  });

  return { close };
}
