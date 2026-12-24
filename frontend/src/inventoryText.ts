// Where a new batch probably goes, so the entry form starts on a sensible place. The person can
// always change it; once they have stored an ingredient somewhere, that place wins.

export const LOCATIONS = ['冷藏', '冷冻', '常温'] as const;

const FROZEN = ['冻', '冰淇淋', '冰激凌', '雪糕'];
// Kept cold even though the name contains a pantry word (黄油 and 油菜 have 油, 茶树菇 has 茶).
const CHILLED = [
  '熟',
  '豆腐',
  '豆浆',
  '牛奶',
  '酸奶',
  '奶酪',
  '黄油',
  '奶油',
  '油菜',
  '油麦菜',
  '茶树菇',
  '鲜面',
  '米饭',
];
const PANTRY_WORDS = [
  '油',
  '盐',
  '糖',
  '酱',
  '醋',
  '料酒',
  '味精',
  '鸡精',
  '胡椒',
  '花椒',
  '八角',
  '桂皮',
  '香叶',
  '孜然',
  '辣椒粉',
  '辣椒面',
  '淀粉',
  '面粉',
  '干面',
  '挂面',
  '方便面',
  '粉丝',
  '罐头',
  '饼干',
  '坚果',
  '花生',
  '核桃',
  '杏仁',
  '腰果',
  '瓜子',
  '芝麻',
  '红枣',
  '枸杞',
  '葡萄干',
  '蜂蜜',
  '茶',
  '咖啡',
];
// Whole names only: 蒜苗 and 姜黄 are not 大蒜 and 姜.
const PANTRY_NAMES = [
  '米',
  '大米',
  '小米',
  '糯米',
  '黑米',
  '燕麦',
  '土豆',
  '红薯',
  '紫薯',
  '洋葱',
  '大蒜',
  '蒜',
  '蒜头',
  '姜',
  '生姜',
  '南瓜',
  '香蕉',
];

export function guessLocation(name: string, isStaple = false): string {
  const n = name.trim();
  if (FROZEN.some((w) => n.includes(w))) return '冷冻';
  if (CHILLED.some((w) => n.includes(w))) return '冷藏';
  if (isStaple || PANTRY_NAMES.includes(n) || PANTRY_WORDS.some((w) => n.includes(w)))
    return '常温';
  return '冷藏';
}

// The order foods are listed to pick from: by how the name is read, with the seasonings that are
// always at home after the foods people shop for.
export function inPickingOrder<T extends { name: string; is_staple?: boolean }>(items: T[]): T[] {
  return [...items].sort(
    (a, b) =>
      Number(!!a.is_staple) - Number(!!b.is_staple) || a.name.localeCompare(b.name, 'zh-CN'),
  );
}

// The place this ingredient went last time, else a guess from its name. A place typed in the
// batch editor (冰箱上层) is not one of the form's choices, so it falls back to the guess.
export function locationFor(
  item: { id: string; name: string; is_staple?: boolean },
  batches: { ingredient_id?: string; location: string }[],
): string {
  const last = [...batches]
    .reverse()
    .find(
      (b) => b.ingredient_id === item.id && (LOCATIONS as readonly string[]).includes(b.location),
    );
  return last ? last.location : guessLocation(item.name, item.is_staple);
}

// Whole calendar days from today to a YYYY-MM-DD date; negative once it has passed. Today is the
// day in China, as on the server, whatever zone this device is set to.
export function daysUntil(date: string | null, now: Date = new Date()): number | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(date || '');
  if (!match) return null;
  const end = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])) / 86_400_000;
  return end - Math.floor((now.getTime() + 8 * 3600_000) / 86_400_000);
}

// A stock tile carries a date only when it needs attention; a fresh batch shows just its amount.
export function stockTag(
  batch: { expires_on: string | null; expiry_status: string },
  now: Date = new Date(),
): string | null {
  if (batch.expiry_status === 'expired') return '已到期';
  if (batch.expiry_status !== 'expiring_soon') return null;
  const days = daysUntil(batch.expires_on, now);
  if (days === null) return '快到期';
  if (days <= 0) return '今天到期';
  if (days === 1) return '明天到期';
  return `${days} 天后到期`;
}

// The server's default place is an English word ("fridge"); a person reads the form's own names.
const PLACES: Record<string, string> = { fridge: '冷藏', freezer: '冷冻', pantry: '常温' };
export function placeText(location: string): string {
  return PLACES[location.trim().toLowerCase()] || location;
}
