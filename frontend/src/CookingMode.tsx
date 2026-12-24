import React, { useEffect, useRef, useState } from 'react';
import { FoodBadge, Icon, RecipeArt } from './ui';
import { dishKinds, kindOf, TONES } from './dishArt';
import { clock, stepFoods, stepSize, type Food } from './cookingStep';
import {
  elapsed,
  pause,
  resume,
  defaultMinutes,
  timerPrefix,
  Timer,
  scaledQuantity,
} from './cookingTimer';
import UsedAmounts from './UsedAmounts';
import { mealLines, missingText, usedAmounts, type Typed } from './cookingStock';
import type { Batch, Ingredient } from './kitchen';
import { SessionChangedError } from './session';
import { ingredientLine, LAST_STEP_LINE, stepLine, type VoiceCommand } from './voice/commands';
import { useVoice } from './voice/useVoice';
type Recipe = {
  id: string;
  version: number;
  name: string;
  servings: number;
  steps: string[];
  ingredients: {
    ingredient_id: string;
    name: string;
    quantity: string;
    unit: string;
    optional?: boolean;
  }[];
};
export type CookingStart = { recipe: Recipe; servings?: number; includeOptional?: boolean };
type Draft = Timer & {
  user_id: string;
  recipe: Recipe;
  recipe_version: number;
  servings: number;
  include_optional: boolean;
  current_step: number;
  completed_steps: number[];
  operation_key: string;
  submission?: Record<string, unknown>;
  minutes?: string;
  manual?: boolean;
  ending?: boolean;
  used?: Typed;
};
const units: Record<string, string> = { g: '克', ml: '毫升', piece: '个', kg: '千克', l: '升' };
// Oil and seasonings come last: they are in every dish.
function dishFoods(recipe: Recipe, servings: number, optional: boolean): Food[] {
  return recipe.ingredients
    .filter((i) => !i.optional || optional)
    .sort((a, b) => Number(!kindOf(a.name)) - Number(!kindOf(b.name)))
    .map((i) => ({
      name: i.name,
      amount: `${scaledQuantity(i.quantity, servings, recipe.servings, i.unit)} ${units[i.unit] ?? i.unit}`,
    }));
}
// The page takes the colour of the dish's picture.
const tone = (recipe: Recipe) => ({
  background: TONES[dishKinds(recipe.ingredients.map((i) => i.name))[0]],
});
const dishNames = (recipe: Recipe) => recipe.ingredients.map((i) => i.name).join('、');
function Foods({ foods }: { foods: Food[] }) {
  return (
    <ul className="cook-foods">
      {foods.map((food, n) => (
        <li key={n}>
          <FoodBadge name={food.name} />
          <span>{food.name}</span>
          <b>{food.amount}</b>
        </li>
      ))}
    </ul>
  );
}
const storageKey = (d: Draft) => timerPrefix(d.user_id) + d.recipe.id + ':' + d.recipe_version;
function drafts(user: string): Draft[] {
  try {
    return Object.keys(localStorage)
      .filter((k) => k.startsWith(timerPrefix(user)))
      .flatMap((k) => {
        try {
          const d = JSON.parse(localStorage.getItem(k) || 'null');
          return d?.user_id === user &&
            d.recipe?.id &&
            Array.isArray(d.recipe.steps) &&
            Number.isFinite(d.accumulated_ms) &&
            d.operation_key
            ? [d]
            : [];
        } catch {
          return [];
        }
      });
  } catch {
    return [];
  }
}
export default function CookingMode({
  userId,
  start,
  onStartHandled,
  items,
  batches,
  api,
  onShop,
  onDone,
}: {
  userId: string;
  start: CookingStart | null;
  onStartHandled: () => void;
  items: Ingredient[];
  batches: Batch[];
  api: (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
  onShop: (recipe: Recipe, servings: number, includeOptional: boolean) => void;
  onDone: (record?: { id: string; servings: number; recipe: { name: string } }) => void;
}) {
  const [draft, setDraft] = useState<Draft | null>(null),
    [saved, setSaved] = useState(() => drafts(userId));
  const [setup, setSetup] = useState<CookingStart | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const [latest, setLatest] = useState<Recipe | null>(null);
  const [listed, setListed] = useState(false);
  const [, tick] = useState(0);
  const alive = useRef(true);
  const inFlight = useRef(false);
  useEffect(
    () => () => {
      alive.current = false;
    },
    [],
  );
  useEffect(() => {
    if (start) {
      if (draft) {
        setError('请先结束或退出当前做饭模式，再开始另一道菜。');
      } else {
        setSetup(start);
        setError('');
        setSaved(drafts(userId));
      }
      onStartHandled();
    }
  }, [start]);
  useEffect(() => {
    if (draft || setup) document.querySelector('.cooking-mode')?.scrollIntoView({ block: 'start' });
  }, [!!draft, !!setup]);
  useEffect(() => {
    if (draft?.state !== 'running') return;
    const id = setInterval(() => tick((n) => n + 1), 500);
    return () => clearInterval(id);
  }, [draft?.state]);
  const voice = useVoice(!!draft && !draft.ending && !draft.submission, onVoice);
  const lastLine = useRef('');
  function say(line: string) {
    lastLine.current = line;
    voice.say(line);
  }
  // Reads each step as it comes up, whether it was reached by voice or by button.
  useEffect(() => {
    setListed(false);
    if (voice.on && draft) say(stepLine(draft.recipe.steps, draft.current_step));
  }, [voice.on, draft?.recipe, draft?.current_step]);
  function onVoice(command: VoiceCommand) {
    if (!draft || busy) return;
    if (command === 'repeat') say(lastLine.current);
    else if (command === 'ingredients') {
      setListed(true);
      say(ingredientLine(dishFoods(draft.recipe, draft.servings, draft.include_optional)));
    } else if (command === 'previous') {
      if (draft.current_step > 0) goBack(draft);
      else say(lastLine.current);
    } else {
      goOn(draft);
      if (draft.current_step === draft.recipe.steps.length - 1) say(LAST_STEP_LINE);
    }
  }
  function goBack(d: Draft) {
    save({ ...d, current_step: d.current_step - 1 });
  }
  // Going on says this step is done.
  function goOn(d: Draft) {
    save({
      ...d,
      completed_steps: [...new Set([...d.completed_steps, d.current_step])],
      current_step: Math.min(d.current_step + 1, d.recipe.steps.length - 1),
    });
  }
  function leave() {
    setDraft(null);
    setSetup(null);
    setSaved(drafts(userId));
  }
  // On a phone cooking fills the screen, so the phone's own back gesture has to leave it.
  useEffect(() => {
    if (!draft && !setup) return;
    const back = () => {
      if (matchMedia('(max-width: 640px)').matches) leave();
    };
    window.addEventListener('popstate', back);
    return () => window.removeEventListener('popstate', back);
  }, [!!draft, !!setup]);
  function save(d: Draft) {
    setDraft(d);
    try {
      localStorage.setItem(storageKey(d), JSON.stringify(d));
    } catch {
      setError('浏览器无法保存计时草稿；关闭或刷新页面可能丢失计时。');
    }
  }
  function discard(d: Draft) {
    localStorage.removeItem(storageKey(d));
    setSaved(drafts(userId));
  }
  // A recipe's ingredients are always known kinds, so an empty list means it is still loading.
  const stockKnown = items.length > 0;
  const lines = draft
    ? mealLines(draft.recipe, draft.servings, draft.include_optional, batches, items)
    : [];
  const { used, error: unclear } = usedAmounts(lines, draft?.used ?? {});
  function begin() {
    if (!setup) return;
    const r = setup.recipe;
    save({
      user_id: userId,
      recipe: r,
      recipe_version: r.version,
      servings: setup.servings ?? r.servings,
      include_optional: setup.includeOptional ?? false,
      current_step: 0,
      completed_steps: [],
      accumulated_ms: 0,
      running_since_ms: Date.now(),
      state: 'running',
      operation_key: crypto.randomUUID(),
    });
    setSetup(null);
  }
  async function confirm() {
    if (!draft || inFlight.current) return;
    const n = draft.minutes === '' ? null : Number(draft.minutes);
    if (!draft.submission && n !== null && (!Number.isInteger(n) || n < 1 || n > 480)) {
      setError('请填写 1～480 的整数分钟，或选择不记录用时。');
      return;
    }
    const body = draft.submission ?? {
      recipe_id: draft.recipe.id,
      expected_recipe_version: draft.recipe_version,
      servings: draft.servings,
      include_optional: draft.include_optional,
      actual_minutes: n,
      duration_source: n === null ? null : draft.manual ? 'manual' : 'timer',
      used,
      already_cooked: true,
    };
    save({ ...draft, submission: body });
    inFlight.current = true;
    setBusy(true);
    setError('');
    try {
      const record = await api('/cooking', 'POST', body, draft.operation_key);
      if (!alive.current) return;
      discard(draft);
      setDraft(null);
      onDone(record);
    } catch (e) {
      if (!alive.current || e instanceof SessionChangedError) return;
      const status = (e as { status?: number }).status;
      if (!draft.submission && status && status < 500 && status !== 401) {
        save({ ...draft, submission: undefined });
      }
      setError(e instanceof Error ? e.message : '提交失败，计时与步骤已保留');
    } finally {
      inFlight.current = false;
      if (alive.current) setBusy(false);
    }
  }
  if (!draft && !setup)
    return saved.length > 0 ? (
      <section className="panel cook-unfinished">
        {saved.map((d) => (
          <div key={storageKey(d)}>
            <RecipeArt names={dishNames(d.recipe)} compact />
            <p>
              <b>{d.recipe.name}</b>还没做完
            </p>
            <button
              onClick={() => {
                save(d);
                setError('');
              }}
            >
              继续做
            </button>
            <button className="secondary" onClick={() => discard(d)}>
              不做了
            </button>
          </div>
        ))}
      </section>
    ) : null;
  if (setup && !draft) {
    const { recipe } = setup;
    const previous = saved.find((d) => d.recipe.id === recipe.id);
    const servings = setup.servings ?? recipe.servings,
      optional = setup.includeOptional ?? false;
    const extras = recipe.ingredients.filter((i) => i.optional).map((i) => i.name);
    const valid = Number.isInteger(servings) && servings >= 1 && servings <= 10;
    const missing =
      !previous && valid && stockKnown
        ? missingText(mealLines(recipe, servings, optional, batches, items))
        : '';
    const setServings = (value: number) => setSetup({ ...setup, servings: value });
    return (
      <section className="panel cooking-mode" aria-label="准备做饭" style={tone(recipe)}>
        <header className="cook-bar">
          <button className="cook-round" aria-label="先不做" onClick={() => setSetup(null)}>
            <Icon name="back" />
          </button>
          <h2>{recipe.name}</h2>
        </header>
        <div className="cook-stage">
          <RecipeArt names={dishNames(recipe)} compact />
          {previous ? (
            <p className="cook-say">上次还没做完</p>
          ) : (
            <>
              <div className="cook-servings">
                <button
                  className="cook-round"
                  aria-label="少一人"
                  disabled={!valid || servings <= 1}
                  onClick={() => setServings(servings - 1)}
                >
                  <Icon name="minus" />
                </button>
                <input
                  type="number"
                  min="1"
                  max="10"
                  aria-label="做饭人数"
                  value={servings}
                  onChange={(e) => setServings(Number(e.target.value))}
                />
                <span>人份</span>
                <button
                  className="cook-round"
                  aria-label="多一人"
                  disabled={!valid || servings >= 10}
                  onClick={() => setServings(servings + 1)}
                >
                  <Icon name="plus" />
                </button>
              </div>
              {valid && <Foods foods={dishFoods(recipe, servings, optional)} />}
              {extras.length > 0 && (
                <label className="check-label">
                  <input
                    type="checkbox"
                    checked={optional}
                    onChange={(e) => setSetup({ ...setup, includeOptional: e.target.checked })}
                  />
                  加上{extras.join('、')}（可选）
                </label>
              )}
              {missing && <p role="status">{missing}</p>}
            </>
          )}
        </div>
        <div className="cook-actions">
          {previous ? (
            <>
              <button className="secondary" onClick={() => discard(previous)}>
                重新开始
              </button>
              <button
                onClick={() => {
                  save(previous);
                  setSetup(null);
                }}
              >
                继续做
              </button>
            </>
          ) : (
            <>
              {missing && (
                <button
                  className="secondary"
                  onClick={() => {
                    onShop(recipe, servings, optional);
                    setSetup(null);
                  }}
                >
                  加入采购组合
                </button>
              )}
              <button disabled={!valid} onClick={begin}>
                开始做
              </button>
            </>
          )}
        </div>
      </section>
    );
  }
  if (!draft) return null;
  const d = draft,
    { steps } = d.recipe,
    last = d.current_step === steps.length - 1,
    locked = busy || !!d.submission,
    foods = dishFoods(d.recipe, d.servings, d.include_optional),
    ending = !!d.ending || !!d.submission;
  const finish = () => {
    const stopped = pause(d);
    save({
      ...d,
      ...stopped,
      ending: true,
      minutes: String(defaultMinutes(stopped.accumulated_ms)),
      manual: false,
    });
  };
  return (
    <section className="panel cooking-mode" aria-label="做饭模式" style={tone(d.recipe)}>
      <header className="cook-bar">
        <button className="cook-round" aria-label="退出，稍后继续" disabled={busy} onClick={leave}>
          <Icon name="back" />
        </button>
        <h2>
          {d.recipe.name}
          {d.servings !== 1 && <small> {d.servings} 人份</small>}
        </h2>
        <span
          className={'cook-clock' + (d.state === 'paused' ? ' paused' : '')}
          role="timer"
          aria-label="总计时"
        >
          {clock(elapsed(d))}
        </span>
        {!ending && (
          <button
            className="cook-round"
            aria-label={d.state === 'running' ? '暂停计时' : '继续计时'}
            disabled={locked}
            onClick={() => save({ ...d, ...(d.state === 'running' ? pause(d) : resume(d)) })}
          >
            <Icon name={d.state === 'running' ? 'pause' : 'play'} />
          </button>
        )}
      </header>
      <div
        className="cook-progress"
        role="img"
        aria-label={`已完成 ${d.completed_steps.length} / ${steps.length} 步`}
      >
        {steps.map((_, n) => (
          <i
            key={n}
            className={
              d.completed_steps.includes(n) ? 'done' : n === d.current_step ? 'current' : undefined
            }
          />
        ))}
      </div>
      {!ending && (
        <>
          <div className="cook-stage" key={listed ? 'foods' : d.current_step}>
            {listed ? (
              <Foods foods={foods} />
            ) : (
              <>
                <p className="cook-count">
                  第 {d.current_step + 1} / {steps.length} 步
                </p>
                <p className={'cooking-step ' + stepSize(steps[d.current_step])}>
                  {steps[d.current_step]}
                </p>
                <Foods foods={stepFoods(steps, d.current_step, foods)} />
              </>
            )}
          </div>
          {voice.on && (
            <p className="cook-listening" role="status">
              {voice.status}
            </p>
          )}
          <div className="cook-tools">
            <button aria-pressed={listed} onClick={() => setListed(!listed)}>
              <Icon name="list" />
              全部用料
            </button>
            <button aria-pressed={voice.on} onClick={voice.toggle}>
              <Icon name="voice" />
              {voice.on ? '关闭语音' : '开启语音'}
            </button>
            {!last && (
              <button onClick={finish}>
                <Icon name="check" />
                做完了
              </button>
            )}
          </div>
          <div className="cook-actions">
            <button className="secondary" disabled={d.current_step === 0} onClick={() => goBack(d)}>
              上一步
            </button>
            {last ? (
              <button onClick={finish}>做完了</button>
            ) : (
              <button onClick={() => goOn(d)}>下一步</button>
            )}
          </div>
        </>
      )}
      {ending && (
        <form
          className="cook-end"
          onSubmit={(e) => {
            e.preventDefault();
            void confirm();
          }}
        >
          <div className="cook-stage">
            <RecipeArt names={dishNames(d.recipe)} compact />
            <p className="cook-say">做好了</p>
            <p>确认后扣掉用到的食材，记下这一餐。</p>
            {defaultMinutes(d.accumulated_ms) > 480 && (
              <p role="alert">计时超过 480 分钟，请手填合法值或不记录。</p>
            )}
            <div className="cook-minutes">
              <label>
                实际耗时（分钟）
                <input
                  type="number"
                  min="1"
                  max="480"
                  step="1"
                  disabled={locked}
                  value={d.minutes ?? ''}
                  onChange={(e) => save({ ...d, minutes: e.target.value, manual: true })}
                />
              </label>
              <button
                type="button"
                className="secondary"
                disabled={locked}
                onClick={() => save({ ...d, minutes: '', manual: true })}
              >
                不记录用时
              </button>
            </div>
            <UsedAmounts
              lines={lines}
              typed={d.used ?? {}}
              onTyped={(used) => save({ ...d, used })}
              stockKnown={stockKnown && !d.submission}
              disabled={locked}
            />
          </div>
          <div className="cook-actions">
            <button
              type="button"
              className="secondary"
              disabled={locked}
              onClick={() => save({ ...d, ending: false })}
            >
              返回步骤
            </button>
            <button type="submit" disabled={busy || (!d.submission && !!unclear)}>
              {busy ? '正在确认…' : d.submission ? '重试同一次确认' : '确认做饭并扣库存'}
            </button>
          </div>
          {d.submission && <p>确认结果尚未取得，重试将使用同一份数据和操作键，避免重复扣库存。</p>}
        </form>
      )}
      {error && (
        <>
          <p role="alert" className="error">
            {error}（计时与步骤已保留）
          </p>
          {!d.submission && (
            <button
              className="secondary"
              disabled={busy}
              onClick={() => {
                setBusy(true);
                void api('/recipes/' + d.recipe.id)
                  .then((r) => {
                    if (alive.current) setLatest(r);
                  })
                  .catch((e) => {
                    if (alive.current && !(e instanceof SessionChangedError)) setError(e.message);
                  })
                  .finally(() => {
                    if (alive.current) setBusy(false);
                  });
              }}
            >
              读取最新版菜谱供核对
            </button>
          )}
        </>
      )}
      {latest && (
        <div>
          <h3>
            最新版：{latest.name} · 版本 {latest.version}
          </h3>
          <ul>
            {latest.ingredients.map((i, n) => (
              <li key={n}>
                {i.name}：{scaledQuantity(i.quantity, d.servings, latest.servings, i.unit)}{' '}
                {units[i.unit]}
                {i.optional ? '（可选）' : ''}
              </li>
            ))}
          </ul>
          <ol>
            {latest.steps.map((step, n) => (
              <li key={n}>{step}</li>
            ))}
          </ol>
          <button
            disabled={busy}
            onClick={() => {
              discard(d);
              save({
                ...d,
                recipe: latest,
                recipe_version: latest.version,
                current_step: 0,
                completed_steps: [],
                submission: undefined,
              });
              setLatest(null);
              setError('');
            }}
          >
            已核对，使用新版继续（保留计时，重置步骤）
          </button>
        </div>
      )}
    </section>
  );
}

export function DurationEditor({
  record,
  api,
  onSaved,
}: {
  record: { id: string; actual_minutes: number | null; feedback_version: number };
  api: (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
  onSaved: (data: any) => void;
}) {
  const [open, setOpen] = useState(false),
    [value, setValue] = useState(''),
    [version, setVersion] = useState(1),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const keys = useRef(new Map<string, string>());
  const alive = useRef(true);
  useEffect(
    () => () => {
      alive.current = false;
    },
    [],
  );
  return (
    <div>
      <button
        className="secondary"
        onClick={() => {
          setOpen(!open);
          setValue(record.actual_minutes === null ? '' : String(record.actual_minutes));
          setVersion(record.feedback_version);
          setError('');
        }}
        disabled={busy}
      >
        {record.actual_minutes === null ? '填写用时' : '修改用时'}
      </button>
      {open && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (busy) return;
            const n = value === '' ? null : Number(value);
            if (n !== null && (!Number.isInteger(n) || n < 1 || n > 480)) {
              setError('请输入 1～480 的整数分钟或留空');
              return;
            }
            const body = {
              actual_minutes: n,
              duration_source: n === null ? null : 'manual',
              expected_version: version,
            };
            const sig = JSON.stringify(body);
            let key = keys.current.get(sig);
            if (!key) {
              key = crypto.randomUUID();
              keys.current.set(sig, key);
            }
            setBusy(true);
            setError('');
            void api('/cooking/' + record.id + '/duration', 'PUT', body, key)
              .then((data) => {
                if (alive.current) {
                  onSaved(data);
                  setOpen(false);
                }
              })
              .catch((e) => {
                if (alive.current && !(e instanceof SessionChangedError)) setError(e.message);
              })
              .finally(() => {
                if (alive.current) setBusy(false);
              });
          }}
        >
          <label>
            实际耗时（分钟，留空清除）
            <input
              type="number"
              min="1"
              max="480"
              step="1"
              value={value}
              disabled={busy}
              onChange={(e) => setValue(e.target.value)}
            />
          </label>
          <button disabled={busy}>{busy ? '保存中…' : '保存用时'}</button>
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
        </form>
      )}
    </div>
  );
}
