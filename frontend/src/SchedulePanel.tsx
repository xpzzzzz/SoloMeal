import { useEffect, useRef, useState } from 'react';
import ArrangedMeals from './ArrangedMeals';
import type { Api, Recipe } from './kitchen';
import {
  billText,
  brokenDishes,
  comingMeals,
  draftBody,
  draftMeals,
  mealName,
  missedMeals,
  needsShopping,
  unchanged,
  withoutMissed,
  type ArrangedDish,
  type ArrangedMeal,
  type Draft,
} from './scheduleText';
import { SessionChangedError } from './session';
import { MoreActions } from './ui';

type Swap = { meal: ArrangedMeal; index: number; seen: string[] };

// The meals of the coming days on the home page: cook today's, buy for all of them, and decide
// when one was missed or can no longer be made. Every change is shown first and then agreed to.
export default function SchedulePanel({
  api,
  mutation,
  recipes,
  refreshSignal,
  assistant,
  onCook,
  onAsk,
  onShop,
}: {
  api: Api;
  mutation: (path: string, body?: unknown) => Promise<any>;
  recipes: Recipe[];
  refreshSignal: number;
  // Whether there is an assistant to arrange meals with.
  assistant: boolean;
  onCook: (recipe: Recipe, servings: number) => void;
  onAsk: () => void;
  onShop: (listId: string) => void;
}) {
  const [saved, setSaved] = useState<any>(null),
    [draft, setDraft] = useState<Draft | null>(null),
    [swap, setSwap] = useState<Swap | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const alive = useRef(true);
  async function load() {
    const next = await api('/schedule');
    if (alive.current) setSaved(next);
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (e: any) {
      if (e instanceof SessionChangedError || !alive.current) return;
      setError(e instanceof Error ? e.message : '请求失败');
      // Someone changed it elsewhere: show what there is now instead of a draft that cannot be saved.
      if (e?.code === 'SCHEDULE_CONFLICT' || e?.code === 'SCHEDULE_STALE') {
        setDraft(null);
        await load().catch(() => undefined);
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  useEffect(() => {
    alive.current = true;
    const sync = () => {
      if (document.visibilityState === 'visible') void load().catch(() => undefined);
    };
    document.addEventListener('visibilitychange', sync);
    return () => {
      alive.current = false;
      document.removeEventListener('visibilitychange', sync);
    };
  }, []);
  useEffect(() => void run(load), [refreshSignal]);
  if (!saved)
    return error ? (
      <section className="panel home-section home-schedule">
        <h2>这几天吃什么</h2>
        <p role="alert">{error}</p>
        <button className="secondary" disabled={busy} onClick={() => void run(load)}>
          重试
        </button>
      </section>
    ) : null;

  const byId = new Map(recipes.map((recipe) => [recipe.id, recipe]));
  const foods = (dish: ArrangedDish) =>
    (byId.get(dish.recipe_id)?.ingredients || []).map((line) => line.name);
  const preview = (change: object, from: Draft | null = null) =>
    run(async () => {
      const next: Draft = await api('/schedule/preview', 'POST', {
        change,
        ...(from ? { current: draftMeals(from) } : {}),
      });
      if (!alive.current) return;
      if (unchanged(next) && !next.clear_missed)
        throw new Error(next.unfilled[0]?.why || '没有别的菜可以换了');
      setDraft(next);
    });
  const swapDish = (meal: ArrangedMeal, index: number, seen: string[], from: Draft | null) => {
    setSwap({ meal, index, seen });
    return preview({ type: 'swap', date: meal.date, slot: meal.slot, index, avoid: seen }, from);
  };
  const save = (body: unknown) =>
    run(async () => {
      const next = await mutation('/schedule', body);
      if (!alive.current) return;
      setSaved(next);
      setDraft(null);
      setSwap(null);
    });

  if (draft) {
    const now =
      swap && draft.meals.find((m) => m.date === swap.meal.date && m.slot === swap.meal.slot);
    const shown = now?.dishes[swap!.index]?.recipe_id;
    return (
      <section className="panel home-section home-schedule">
        <h2>改成这样？</h2>
        {draft.removed.map((row) => (
          <p key={row.date + row.slot}>不做了：{mealName(row, draft.as_of)}</p>
        ))}
        {draft.notes.map((note) => (
          <p key={note}>{note}</p>
        ))}
        <ArrangedMeals meals={draft.meals} today={draft.as_of} foods={foods} />
        {draft.meals.length > 0 && (
          <p className="schedule-bill">{billText(draft.shopping, draft.budget)}</p>
        )}
        <div className="row">
          <button disabled={busy} onClick={() => void save(draftBody(draft))}>
            就这么安排
          </button>
          {swap && shown && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => void swapDish(swap.meal, swap.index, [...swap.seen, shown], draft)}
            >
              再换一道
            </button>
          )}
          <button
            className="text-button"
            disabled={busy}
            onClick={() => {
              setDraft(null);
              setSwap(null);
            }}
          >
            算了
          </button>
        </div>
        {error && <p role="alert">{error}</p>}
      </section>
    );
  }

  const missed = missedMeals(saved),
    coming = comingMeals(saved),
    broken = brokenDishes(saved);
  if (!coming.length && !missed.length)
    return assistant ? (
      <section className="panel home-section home-schedule">
        <h2>这几天吃什么</h2>
        <div className="row">
          <button className="secondary" onClick={onAsk}>
            说说想怎么吃，让助手排
          </button>
        </div>
      </section>
    ) : null;
  return (
    <section className="panel home-section home-schedule">
      <div className="panel-heading">
        <h2>这几天吃什么</h2>
        {assistant && (
          <button className="text-button" onClick={onAsk}>
            跟助手改
          </button>
        )}
      </div>
      {missed.length > 0 && (
        <div className="schedule-ask">
          <p>
            {missed
              .map(
                (meal) =>
                  `${mealName(meal, saved.today)}的${meal.dishes
                    .filter((dish) => dish.state === 'missed')
                    .map((dish) => dish.name)
                    .join('、')}`,
              )
              .join('，')}
            没做
          </p>
          <div className="row">
            <button disabled={busy} onClick={() => void preview({ type: 'postpone' })}>
              往后顺延
            </button>
            <button
              className="secondary"
              disabled={busy}
              onClick={() => void save(withoutMissed(saved))}
            >
              不做了
            </button>
          </div>
        </div>
      )}
      {broken.length > 0 && (
        <div className="schedule-ask">
          <p>{broken.join('、')}现在做不成了</p>
          <div className="row">
            <button disabled={busy} onClick={() => void preview({ type: 'repair' })}>
              换成能做的
            </button>
          </div>
        </div>
      )}
      <ArrangedMeals
        meals={coming}
        today={saved.today}
        foods={foods}
        actions={(meal, dish, index) => {
          const recipe = byId.get(dish.recipe_id);
          if (dish.state === 'done') return null;
          return (
            <div className="arranged-actions">
              {meal.date === saved.today && recipe && dish.state !== 'refused' && (
                <button
                  disabled={busy}
                  onClick={() => onCook(recipe, meal.portion ?? meal.servings)}
                >
                  开始做饭
                </button>
              )}
              <MoreActions label="改">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    // A dish that is cooked is out of the arrangement, so it does not count here.
                    const left = meal.dishes.slice(0, index).filter((d) => d.state !== 'done');
                    void swapDish(meal, left.length, [dish.recipe_id], null);
                  }}
                >
                  换一道
                </button>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void preview({ type: 'remove', date: meal.date, slot: meal.slot })}
                >
                  这顿不做了
                </button>
              </MoreActions>
            </div>
          );
        }}
      />
      <div className="schedule-buy">
        <p className="schedule-bill">{billText(saved.shopping, saved.budget)}</p>
        {needsShopping(saved.shopping) && (
          <button
            className="secondary"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                const list =
                  saved.shopping_list_id ||
                  (await mutation('/schedule/shopping', { expected_version: saved.version })).id;
                onShop(list);
              })
            }
          >
            {saved.shopping_list_id ? '看采购清单' : '生成采购清单'}
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
