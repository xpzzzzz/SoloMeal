// What the assistant has done for this answer, in the words of someone cooking: which things it
// looked at and what came out. Everything is read from the stored steps, nothing is made up.
type Step = { step: number; tool: string; arguments?: any; result?: any };
type Run = {
  status: string;
  events?: Step[];
  constraints?: Record<string, any>;
};
export type StepLine = { step: number; text: string; detail: string; ok: boolean };

const count = (list: unknown): number => (Array.isArray(list) ? list.length : 0);

function stock(result: any, query: unknown): string {
  const batches: any[] = result.batches || [];
  const foods = new Set(batches.filter((b) => Number(b.quantity) > 0).map((b) => b.ingredient_id));
  const due = new Set(
    batches.filter((b) => b.expiry_status === 'expiring_soon').map((b) => b.ingredient_id),
  );
  if (!foods.size) return query ? '没有找到' : '现在是空的';
  return `有 ${foods.size} 种食材` + (due.size ? `，${due.size} 种快到期` : '');
}

function dishes(result: any): string {
  const all: any[] = result.candidates || [];
  const ready = all.filter((c) => c.can_cook_now).length;
  if (!all.length) return '没有合适的';
  return `${all.length} 道合适` + (ready ? `，${ready} 道现在就能做` : '，都要买点东西');
}

const looked = (query: unknown, thing: string) => (query ? `查了「${query}」` : `看了${thing}`);

// [what it did, what came out]
const STEPS: Record<string, (e: Step) => [string, string?]> = {
  get_inventory: (e) => [looked(e.arguments?.query, '库存'), stock(e.result, e.arguments?.query)],
  list_recipes: (e) => [
    looked(e.arguments?.query, '菜谱'),
    e.result.matched === 0 ? '没有找到' : `${e.result.matched || count(e.result.recipes)} 道菜`,
  ],
  recommend_meal: (e) => ['挑了一遍菜', dishes(e.result)],
  propose_plan: () => ['算好了这一餐'],
  plan_meals: (e) =>
    e.result.choices
      ? ['看了一遍能选的菜']
      : ['把几顿饭排到一起算', `${count(e.result.schedule?.meals)} 顿，合用一份库存和预算`],
  get_meal_plan: () => ['看了已经排好的饭'],
  estimate_purchase: (e) => [
    '算了要买多少',
    e.result.price_status === 'estimate'
      ? `${e.result.packages} 包，约 ${Number(e.result.estimated_cost)} 元`
      : '没有能用的报价',
  ],
  get_cooking_history: (e) => ['看了用餐记录', `${count(e.result.records)} 条`],
  suggest_memory: () => ['听出一条长期口味'],
  prepare_inventory: (e) => [
    '对好了要入库的食材',
    e.result.preview?.more ? `${1 + count(e.result.preview.more)} 样` : '',
  ],
  prepare_cooking: () => ['核对了用料和库存'],
  prepare_undo: () => ['找到了要撤销的那次'],
  prepare_meal_log: () => ['算好了这一餐的营养'],
  get_nutrition_status: () => ['看了今天的营养'],
  search_foods: (e) => [looked(e.arguments?.query, '营养资料')],
};

export function stepLines(run: Run): StepLine[] {
  return (run.events || []).map((e) => {
    const line = (text: string, detail = '', ok = true) => ({ step: e.step, text, detail, ok });
    if (e.tool === 'answer')
      return line('检查回答时发现问题，重写了一遍', '你看到的是改好的', false);
    if (e.result?.error) return line('有一步没成功，换了办法', '', false);
    if (e.result?.question) return line('还差一点信息，先问你');
    const [text, detail] = STEPS[e.tool]?.(e) || ['查了一下资料'];
    return line(text, detail);
  });
}

// One line for a finished answer: 看了库存，挑了一遍菜. A step that repeats is said once.
export function stepSummary(run: Run): string {
  return [...new Set(stepLines(run).map((line) => line.text))].join('，');
}

// What it is busy with while the next step has not come back yet.
const NEXT: Record<string, string> = {
  get_inventory: '照着库存想…',
  list_recipes: '正在看菜谱…',
  recommend_meal: '正在比哪道最合适…',
  plan_meals: '正在挑适合的菜…',
  estimate_purchase: '正在算账…',
  answer: '正在重写…',
};
export function nowText(run: Run): string {
  const last = run.events?.at(-1);
  if (!last) return '正在听懂你要什么…';
  if (last.result?.error && last.tool !== 'answer') return '正在换个办法…';
  return NEXT[last.tool] || '正在写回答…';
}

// Conditions the user set earlier in this conversation, which still count for the next answer.
export function conditionText(conditions: Record<string, any> | undefined): string {
  const c = conditions || {};
  return [
    c.servings && `${c.servings} 人份`,
    c.max_minutes && `${c.max_minutes} 分钟内`,
    c.equipment?.length && `只用${c.equipment.join('、')}`,
    c.excluded_ingredients?.length && `不放${c.excluded_ingredients.join('、')}`,
    c.budget != null && `预算 ${Number(c.budget)} 元`,
  ]
    .filter(Boolean)
    .join(' · ');
}
