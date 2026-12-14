/** Small formatting helpers used by the list and the pager. */

export function formatBytes(bytes) {
  if (bytes === null || bytes === undefined) return '—';
  if (bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes / 1024;
  let unitIndex = 0;
  while (value >= 1024 && unitIndex < units.length - 1) {
    value /= 1024;
    unitIndex += 1;
  }
  const rounded = value >= 10 ? Math.round(value) : Math.round(value * 10) / 10;
  return `${rounded} ${units[unitIndex]}`;
}

export function formatDate(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  const now = Date.now();
  const diff = now - date.getTime();
  const minute = 60 * 1000;
  const hour = 60 * minute;
  const day = 24 * hour;

  if (diff >= 0 && diff < minute) return 'just now';
  if (diff >= 0 && diff < hour) return `${Math.floor(diff / minute)} min ago`;
  if (diff >= 0 && diff < day) return `${Math.floor(diff / hour)} h ago`;
  if (diff >= 0 && diff < 7 * day) return `${Math.floor(diff / day)} d ago`;

  return date.toLocaleDateString(undefined, {
    year: date.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

export function typeLabel(item) {
  if (item.kind === 'folder') return 'DIR';
  const ext = (item.ext || '').replace('.', '').toUpperCase();
  if (!ext) return 'FILE';
  return ext.slice(0, 4);
}

export function fileKindLabel(item) {
  if (item.kind === 'folder') return 'Folder';
  if (item.is_folder_index) return 'Page (folder index)';
  if (item.is_page) return 'Page';
  const ext = (item.ext || '').replace('.', '');
  return ext ? `${ext.toUpperCase()} file` : 'File';
}

export function pluralize(count, singular, plural) {
  return count === 1 ? singular : plural || `${singular}s`;
}
