const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Human-friendly reference for an id: UUIDs become "#079FCFA0", short ids stay as-is. */
export function shortId(id?: string | null): string {
  if (!id) return '';
  if (UUID_RE.test(id)) return '#' + id.slice(0, 8).toUpperCase();
  return id.length > 14 ? id.slice(0, 14) + '…' : id;
}

/** "SOMETHING_LIKE_THIS" -> "Something like this" */
export function humanize(value?: string | null): string {
  if (!value) return '';
  const s = value.replace(/[_-]+/g, ' ').trim().toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

export function timeAgo(value?: string | number | Date | null): string {
  if (!value) return '';
  const date = new Date(value);
  const secs = Math.round((Date.now() - date.getTime()) / 1000);
  if (Number.isNaN(secs)) return '';
  if (secs < 45) return 'just now';
  const mins = Math.round(secs / 60);
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs} h ago`;
  const days = Math.round(hrs / 24);
  if (days < 7) return `${days} d ago`;
  return date.toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

export function initialsOf(name?: string | null): string {
  return (name || '?')
    .split(/[\s@._-]+/)
    .filter(Boolean)
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();
}
