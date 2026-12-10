import { useEffect, useRef, useState } from 'react';
import type { Api } from './kitchen';
import { units } from './kitchen';
import { SessionChangedError } from './session';
import { FOOD_GROUPS, fitLine, fitTags, gapStatusText, type FitView } from './nutritionText';

type Addon = FitView & {
  ingredient_id: string;
  name: string;
  unit: string;
  quantity: string;
  grams: string;
  food_group: string | null;
};

const amount = (addon: Addon) => Number(addon.quantity) + ' ' + (units[addon.unit] || addon.unit);

// 加一样: up to three things at home that need no cooking and help this meal most, optionally
// after one portion of a recommended dish. "吃了" logs one from inventory; nothing is added
// to a shopping list on its own.
export default function NutritionAddons({
  api,
  recipeId,
  includeOptional = false,
  hideEnergy = false,
  standalone = false,
  onLogged,
}: {
  api: Api;
  recipeId?: string;
  includeOptional?: boolean;
  hideEnergy?: boolean;
  // On its own panel it gets a page heading; under a recommended dish a small one.
  standalone?: boolean;
  onLogged?: () => Promise<void>;
}) {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const alive = useRef(true);
  // A retried "吃了" reuses its key, so a lost response cannot log the same portion twice.
  const keys = useRef(new Map<string, string>());
  async function load() {
    const query = new URLSearchParams();
    if (recipeId) query.set('recipe_id', recipeId);
    if (includeOptional) query.set('include_optional', 'true');
    const text = query.toString();
    const result = await api('/nutrition/addons' + (text ? '?' + text : ''));
    if (alive.current) setData(result);
  }
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await action();
    } catch (e) {
      if (alive.current && !(e instanceof SessionChangedError))
        setError(e instanceof Error ? e.message : '请求失败，请重试');
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  useEffect(() => {
    alive.current = true;
    void run(load);
    return () => {
      alive.current = false;
    };
  }, [recipeId, includeOptional]);
  async function eat(addon: Addon) {
    const source = {
      type: 'inventory',
      ingredient_id: addon.ingredient_id,
      quantity: addon.quantity,
      unit: addon.unit,
    };
    const signature = JSON.stringify(source);
    let key = keys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(signature, key);
    }
    await api('/meals', 'POST', { source }, key);
    keys.current.delete(signature);
    if (!alive.current) return;
    setNotice(`已记下吃了 ${amount(addon)}${addon.name}，库存已扣减。`);
    await onLogged?.();
    await load();
  }
  const addons: Addon[] = data?.addons || [];
  const groups: string[] = data?.suggest_groups || [];
  return (
    <div className="nutrition-addons" aria-busy={busy}>
      {standalone ? (
        <div className="panel-heading">
          <h2>加一样</h2>
          <span className="muted">不用做饭，从库存里挑能直接吃的</span>
        </div>
      ) : (
        <h4>再加一样</h4>
      )}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {!data ? (
        !error && <p className="muted">正在找家里能直接吃的…</p>
      ) : data.status !== 'ok' ? (
        <p className="muted">{gapStatusText(data.status)}</p>
      ) : addons.length === 0 ? (
        <p className="muted">
          {groups.length > 0
            ? `家里没有能直接吃、又能补上的东西。想补的话，可以把${groups
                .map((group) => FOOD_GROUPS[group] || group)
                .join('、')}加进采购清单。`
            : recipeId
              ? '吃完这道菜，这顿该补的就差不多了。'
              : '家里没有能直接吃、又能补上这顿缺口的东西。'}
        </p>
      ) : (
        <ul>
          {addons.map((addon) => (
            <li key={addon.ingredient_id} className="row">
              <span>
                <b>
                  {addon.name} {amount(addon)}
                </b>
                {fitTags(addon, hideEnergy).map((tag) => (
                  <span className="tag" key={tag}>
                    {tag}
                  </span>
                ))}
                <small className="muted"> {fitLine(addon, hideEnergy, '')}</small>
              </span>
              <button
                className="secondary"
                disabled={busy}
                onClick={() => void run(() => eat(addon))}
              >
                吃了
              </button>
            </li>
          ))}
        </ul>
      )}
      <p className="footnote">按标准一份估算，只从库存里没过期的东西里挑；点「吃了」会扣减库存。</p>
    </div>
  );
}
