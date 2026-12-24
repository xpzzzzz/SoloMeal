export const units: Record<string, string> = {
  g: '克',
  kg: '千克',
  ml: '毫升',
  l: '升',
  piece: '个',
};
const titles: Record<string, string> = {
  recommendations: '今天推荐',
  nutrition: '今日营养',
  todo: '要处理',
};
// The refresh button re-reads these; recommendations keep whatever conditions the user set.
export const READ_ONLY_SECTIONS = ['attention', 'shopping'] as const;
export const sectionTitle = (name: string): string => titles[name] || '这一栏';
const count = (value: unknown): number => {
  const n = Number(value);
  return Number.isFinite(n) ? n : 0;
};

// A missing day count means no date was recorded, which is not the same as "today".
export function dayText(days: unknown): string {
  if (days === null || days === undefined || days === '') return '到期日期未知';
  const n = Number(days);
  if (!Number.isFinite(n)) return '到期日期未知';
  if (n < 0) return `已过期 ${-n} 天`;
  if (n === 0) return '今天到期';
  if (n === 1) return '明天到期';
  return `${n} 天后到期`;
}

// The server sends three decimals ("300.000"); a person reads "300", as on the inventory page.
function plainQuantity(quantity: unknown): string {
  if (quantity === null || quantity === undefined || quantity === '') return '—';
  const text = String(quantity);
  return /^\d+\.\d+$/.test(text) ? text.replace(/0+$/, '').replace(/\.$/, '') : text;
}

export function quantityText(quantity: unknown, unit: string): string {
  return `${plainQuantity(quantity)} ${units[unit] || unit}`;
}

// "熟米饭 300 克"; how soon it expires sits beside it as a tag.
export function attentionText(row: any): string {
  return `${row?.name || '未知食材'} ${quantityText(row?.quantity, row?.unit)}`;
}

export function shoppingText(list: any): string {
  const pending = count(list?.pending_count);
  return `${list?.recipe_name || '未命名采购'}：${pending > 0 ? `还要买 ${pending} 样` : '买齐了，记得入库'}`;
}

// The home block lists only the first few of each; say how many more the pages hold.
export function todoMore(attention: any, shopping: any): number {
  return (
    Math.max(0, count(attention?.total_count) - count(attention?.items?.length)) +
    Math.max(0, count(shopping?.list_count) - count(shopping?.items?.length))
  );
}

export const TODO_EMPTY = '没有快到期的食材，也没有要买的。';

// The server writes times in UTC without a zone; the kitchen's day is Shanghai's, as for meals.
function shanghaiParts(value: string) {
  const zoned = /[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : value + 'Z';
  const ms = Date.parse(zoned);
  if (!Number.isFinite(ms)) return null;
  const local = new Date(ms + 8 * 3600_000).toISOString();
  return { day: local.slice(0, 10), time: local.slice(11, 16) };
}

// "今天 18:32", "昨天 12:05" or "12月8日 19:10" (with the year when it is not this year).
export function cookedAtText(createdAt: unknown, now = new Date()): string {
  const at = typeof createdAt === 'string' ? shanghaiParts(createdAt) : null;
  if (!at) return '';
  const today = new Date(now.getTime() + 8 * 3600_000).toISOString().slice(0, 10);
  const yesterday = new Date(now.getTime() + 8 * 3600_000 - 86400_000).toISOString().slice(0, 10);
  if (at.day === today) return '今天 ' + at.time;
  if (at.day === yesterday) return '昨天 ' + at.time;
  const [year, month, day] = at.day.split('-').map(Number);
  const prefix = at.day.slice(0, 4) === today.slice(0, 4) ? '' : `${year}年`;
  return `${prefix}${month}月${day}日 ${at.time}`;
}

// The latest meal first: that is the one a person comes here to fix or undo.
export function newestFirst<T extends { id: string; created_at?: string | null }>(rows: T[]): T[] {
  return [...rows].sort((a, b) => {
    const at = String(a.created_at || ''),
      bt = String(b.created_at || '');
    if (at !== bt) return at < bt ? 1 : -1;
    return a.id < b.id ? 1 : a.id > b.id ? -1 : 0;
  });
}
