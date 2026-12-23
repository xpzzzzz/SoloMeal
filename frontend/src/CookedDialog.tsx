import { useState } from 'react';
import UsedAmounts from './UsedAmounts';
import { mealLines, usedAmounts, type Typed, type UsedAmount } from './cookingStock';
import type { Batch, Ingredient, Perform, Recipe } from './kitchen';

export type CookedMeal = {
  recipe: Recipe;
  servings: number;
  includeOptional: boolean;
  key: string;
  planId?: string;
  version?: number;
};
export type CookedBody = { used: UsedAmount[]; already_cooked: true };

// Recording a meal that was made without the cooking mode: from a recipe card or a saved plan.
export default function CookedDialog({
  meal,
  items,
  batches,
  busy,
  notice,
  perform,
  onClose,
  onConfirm,
}: {
  meal: CookedMeal;
  items: Ingredient[];
  batches: Batch[];
  busy: boolean;
  notice: string;
  perform: Perform;
  onClose: () => void;
  onConfirm: (body: CookedBody) => Promise<void>;
}) {
  const [typed, setTyped] = useState<Typed>({});
  // Kept while an answer is missing: the meal may be recorded already, so only the very same
  // request may be sent again.
  const [sent, setSent] = useState<CookedBody | null>(null);
  const lines = mealLines(meal.recipe, meal.servings, meal.includeOptional, batches, items);
  const { used, error } = usedAmounts(lines, typed);
  const optional = lines.some((l) => l.optional);
  async function confirm() {
    const body = sent ?? { used, already_cooked: true };
    setSent(body);
    try {
      await onConfirm(body);
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status && status < 500 && status !== 401) setSent(null);
      throw e;
    }
  }
  return (
    <div className="modal-backdrop">
      <section className="modal" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
        <p className="eyebrow">确认记录</p>
        <h2 id="confirm-title">已经做完「{meal.recipe.name}」？</h2>
        <p>
          将记录 {meal.servings} 人份
          {optional && (meal.includeOptional ? '（含可选配料）' : '（不含可选配料）')}
          ，并扣掉用到的食材。
        </p>
        <UsedAmounts lines={lines} typed={typed} onTyped={setTyped} disabled={busy || !!sent} />
        <div className="row">
          <button className="secondary" disabled={busy} onClick={onClose}>
            暂不记录
          </button>
          <button autoFocus disabled={busy || !!error} onClick={() => void perform(confirm)}>
            确认做完
          </button>
        </div>
        {notice && (
          <p role="alert" className="error">
            {notice}
          </p>
        )}
      </section>
    </div>
  );
}
