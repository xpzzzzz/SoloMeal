// Wording for the recommendation cards and the empty state, kept apart from the panel so it can
// be tested without a browser.

export const REJECTION_LABELS: Record<string, string> = {
  TIME_LIMIT: '超出用时上限',
  MISSING_EQUIPMENT: '缺少厨具',
  EXCLUDED_INGREDIENT: '含排除食材',
  BUDGET_EXCEEDED: '已知补购费用超预算',
};

// Dishes people have in the morning only, as far as a name tells.
const MORNING_ONLY =
  /馒头|包子|三明治|吐司|燕麦|豆浆|牛奶|油条|早餐|早饭|蛋饼|小米粥|南瓜粥|白粥|煎蛋$|煮蛋$|蒸玉米|蒸红薯/;

// The score knows the stock and not the time of day: from 10:00 to 4:00 the breakfast dishes go
// after the rest, in the order they had.
export function forThisTime<T extends { recipe: { name: string } }>(dishes: T[], now: Date): T[] {
  const hour = now.getHours();
  if (hour >= 4 && hour < 10) return dishes;
  const morning = (dish: T) => MORNING_ONLY.test(dish.recipe.name);
  return [...dishes.filter((dish) => !morning(dish)), ...dishes.filter(morning)];
}

export type EmptyView = {
  // No recipe was even looked at: the kitchen has none yet.
  noRecipes: boolean;
  reasons: string[];
  // The counts overlap only when more than one reason is listed.
  overlap: boolean;
  // Every tool a rejected recipe needs and the kitchen lacks, the most needed first.
  missingEquipment: string[];
};

export function emptyView(result: any): EmptyView {
  const rejected: any[] = result?.rejected || [];
  const reasons = Object.entries(result?.rejection_counts || {})
    .filter(([, n]) => Number(n) > 0)
    .map(([code, n]) => `${REJECTION_LABELS[code] || code}：${String(n)}道`);
  // Recipes come back in id order, which means nothing to a person; count instead, and break
  // ties by name so the list reads the same every time.
  const counts = new Map<string, { name: string; count: number }>();
  for (const row of rejected)
    for (const raw of row.missing_equipment || []) {
      const name = String(raw).trim();
      const key = name.toLowerCase();
      if (!key) continue;
      const seen = counts.get(key);
      counts.set(key, { name: seen?.name ?? name, count: (seen?.count ?? 0) + 1 });
    }
  const missingEquipment = [...counts.values()]
    .sort((a, b) => b.count - a.count || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0))
    .map((x) => x.name);
  return {
    noRecipes: rejected.length === 0,
    reasons,
    overlap: reasons.length > 1,
    missingEquipment,
  };
}

// A short list names the tools on the button; a long one would not fit on it.
export function equipmentButton(names: string[]): string {
  return names.length <= 3 ? `我有${names.join('、')}` : `这${names.length}样厨具我都有`;
}

// Adds the tools to the saved list without repeating one already there.
export function withEquipment(saved: string[], names: string[]): string[] {
  const have = new Set(saved.map((x) => x.trim().toLowerCase()));
  return [...saved, ...names.filter((x) => !have.has(x.trim().toLowerCase()))];
}

// The last line under a card says the one thing that most sets it apart.
export function reasonLine(candidate: any, scenario: string): string {
  const score = candidate?.score_components || {};
  const shopping = candidate?.shopping?.length || 0;
  if (scenario === 'less_shopping' && shopping > 0) return `缺口共${shopping}种，优先减少采购种类`;
  if (score.expiry_coverage > 0)
    return `能用上快到期的食材，约占用量的${Math.round(score.expiry_coverage * 100)}%`;
  if (candidate?.can_cook_now) return '当前食材已满足本餐用量';
  const repeats = Number(score.recent_repetitions) || 0;
  return repeats > 0 ? `最近7天做过${repeats}次，排序稍往后放` : '最近7天没做过';
}

// How much of the dish the kitchen already covers, counted in ingredients rather than as a
// percentage of weighted lines. Left out when everything is at home: the next line says so.
export function stockLine(candidate: any): string {
  if (candidate?.can_cook_now) return '';
  const lines = (candidate?.recipe?.ingredients || []).filter(
    (line: any) => !line.is_staple && (candidate?.include_optional || !line.optional),
  );
  const short = candidate?.missing_ingredient_count ?? candidate?.shopping?.length ?? 0;
  if (!lines.length) return '';
  const enough = Math.max(0, lines.length - short);
  return enough === 0
    ? `${lines.length}样食材家里都不够`
    : `${lines.length}样食材家里有${enough}样够用`;
}

