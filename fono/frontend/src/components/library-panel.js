/**
 * The sidebar's library sections: favourites, recent items and tags.
 *
 * Each row is a button so the whole row is one tap target on a phone. Tags
 * filter the search, which is the quickest way to narrow a Vault from here.
 */

function listInto(container, entries, { emptyLabel, onOpen, withTime }) {
  container.textContent = '';
  if (!entries.length) {
    const note = document.createElement('p');
    note.className = 'sidebar-empty';
    note.textContent = emptyLabel;
    container.append(note);
    return;
  }
  const list = document.createElement('ul');
  list.className = 'sidebar-list';
  for (const entry of entries) {
    const li = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'sidebar-item';
    button.dataset.id = entry.id;
    button.title = entry.rel_path;
    const name = document.createElement('span');
    name.className = 'sidebar-item-name';
    name.textContent = entry.name;
    button.append(name);
    if (withTime && entry.opened_at) {
      const time = document.createElement('span');
      time.className = 'sidebar-item-time';
      time.textContent = new Date(entry.opened_at).toLocaleDateString(undefined, {
        month: 'short',
        day: 'numeric',
      });
      button.append(time);
    }
    button.addEventListener('click', () => onOpen(entry));
    li.append(button);
    list.append(li);
  }
  container.append(list);
}

export function renderLibraryPanel({
  favoritesEl,
  recentEl,
  tagsEl,
  library,
  activeTag,
  onOpen,
  onTag,
}) {
  listInto(favoritesEl, library.favorites.slice(0, 6), {
    emptyLabel: 'Star a page to keep it here.',
    onOpen,
  });
  listInto(recentEl, library.recent.slice(0, 6), {
    emptyLabel: 'Pages you open appear here.',
    onOpen,
    withTime: true,
  });

  tagsEl.textContent = '';
  const tags = library.tags.filter((tag) => tag.count > 0);
  if (!tags.length) {
    const note = document.createElement('p');
    note.className = 'sidebar-empty';
    note.textContent = 'Tags from frontmatter appear here.';
    tagsEl.append(note);
    return;
  }
  const wrap = document.createElement('div');
  wrap.className = 'tag-list';
  for (const tag of tags.slice(0, 24)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = `chip chip-tag${activeTag === tag.name ? ' chip-active' : ''}`;
    button.textContent = `#${tag.name} ${tag.count}`;
    button.title = `${tag.count} item${tag.count === 1 ? '' : 's'} tagged ${tag.name}`;
    button.addEventListener('click', () => onTag(tag.name));
    wrap.append(button);
  }
  tagsEl.append(wrap);
}
