// Labels and wording for the nutrition assistant. Every number is an estimate, so amounts read
// "约" and the wording stays neutral: "还差" and "额度", never a red warning about energy.

export const NUTRIENT_KEYS = [
  'energy_kcal',
  'protein_g',
  'fat_g',
  'carbohydrate_g',
  'fiber_g',
  'sugars_g',
  'sodium_mg',
  'saturated_fat_g',
  'calcium_mg',
  'iron_mg',
  'potassium_mg',
  'vitamin_c_mg',
  'vitamin_a_ug',
] as const;
export const TARGET_KEYS = [...NUTRIENT_KEYS, 'vegetable_g', 'fruit_g', 'dairy_g'] as const;
export const MAX_FOCUS = 5;

const LABELS: Record<string, string> = {
  energy_kcal: '能量',
  protein_g: '蛋白质',
  fat_g: '脂肪',
  carbohydrate_g: '碳水化合物',
  fiber_g: '膳食纤维',
  sugars_g: '糖',
  sodium_mg: '钠',
  saturated_fat_g: '饱和脂肪',
  calcium_mg: '钙',
  iron_mg: '铁',
  potassium_mg: '钾',
  vitamin_c_mg: '维生素 C',
  vitamin_a_ug: '维生素 A',
  vegetable_g: '蔬菜',
  fruit_g: '水果',
  dairy_g: '奶类',
};
const UNIT_NAMES: Record<string, string> = { kcal: '千卡', g: '克', mg: '毫克', ug: '微克' };

export const FOOD_GROUPS: Record<string, string> = {
  grain: '谷物杂豆',
  tuber: '薯类',
  vegetable: '蔬菜菌藻',
  fruit: '水果',
  meat: '畜禽肉',
  aquatic: '水产',
  egg: '蛋类',
  dairy: '奶类',
  soy_nut: '大豆坚果',
  oil: '油',
  salt: '盐',
  sugar: '糖',
  condiment: '调味品',
  other: '其他',
};
export const SLOTS: Record<string, string> = {
  breakfast: '早餐',
  lunch: '午餐',
  dinner: '晚餐',
  snack: '加餐',
};
export const SOURCES: Record<string, string> = {
  cooking: '做过的饭',
  inventory: '库存里的',
  food: '参考食物',
  label: '包装食品',
  note: '只记名称',
};
const SETTING_STATUS: Record<string, string> = {
  auto: '自动匹配',
  confirmed: '已确认',
  custom: '按包装填写',
  skip: '不计营养',
  unmatched: '未匹配',
};
const REASONS: Record<string, string> = {
  unmatched: '没有营养数据',
  no_piece_weight: '缺每个的重量',
  no_density: '缺密度（每毫升多少克）',
  note: '只记了名称',
  skip: '不计营养',
};

export const label = (key: string): string => LABELS[key] || key;
export const unitOf = (key: string): string =>
  UNIT_NAMES[key.slice(key.lastIndexOf('_') + 1)] || '';
export const settingStatusText = (status: string): string => SETTING_STATUS[status] || status;
export const reasonText = (reason: string | null | undefined): string =>
  (reason && REASONS[reason]) || '';

const num = (value: unknown): number | null => {
  if (value === null || value === undefined || value === '') return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
};

// Energy to 10 kcal; other amounts keep two significant figures at most, so 0.8 mg of iron
// stays readable while 523 mg of sodium reads 520.
export function roundAmount(key: string, value: unknown): string {
  const n = num(value);
  if (n === null) return '—';
  const size = Math.abs(n);
  if (key === 'energy_kcal' || size >= 100) return String(Math.round(n / 10) * 10);
  if (size >= 10) return String(Math.round(n));
  return String(Math.round(n * 10) / 10);
}

export function amountText(key: string, value: unknown): string {
  return num(value) === null ? '暂无数据' : `约 ${roundAmount(key, value)} ${unitOf(key)}`;
}

export function coverageText(value: unknown): string {
  const n = num(value);
  if (n === null) return '有条目算不出重量，覆盖率未知';
  return `数据覆盖 ${Math.round(n * 100)}%`;
}

export const enoughData = (value: unknown): boolean => (num(value) ?? 0) >= 0.8;

const STATUS: Record<string, string> = {
  low: '还差较多',
  near: '接近',
  met: '已达到',
  within: '在额度内',
  over: '已超过',
  above: '偏多',
  insufficient_data: '数据不足',
};

// A day with nothing logged is not short of data, it just has not started.
export function statusText(status: string, kind: string, empty = false): string {
  if (empty) return '还没记录';
  if (kind === 'around' && status === 'met') return '差不多';
  return STATUS[status] || '';
}

export type TargetRow = {
  key: string;
  kind: 'min' | 'max' | 'around';
  target: string;
  amount: string;
  coverage: string | null;
  ratio: string;
  remaining: string;
  status: string;
};

export function remainingText(row: TargetRow): string {
  const left = num(row.remaining) ?? 0;
  const amount = (value: number) => `约 ${roundAmount(row.key, value)} ${unitOf(row.key)}`;
  if (row.kind === 'max') return left >= 0 ? `还剩 ${amount(left)} 额度` : `超出 ${amount(-left)}`;
  if (left <= 0) return row.kind === 'around' ? '已到参考量' : '已够';
  return `还差 ${amount(left)}`;
}

