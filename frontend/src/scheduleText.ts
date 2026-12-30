// The arranged meals of the coming days in the words of the page. No React in here, so node can
// test it; the numbers all come from the server.
export type Short = { ingredient_id: string; name: string };
export type ArrangedDish = {
  recipe_id: string;
  name: string;
  minutes: number | null;
  foods?: string[];
  short: Short[];
  due: { name: string }[];
  // Only on the saved arrangement: how the dish stands in today's kitchen.
  state?: 'ready' | 'short' | 'done' | 'missed' | 'gone' | 'refused';
  changed?: boolean;
};
export type ArrangedMeal = {
  date: string;
  slot: string;
  servings: number;
  // How many servings each dish is made for: two dishes for two people are one serving of each.
  portion?: number;
  conditions: Record<string, unknown>;
  dishes: ArrangedDish[];
  // Rice beside the dishes, and whether there is too little of it at home.
  rice?: { short: boolean } | null;
  // Only on a draft: what the last change did to this meal.
  change?: 'new' | 'kept' | 'changed';
  was?: string[];
};
type Bill = {
  lines: { missing_quantity: string }[];
  known_purchase_cost: string;
  price_complete: boolean;
  unpriced: number;
} | null;
export type Draft = {
  as_of: string;
  meals: ArrangedMeal[];
  shopping: Bill;
  budget: string | null;
  budget_from_now: boolean;
  prefer: string | null;
  base_version: number;
  clear_missed: boolean;
  removed: { date: string; slot: string; names: string[] }[];
  unfilled: { why: string }[];
  notes: string[];
};
export type Schedule = {
  version: number;
  today: string;
  meals: ArrangedMeal[];
  shopping: Bill;
  budget: string | null;
  shopping_list_id: string | null;
};

const SLOTS: Record<string, string> = { breakfast: '早饭', lunch: '午饭', dinner: '晚饭' };
const DAY = 86400_000;
const at = (day: string) => Date.parse(day + 'T00:00:00Z');

// 昨天, 今天, 明天, then the weekday for the rest of this week and the date after that.
export function dayName(day: string, today: string): string {
  const days = Math.round((at(day) - at(today)) / DAY);
  if (days >= -2 && days <= 2) return ['前天', '昨天', '今天', '明天', '后天'][days + 2];
  const weekday = (value: string) => (new Date(at(value)).getUTCDay() + 6) % 7;
  if (days > 0 && days < 7 - weekday(today)) return '周' + '一二三四五六日'[weekday(day)];
  const [, month, date] = day.split('-').map(Number);
  return `${month}月${date}日`;
}

export const mealName = (meal: { date: string; slot: string }, today: string): string =>
  dayName(meal.date, today) + (SLOTS[meal.slot] || '');

// What to know about one dish, in a word or two, and whether it is good news.
export function dishNote(dish: ArrangedDish): { text: string; tone: 'ready' | 'missing' | '' } {
  if (dish.state === 'done') return { text: '做过了', tone: 'ready' };
  if (dish.state === 'missed') return { text: '没做', tone: 'missing' };
  if (dish.state === 'gone') return { text: '菜谱已删掉', tone: 'missing' };
  if (dish.state === 'refused') return { text: '有不吃的食材', tone: 'missing' };
  if (dish.short.length) {
    const names = dish.short.map((line) => line.name);
    const more = names.length > 3 ? `等${names.length}样` : '';
    return { text: '缺' + names.slice(0, 3).join('、') + more, tone: 'missing' };
  }
  if (dish.due.length)
    return { text: '先用掉' + dish.due.map((line) => line.name).join('、'), tone: 'ready' };
  return { text: '食材齐了', tone: 'ready' };
}

export const riceText = (meal: ArrangedMeal): string =>
  meal.rice ? '配米饭' + (meal.rice.short ? '，大米不够' : '') : '';

const plain = (value: string) => String(Number(value));

