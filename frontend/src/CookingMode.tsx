import React, { useEffect, useRef, useState } from 'react';
import {
  elapsed,
  pause,
  resume,
  defaultMinutes,
  timerPrefix,
  Timer,
  scaledQuantity,
} from './cookingTimer';
import { SessionChangedError } from './session';
type Recipe = {
  id: string;
  version: number;
  name: string;
  servings: number;
  steps: string[];
  ingredients: { name: string; quantity: string; unit: string; optional?: boolean }[];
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
};
const units: Record<string, string> = { g: '克', ml: '毫升', piece: '个', kg: '千克', l: '升' };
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
  api,
  onDone,
}: {
  userId: string;
  start: CookingStart | null;
  onStartHandled: () => void;
  api: (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
  onDone: (record?: { id: string; servings: number; recipe: { name: string } }) => void;
}) {
  const [draft, setDraft] = useState<Draft | null>(null),
    [saved, setSaved] = useState(() => drafts(userId));
  const [setup, setSetup] = useState<CookingStart | null>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const [latest, setLatest] = useState<Recipe | null>(null);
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
      <section className="panel">
        <h2>发现未完成计时</h2>
        <p>运行中的计时包含刷新和后台停留；仅支持单标签页操作。</p>
        {saved.map((d) => (
          <div className="row" key={storageKey(d)}>
            <span>
              {d.recipe.name} · 版本 {d.recipe_version} ·{' '}
              {d.state === 'paused' ? '已暂停' : '计时中'}
            </span>
            <button
              onClick={() => {
                save(d);
                setError('');
              }}
            >
              继续未完成做饭
            </button>
            <button className="secondary" onClick={() => discard(d)}>
              丢弃计时
            </button>
          </div>
        ))}
      </section>
    ) : null;
  if (setup && !draft) {
    const previous = saved.find((d) => d.recipe.id === setup.recipe.id);
    return (
      <section className="panel cooking-mode">
        <h2>开始做饭 · {setup.recipe.name}</h2>
        {previous ? (
          <p>发现这道菜的未完成计时（版本 {previous.recipe_version}）。</p>
        ) : (
          <>
            <label>
              做饭人数
              <input
                type="number"
                min="1"
                max="10"
                value={setup.servings ?? setup.recipe.servings}
                onChange={(e) => setSetup({ ...setup, servings: Number(e.target.value) })}
              />
            </label>
            <label className="check-label">
              <input
                type="checkbox"
                checked={setup.includeOptional ?? false}
                onChange={(e) => setSetup({ ...setup, includeOptional: e.target.checked })}
              />
              使用可选食材
            </label>
          </>
        )}
        <div className="row">
          {previous ? (
            <>
              <button
                onClick={() => {
                  save(previous);
                  setSetup(null);
                }}
              >
                继续未完成做饭
              </button>
              <button className="secondary" onClick={() => discard(previous)}>
                丢弃计时
              </button>
            </>
          ) : (
            <button
              disabled={
                !Number.isInteger(setup.servings ?? setup.recipe.servings) ||
                (setup.servings ?? setup.recipe.servings) < 1 ||
                (setup.servings ?? setup.recipe.servings) > 10
              }
              onClick={begin}
            >
              开始步骤与计时
            </button>
          )}
          <button className="secondary" onClick={() => setSetup(null)}>
            取消开始
          </button>
        </div>
      </section>
    );
  }
  if (!draft) return null;
  const d = draft,
    seconds = Math.floor(elapsed(d) / 1000);
  return (
    <section className="panel cooking-mode" aria-label="做饭模式">
      <h2>{d.recipe.name} · 做饭模式</h2>
      <p>
        {d.servings} 人份 · 菜谱版本 {d.recipe_version} · {d.include_optional ? '包含' : '不含'}
        可选食材
      </p>
      <ul>
        {d.recipe.ingredients
          .filter((i) => !i.optional || d.include_optional)
          .map((i, n) => (
            <li key={n}>
              {i.name}：{scaledQuantity(i.quantity, d.servings, d.recipe.servings, i.unit)}{' '}
              {units[i.unit] ?? i.unit}
            </li>
          ))}
      </ul>
      <p className="timer" aria-label="总计时">
        {Math.floor(seconds / 60)} 分 {seconds % 60} 秒 ·{' '}
        {d.state === 'paused' ? '已暂停' : '计时中'}
      </p>
      <p>
        第 {d.current_step + 1} / {d.recipe.steps.length} 步
      </p>
      <p className="cooking-step">{d.recipe.steps[d.current_step]}</p>
      <label>
        当前步骤已完成
        <input
          type="checkbox"
          disabled={busy || !!d.submission}
          checked={d.completed_steps.includes(d.current_step)}
          onChange={(e) =>
            save({
              ...d,
              completed_steps: e.target.checked
                ? [...d.completed_steps, d.current_step]
                : d.completed_steps.filter((n) => n !== d.current_step),
            })
          }
        />
      </label>
      <p>
        已完成 {d.completed_steps.length} / {d.recipe.steps.length} 步
      </p>
      <div className="row">
        <button
          className="secondary"
          disabled={busy || !!d.submission || d.current_step === 0}
          onClick={() => save({ ...d, current_step: d.current_step - 1 })}
        >
          上一步
        </button>
        <button
          className="secondary"
          disabled={busy || !!d.submission || d.current_step === d.recipe.steps.length - 1}
          onClick={() => save({ ...d, current_step: d.current_step + 1 })}
        >
          下一步
        </button>
        <button
          disabled={busy || !!d.submission || !!d.ending}
          onClick={() => save({ ...d, ...(d.state === 'running' ? pause(d) : resume(d)) })}
        >
          {d.state === 'running' ? '暂停计时' : '继续计时'}
        </button>
        <button
          disabled={busy || !!d.ending}
          onClick={() => {
            const stopped = pause(d);
            save({
              ...d,
              ...stopped,
              ending: true,
              minutes: String(defaultMinutes(stopped.accumulated_ms)),
              manual: false,
            });
          }}
        >
          结束并确认做饭
        </button>
        <button
          className="secondary"
          disabled={busy}
          onClick={() => {
            setDraft(null);
            setSaved(drafts(userId));
          }}
        >
          退出并保留计时
        </button>
      </div>
      {d.ending && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void confirm();
          }}
        >
          <h3>结束确认</h3>
          <p>只有确认成功才扣库存并新增用餐记录。用时可修改或不记录。</p>
          {defaultMinutes(d.accumulated_ms) > 480 && (
            <p role="alert">计时超过 480 分钟，请手填合法值或不记录。</p>
          )}
          <label>
            实际耗时（分钟）
            <input
              type="number"
              min="1"
              max="480"
              step="1"
              disabled={busy || !!d.submission}
              value={d.minutes ?? ''}
              onChange={(e) => save({ ...d, minutes: e.target.value, manual: true })}
            />
          </label>
          <div className="row">
            <button
              type="button"
              className="secondary"
              disabled={busy || !!d.submission}
              onClick={() => save({ ...d, minutes: '', manual: true })}
            >
              不记录用时
            </button>
            <button type="submit" disabled={busy}>
              {busy ? '正在确认…' : d.submission ? '重试同一次确认' : '确认做饭并扣库存'}
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy || !!d.submission}
              onClick={() => save({ ...d, ending: false })}
            >
              返回步骤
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
      <p className="footnote">
        单标签页计时。系统时钟变化可能影响计时，可在确认时手动修正。退出保留当前运行或暂停状态。
      </p>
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
