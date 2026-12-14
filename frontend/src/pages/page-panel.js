/**
 * The page panel: title, icon, cover, tags, breadcrumbs, subpages and
 * backlinks for the page open in the editor.
 *
 * The title here is Fono's own label for the page. Changing it never rewrites
 * the file: the file keeps its own heading, and the panel says so.
 */

import { promptDialog } from '../components/dialogs.js';
import { toast } from '../components/toast.js';

const COVER_CHOICES = ['', 'assets/cover.png', 'assets/cover.jpg'];

function section(title) {
  const wrap = document.createElement('section');
  wrap.className = 'panel-section';
  const heading = document.createElement('h3');
  heading.className = 'panel-heading';
  heading.textContent = title;
  wrap.append(heading);
  return wrap;
}

function linkList(entries, { onOpen, emptyLabel, metaKey = 'rel_path' }) {
  const list = document.createElement('ul');
  list.className = 'panel-list';
  if (!entries.length) {
    const li = document.createElement('li');
    li.className = 'panel-empty';
    li.textContent = emptyLabel;
    list.append(li);
    return list;
  }
  for (const entry of entries) {
    const li = document.createElement('li');
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'panel-link';
    const label = document.createElement('span');
    label.className = 'panel-link-label';
    label.textContent = entry.title || entry.name || entry.rel_path;
    const path = document.createElement('span');
    path.className = 'panel-link-path';
    path.textContent = entry[metaKey] || '';
    button.append(label, path);
    if (entry.id) button.addEventListener('click', () => onOpen(entry));
    else button.disabled = true;
    li.append(button);
    list.append(li);
  }
  return list;
}

export function renderPagePanel(container, { page, handlers }) {
  container.textContent = '';
  if (!page) {
    const note = document.createElement('p');
    note.className = 'panel-empty';
    note.textContent = 'Page details load when a page is open.';
    container.append(note);
    return;
  }

  const head = section('Page');
  const titleRow = document.createElement('div');
  titleRow.className = 'panel-title-row';

  const iconButton = document.createElement('button');
  iconButton.type = 'button';
  iconButton.className = 'panel-icon';
  iconButton.textContent = page.page.icon || '▤';
  iconButton.title = 'Change the page icon';
  iconButton.setAttribute('aria-label', 'Change the page icon');
  iconButton.addEventListener('click', async () => {
    const value = await promptDialog({
      title: 'Page icon',
      label: 'One emoji or a short character',
      value: page.page.icon || '',
      hint: 'Leave it empty to clear the icon.',
      confirmLabel: 'Set icon',
    });
    if (value === null) return;
    await handlers.onPatch(value.trim() ? { icon: value.trim() } : { clear_icon: true });
  });

  const title = document.createElement('button');
  title.type = 'button';
  title.className = 'panel-title';
  title.textContent = page.page.title;
  title.title = 'Rename this page (the file keeps its own heading)';
  title.addEventListener('click', async () => {
    const value = await promptDialog({
      title: 'Page title',
      label: 'Title shown in Fono',
      value: page.page.title,
      hint: 'This is stored by Fono. The file on disk is not rewritten.',
      confirmLabel: 'Save title',
    });
    if (value === null || !value.trim()) return;
    await handlers.onPatch({ title: value.trim() });
  });

  titleRow.append(iconButton, title);

  const favButton = document.createElement('button');
  favButton.type = 'button';
  favButton.className = `btn btn-ghost panel-fav${page.favorite ? ' is-on' : ''}`;
  favButton.textContent = page.favorite ? '★ Favourite' : '☆ Favourite';
  favButton.setAttribute('aria-pressed', page.favorite ? 'true' : 'false');
  favButton.addEventListener('click', () => handlers.onToggleFavorite());

  head.append(titleRow, favButton);

  const facts = document.createElement('p');
  facts.className = 'panel-facts';
  facts.textContent = [
    page.page.title_source === 'manual' ? 'Title set in Fono' : 'Title from the file',
    page.page.is_folder_page ? 'Folder page' : null,
    page.page.cover ? `Cover ${page.page.cover}` : null,
  ]
    .filter(Boolean)
    .join(' · ');
  head.append(facts);

  const coverButton = document.createElement('button');
  coverButton.type = 'button';
  coverButton.className = 'btn btn-ghost panel-cover';
  coverButton.textContent = page.page.cover ? 'Change cover' : 'Add cover';
  coverButton.addEventListener('click', async () => {
    const value = await promptDialog({
      title: 'Cover image',
      label: 'Path to an image inside the Vault',
      value: page.page.cover || COVER_CHOICES[1],
      hint: 'Leave it empty to remove the cover.',
      confirmLabel: 'Set cover',
    });
    if (value === null) return;
    await handlers.onPatch(value.trim() ? { cover: value.trim() } : { clear_cover: true });
  });
  head.append(coverButton);

  const tagsSection = section('Tags');
  const tagList = document.createElement('div');
  tagList.className = 'tag-list';
  if (!page.tags.length) {
    const empty = document.createElement('span');
    empty.className = 'panel-empty';
    empty.textContent = 'No tags yet.';
    tagList.append(empty);
  }
  for (const name of page.tags) {
    const chip = document.createElement('span');
    chip.className = 'chip chip-tag';
    const label = document.createElement('span');
    label.textContent = `#${name}`;
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'chip-remove';
    remove.textContent = '×';
    remove.setAttribute('aria-label', `Remove tag ${name}`);
    remove.addEventListener('click', () => handlers.onRemoveTag(name));
    chip.append(label, remove);
    tagList.append(chip);
  }
  const addTagButton = document.createElement('button');
  addTagButton.type = 'button';
  addTagButton.className = 'btn btn-ghost panel-add-tag';
  addTagButton.textContent = '+ Add tag';
  addTagButton.addEventListener('click', async () => {
    const value = await promptDialog({
      title: 'Add a tag',
      label: 'Tag name',
      value: '',
      confirmLabel: 'Add tag',
    });
    if (!value || !value.trim()) return;
    await handlers.onAddTag(value.trim());
  });
  tagsSection.append(tagList, addTagButton);

  const crumbSection = section('Where this page sits');
  const crumbList = document.createElement('p');
  crumbList.className = 'panel-crumbs';
  const trail = [...page.page_breadcrumbs.map((crumb) => crumb.title), page.page.title];
  crumbList.textContent = trail.join(' › ');
  crumbSection.append(crumbList);

  const subSection = section('Subpages');
  subSection.append(
    linkList(page.subpages, {
      onOpen: handlers.onOpenItem,
      emptyLabel: 'No subpages.',
    }),
  );

  const backSection = section('Linked from');
  backSection.append(
    linkList(page.backlinks, {
      onOpen: handlers.onOpenItem,
      emptyLabel: 'Nothing links here yet.',
    }),
  );

  const outSection = section('Links out');
  const outgoing = page.outgoing_links.map((link) => ({
    id: link.target_id,
    title: link.target_title || link.raw_target,
    rel_path: link.resolved ? link.target_rel_path : 'not found in the Vault',
  }));
  outSection.append(
    linkList(outgoing, {
      onOpen: handlers.onOpenItem,
      emptyLabel: 'No links out.',
    }),
  );

  container.append(head, tagsSection, crumbSection, subSection, backSection, outSection);
}

export function pagePanelError(container, message) {
  container.textContent = '';
  const note = document.createElement('p');
  note.className = 'panel-empty';
  note.textContent = message;
  container.append(note);
  toast(message, 'error');
}