// What buying the rest would cost, said plainly about what is and is not known.
export function priceLine(candidate: any): string {
  if (!candidate?.shopping?.length) return '';
  if (candidate.price_complete) return `买齐约 ¥${candidate.known_purchase_cost}`;
  if (Number(candidate.known_purchase_cost) > 0)
    return `已知至少 ¥${candidate.known_purchase_cost}，还有食材没有报价`;
  return '还没有这些食材的报价，估不出要花多少钱';
}

// The card itself says only how long and what is missing; the rest waits behind 为什么推荐.
export function minutesLine(estimate: any): string {
  const minutes = Number(
    estimate?.source === 'personalized' ? estimate?.estimated_minutes : estimate?.standard_minutes,
  );
  return Number.isFinite(minutes) && minutes > 0 ? `${minutes} 分钟` : '';
}

export function needsLine(candidate: any): string {
  if (candidate?.can_cook_now) return '食材齐了';
  const names: string[] = (candidate?.shopping || [])
    .map((item: any) => String(item?.name || '').trim())
    .filter(Boolean);
  if (!names.length) return '';
  return names.length <= 2
    ? `缺${names.join('、')}`
    : `缺${names.slice(0, 2).join('、')}等${names.length}样`;
}

// At most two short tags, without percentages. The 补营养 scene leads with what the dish adds;
// otherwise using up food that is about to expire comes first. "Not enough data" is no reason
// to cook something, so it is left to the explanation.
export function cardTags(candidate: any, nutritionTags: string[], scenario: string): string[] {
  const expiry = Number(candidate?.score_components?.expiry_coverage) > 0 ? ['临期先用'] : [];
  const nutrition = nutritionTags
    .filter((tag) => tag !== '营养数据不足')
    .map((tag) => tag.replace(/\s*\d+%$/, ''));
  const ordered = scenario === 'nutrition' ? [...nutrition, ...expiry] : [...expiry, ...nutrition];
  return ordered.slice(0, 2);
}

const UNIT_NAMES: Record<string, string> = { g: '克', ml: '毫升', piece: '个' };
const amount = (value: unknown, unit: string) => `${Number(value)} ${UNIT_NAMES[unit] || unit}`;

// What this meal uses, for the servings that were asked for.
export function amountsLine(candidate: any): string {
  return (candidate?.required_ingredients || [])
    .map((i: any) => `${i.name} ${amount(i.quantity, i.unit)}`)
    .join('、');
}

// One line per food to buy: how much is short, what whole packs come to, and whose price it is.
export function purchaseLines(candidate: any): string[] {
  return (candidate?.shopping || []).map((i: any) => {
    const short = `${i.name}缺 ${amount(i.missing_quantity, i.unit)}`;
    if (i.price_status === 'estimate')
      return (
        `${short}，买 ${i.packages} 包共 ${amount(i.purchase_quantity, i.unit)}，` +
        `约 ¥${Number(i.estimated_cost)}（${i.source}，${i.observed_on}）`
      );
    return `${short}，${i.price_status === 'stale' ? '报价过期了' : '还没有报价'}`;
  });
}

// The dishes a finished assistant run shows. The server names them by id; their facts are read
// from the query result stored with the run. Runs from before the cards have none.
export function recommendedDishes(run: any): { cards: any[]; rest: any[]; result: any } {
  const chosen: unknown = run?.result?.cards;
  const result = (run?.events || []).find((e: any) => e.step === run?.result?.source_step)?.result;
  const all: any[] = result?.candidates || [];
  if (!Array.isArray(chosen) || !all.length) return { cards: [], rest: [], result };
  return {
    cards: chosen.map((id) => all.find((c) => c.recipe.id === id)).filter(Boolean),
    rest: all.filter((c) => !chosen.includes(c.recipe.id)),
    result,
  };
}

// A conversation can be opened again days later; its cards then show the stock of that day.
export function oldResultText(asOf: unknown, now: Date): string {
  const day = Date.parse(String(asOf || ''));
  if (!Number.isFinite(day) || now.getTime() - day < 2 * 86400000) return '';
  const [, month, date] = String(asOf).split('-').map(Number);
  return `这是 ${month} 月 ${date} 日的推荐，库存可能已经变了，再问一次更准。`;
}