export function targetText(row: Pick<TargetRow, 'key' | 'kind' | 'target'>): string {
  const value = `${roundAmount(row.key, row.target)} ${unitOf(row.key)}`;
  return row.kind === 'min'
    ? `至少 ${value}`
    : row.kind === 'max'
      ? `不超过 ${value}`
      : `约 ${value}`;
}

// Progress bars stop at 100%; the text says how far over a limit went.
export const progress = (ratio: unknown): number => Math.max(0, Math.min(1, num(ratio) ?? 0));

export function visibleTargets<T extends { key: string }>(rows: T[], hideEnergy: boolean): T[] {
  return hideEnergy ? rows.filter((row) => row.key !== 'energy_kcal') : rows;
}

// "Shanghai today" for date inputs; the server stores meal dates in Asia/Shanghai too.
export function shanghaiToday(now = new Date()): string {
  return new Date(now.getTime() + 8 * 3600_000).toISOString().slice(0, 10);
}

// One portion against this meal's share of each focus target, as the planner and the addon
// list return it. A ratio is how much of the share a minimum fills, or how much of what is left
// of a limit the portion uses; it is null when there is nothing left to compare with.
export type FitItem = {
  key: string;
  kind: 'min' | 'max';
  amount: string | null;
  share: string;
  ratio: string | null;
};
export type FitView = { fit: number | null; coverage: string | null; items: FitItem[] };

// Short tags for a card: what a portion fills (10% and up) and the limits it would pass.
export function fitTags(view: FitView | null | undefined, hideEnergy = false): string[] {
  if (!view) return [];
  if (view.fit === null) return ['营养数据不足'];
  const tags: string[] = [];
  for (const item of visibleTargets(view.items, hideEnergy)) {
    const ratio = num(item.ratio);
    const amount = num(item.amount);
    if (item.kind === 'min' && ratio !== null && ratio >= 0.095)
      tags.push(`补${label(item.key)} ${Math.min(100, Math.round(ratio * 100))}%`);
    if (item.kind === 'max' && amount !== null && amount > 0 && (ratio === null || ratio > 1))
      tags.push(`${label(item.key)}偏高`);
  }
  return tags;
}

// The full sentence behind the tags, in the neutral wording: "补上" and "额度", never "超标".
// A minimum the food adds nothing to is left out; a limit is always shown.
export function fitLine(
  view: FitView | null | undefined,
  hideEnergy = false,
  lead = '吃 1 份：',
): string {
  if (!view) return '';
  if (view.fit === null) return '这道菜的营养数据不足，没有参与营养评分。';
  const parts = visibleTargets(view.items, hideEnergy)
    .filter((item) => item.kind === 'max' || num(item.amount) !== 0)
    .map((item) => {
      const ratio = num(item.ratio);
      if (num(item.amount) === null) return label(item.key) + '暂无数据';
      const head = label(item.key) + amountText(item.key, item.amount);
      if (ratio === null)
        return head + (item.kind === 'max' ? '，这顿已没有剩余额度' : '，这顿已不缺');
      const percent = Math.round(ratio * 100);
      return item.kind === 'min'
        ? `${head}，补上这顿该补的 ${Math.min(percent, 100)}%`
        : `${head}，用掉这顿剩余额度的 ${percent}%`;
    });
  return parts.length ? lead + parts.join('；') + '。' : '';
}

const GAP_STATUS: Record<string, string> = {
  insufficient_data: '今天的记录数据不足，先不按营养推荐。',
  no_targets: '关注项里没有「至少」或「不超过」型的目标，营养不参与推荐。',
  recipe_insufficient_data: '这道菜的营养数据不足，算不出吃完还差什么。',
};
export const gapStatusText = (status: string | null | undefined): string =>
  (status && GAP_STATUS[status]) || '';

const AMOUNT_UNITS: Record<string, string> = { g: '克', ml: '毫升', piece: '个' };

// The assistant's 记一餐 card: which meal, how much, and the estimate the server worked out.
// The model never supplies a nutrient amount, so every number here comes from the server.
export function mealPreviewText(meal: Record<string, any>, hideEnergy = false): string[] {
  const amount =
    meal.portion != null
      ? `吃 ${Number(meal.portion)} 份（这次做了 ${meal.servings} 人份）`
      : meal.quantity != null
        ? `吃 ${Number(meal.quantity)} ${AMOUNT_UNITS[meal.unit] || meal.unit}，确认后从库存扣减`
        : meal.grams != null
          ? `吃 ${Number(meal.grams)} 克`
          : '';
  const values = [
    ...(hideEnergy ? [] : ['能量' + amountText('energy_kcal', meal.energy_kcal)]),
    '蛋白质' + amountText('protein_g', meal.protein_g),
    coverageText(meal.coverage),
  ];
  return [[SLOTS[meal.meal_slot], amount].filter(Boolean).join(' · '), values.join(' · ')];
}