// "要买 6 样，约 48 元"; an unknown price is said and never counted as nothing.
export function billText(bill: Bill, budget: string | null): string {
  const count = bill?.lines.filter((line) => Number(line.missing_quantity) > 0).length || 0;
  if (!bill || !count) return '食材都有，不用买';
  const cost = Number(bill.known_purchase_cost);
  const limit = budget === null ? '' : `，预算 ${plain(budget)} 元`;
  if (bill.price_complete) return `要买 ${count} 样，约 ${cost} 元${limit}`;
  if (cost > 0) return `要买 ${count} 样，至少 ${cost} 元（${bill.unpriced} 样没有报价）${limit}`;
  return `要买 ${count} 样，还没有报价${limit}`;
}

export const needsShopping = (bill: Bill): boolean =>
  !!bill?.lines.some((line) => Number(line.missing_quantity) > 0);

// Meals of the last days nobody cooked, which the person decides about.
export const missedMeals = (schedule: Schedule): ArrangedMeal[] =>
  schedule.meals.filter((meal) => meal.dishes.some((dish) => dish.state === 'missed'));

export const comingMeals = (schedule: Schedule): ArrangedMeal[] =>
  schedule.meals.filter((meal) => meal.date >= schedule.today);

// Dishes that worked when they were arranged and no longer do.
export const brokenDishes = (schedule: Schedule): string[] =>
  comingMeals(schedule).flatMap((meal) =>
    meal.dishes
      .filter((dish) => dish.state === 'gone' || dish.state === 'refused' || dish.changed)
      .map((dish) => dish.name),
  );

// Whether what is kept now is this draft: every meal in it is one of the draft's, dish for dish.
export function keptAs(draft: Draft, schedule: Schedule): boolean {
  const dishes = (meal: ArrangedMeal) =>
    [meal.date, meal.slot, ...meal.dishes.map((dish) => dish.recipe_id).sort()].join();
  const drafted = new Set(draft.meals.map(dishes));
  const now = schedule.meals.filter((meal) => meal.date >= draft.as_of);
  return now.length > 0 && now.every((meal) => drafted.has(dishes(meal)));
}

// A preview that found nothing else to offer.
export const unchanged = (draft: Draft): boolean =>
  !draft.removed.length && draft.meals.every((meal) => meal.change === 'kept');

const mealsBody = (meals: ArrangedMeal[]) =>
  meals.map((meal) => ({
    date: meal.date,
    slot: meal.slot,
    servings: meal.servings,
    portion: meal.portion ?? meal.servings,
    conditions: meal.conditions,
    recipe_ids: meal.dishes.map((dish) => dish.recipe_id),
  }));

// A draft as the preview of a further change takes it, and as it is saved.
export const draftMeals = (draft: Draft) => ({
  meals: mealsBody(draft.meals),
  budget: draft.budget,
  budget_from_now: draft.budget_from_now,
  prefer: draft.prefer,
});
export const draftBody = (draft: Draft) => ({
  ...draftMeals(draft),
  expected_version: draft.base_version,
  clear_missed: draft.clear_missed,
});

// The saved arrangement without the meals that were missed.
export const withoutMissed = (schedule: Schedule & { prefer: string | null }) => ({
  meals: mealsBody(
    comingMeals(schedule)
      .map((meal) => ({ ...meal, dishes: meal.dishes.filter((dish) => dish.state !== 'done') }))
      .filter((meal) => meal.dishes.length),
  ),
  budget: schedule.budget,
  prefer: schedule.prefer,
  expected_version: schedule.version,
  clear_missed: true,
});

// The last arrangement a finished assistant run worked out, for the card under its answer.
export function runDraft(run: any): Draft | null {
  if (run?.result?.response_source !== 'schedule-response-v1') return null;
  const event = (run.events || []).find((e: any) => e.step === run.result.source_step);
  return event?.result?.schedule || null;
}
