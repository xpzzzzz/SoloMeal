// Spelled out, unlike the other imports: the unit tests run these files in node without a bundler.
import { scaledQuantity } from './cookingTimer.js';

// A meal against the shelf: what is missing before cooking, and what recording it will take. The
// server decides for itself what it deducts; these are the words that say so beforehand.
type Recipe = {
  servings: number;
  ingredients: {
    ingredient_id?: string;
    name: string;
    quantity: string;
    unit: string;
    optional?: boolean;
  }[];
};
type Stock = {
  ingredient_id?: string;
  quantity: string;
  expiry_status: string;
  archived?: boolean;
};
export type MealLine = {
  id: string;
  name: string;
  unit: string;
  optional: boolean;
  staple: boolean;
  // The recipe's amount for these servings; 0 for an optional one that is left out.
  planned: string;
  fresh: number;
  expired: number;
};
// What the person typed, by ingredient. An ingredient without an entry follows the recipe.
export type Typed = Record<string, string>;
export type UsedAmount = { ingredient_id: string; quantity: string };

const UNITS: Record<string, string> = { g: '克', ml: '毫升', piece: '个' };
const exact = (n: number) => Math.round(n * 1000) / 1000;
const amount = (n: number, unit: string) => `${exact(n)} ${UNITS[unit] ?? unit}`;
const total = (rows: Stock[]) => exact(rows.reduce((sum, b) => sum + Number(b.quantity), 0));

export function mealLines(
  recipe: Recipe,
  servings: number,
  includeOptional: boolean,
  batches: Stock[],
  items: { id: string; is_staple?: boolean }[],
): MealLine[] {
  return recipe.ingredients.flatMap((i) => {
    if (!i.ingredient_id) return [];
    const held = batches.filter((b) => b.ingredient_id === i.ingredient_id && !b.archived);
    return [
      {
        id: i.ingredient_id,
        name: i.name,
        unit: i.unit,
        optional: !!i.optional,
        staple: !!items.find((item) => item.id === i.ingredient_id)?.is_staple,
        planned:
          i.optional && !includeOptional
            ? '0'
            : scaledQuantity(i.quantity, servings, recipe.servings, i.unit),
        fresh: total(held.filter((b) => b.expiry_status !== 'expired')),
        expired: total(held.filter((b) => b.expiry_status === 'expired')),
      },
    ];
  });
}

// Said before starting. A staple is always around, so it never counts as missing.
export function missingText(lines: MealLine[]): string {
  const short = lines.filter((l) => !l.staple && Number(l.planned) > l.fresh);
  if (!short.length) return '';
  return `库存里还差${short.map((l) => `${l.name} ${amount(Number(l.planned) - l.fresh, l.unit)}`).join('、')}。`;
}

// Said before recording, and only when the shelf does not simply cover it.
export function takenText(lines: MealLine[], typed: Typed): string {
  const short = lines
    .map((l) => ({ ...l, wanted: Number(typed[l.id] ?? l.planned), held: l.fresh + l.expired }))
    .filter((l) => l.wanted > l.fresh);
  const gone = short.filter((l) => l.held > 0 && l.wanted > l.held);
  const old = short.filter((l) => l.wanted <= l.held);
  const none = short.filter((l) => l.held === 0 && !l.staple);
  const names = (rows: MealLine[]) => rows.map((l) => l.name).join('、');
  return [
    gone.length &&
      `${gone.map((l) => `${l.name}只剩 ${amount(l.held, l.unit)}`).join('、')}，会用完。`,
    old.length && `${names(old)}会扣已到期的那份。`,
    none.length && `库存里没有${names(none)}，不扣。`,
  ]
    .filter(Boolean)
    .join('');
}

// What to send: only the amounts that differ from the recipe, or the first one that is unclear.
export function usedAmounts(
  lines: MealLine[],
  typed: Typed,
): { used: UsedAmount[]; error: string } {
  const used: UsedAmount[] = [];
  for (const l of lines) {
    if (typed[l.id] === undefined) continue;
    const value = typed[l.id].trim();
    const whole = l.unit === 'piece';
    if (!(whole ? /^\d{1,8}$/ : /^\d{1,8}(\.\d{1,3})?$/).test(value))
      return {
        used: [],
        error: `「${l.name}」用了多少？请填${whole ? '整数' : '数字'}，没用就填 0。`,
      };
    if (Number(value) !== Number(l.planned)) used.push({ ingredient_id: l.id, quantity: value });
  }
  return { used, error: '' };
}
