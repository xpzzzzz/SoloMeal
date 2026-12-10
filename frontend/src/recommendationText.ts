// Wording for the recommendation cards and the empty state, kept apart from the panel so it can
// be tested without a browser.

export const REJECTION_LABELS: Record<string, string> = {
  TIME_LIMIT: '超出用时上限',
  MISSING_EQUIPMENT: '缺少厨具',
  EXCLUDED_INGREDIENT: '含排除食材',
  BUDGET_EXCEEDED: '已知补购费用超预算',
};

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

export function remainingText(visible: number, remaining: number): string {
  const more = Math.max(0, remaining - visible);
  return more > 0 ? `还有${more}道符合条件，点「换一道」会换上来。` : '';
}

// How much of the dish the kitchen already covers, counted in ingredients rather than as a
// percentage of weighted lines. Left out when everything is at home: the next line says so.
export function stockLine(candidate: any): string {
  if (candidate?.can_cook_now) return '';
  const lines = (candidate?.recipe?.ingredients || []).filter(
    (line: any) => candidate?.include_optional || !line.optional,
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
