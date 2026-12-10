import { useEffect, useRef, useState } from 'react';
import { SessionChangedError } from './session';
import { timeLabel } from './personalTime';
import { Icon, MoreActions, RecipeArt } from './ui';
import { methodName } from './cookingMethods';
import { NO_HISTORY, type Api } from './kitchen';
import NutritionAddons from './NutritionAddons';
import { fitLine, fitTags, gapStatusText } from './nutritionText';
import {
  cardTags,
  emptyView,
  equipmentButton,
  minutesLine,
  needsLine,
  priceLine,
  reasonLine,
  stockLine,
  withEquipment,
} from './recommendationText';

type Weights = {
  inventory: number;
  expiry: number;
  repetition: number;
  purchase_cost: number;
  nutrition: number;
};
const preset = (inventory: number, expiry: number, repetition: number, nutrition = 0) => ({
  inventory,
  expiry,
  repetition,
  purchase_cost: 0,
  nutrition,
});
const PRESETS: Record<string, { label: string; weights: Weights }> = {
  default: { label: '默认', weights: preset(60, 40, 10) },
  clear_fridge: { label: '清冰箱', weights: preset(40, 80, 10) },
  quick: { label: '快速做', weights: preset(60, 40, 10) },
  less_shopping: { label: '少买东西', weights: preset(100, 20, 10) },
  variety: { label: '换换口味', weights: preset(60, 40, 30) },
  // Only offered while nutrition is on; the server scores it the same either way.
  nutrition: { label: '补营养', weights: preset(40, 30, 10, 60) },
};
const WEIGHT_LABELS: Record<keyof Weights, string> = {
  inventory: '库存覆盖',
  expiry: '临期优先',
  repetition: '近期重复惩罚',
  purchase_cost: '每元补购成本惩罚',
  nutrition: '营养契合',
};
const units: Record<string, string> = { g: '克', ml: '毫升', piece: '个' };
export default function RecommendationPanel({
  api,
  result,
  onResult,
  preferenceText,
  onCook,
  onAdd,
  onSave,
  onSettings,
  onDiscover,
  favorites,
  onFavorite,
  nutritionEnabled = false,
  hideEnergy = false,
  onMealLogged,
}: {
  api: Api;
  result: any;
  onResult: (value: any) => void;
  preferenceText: (candidate: any) => string;
  onCook: (candidate: any) => void;
  onAdd: (candidate: any) => void;
  onSave: (candidate: any, request: any) => Promise<void>;
  onSettings: () => void;
  onDiscover: (constraints: any) => void;
  favorites?: Record<string, { favorite?: boolean; rating?: string }>;
  onFavorite?: (
    candidate: any,
    next: { favorite: boolean; rating: 'neutral' | 'like' | 'dislike' },
  ) => Promise<unknown>;
  nutritionEnabled?: boolean;
  hideEnergy?: boolean;
  onMealLogged?: () => Promise<void>;
}) {
  const initial = result?.request || {};
  const [scenario, setScenario] = useState(initial.scenario || 'default');
  // A saved request leaves out a zero nutrition weight, so fill every key from the default.
  const [weights, setWeights] = useState<Weights>({
    ...PRESETS.default.weights,
    ...initial.score_weights,
  });
  const [addonsFor, setAddonsFor] = useState('');
  // With cards on screen the conditions stay folded; with none yet, they are what to fill in.
  const [conditionsOpen, setConditionsOpen] = useState(!result);
  const [minutes, setMinutes] = useState<number | null>(
    result && 'manualMinutes' in result ? result.manualMinutes : (initial.max_minutes ?? null),
  );
  const [normalMinutes, setNormalMinutes] = useState<number | null>(null);
  const [budget, setBudget] = useState(initial.budget || '');
  const [optional, setOptional] = useState(initial.include_optional || false);
  const [extra] = useState(() =>
    Object.fromEntries(
      ['servings', 'equipment', 'excluded_ingredients']
        .filter((k) => initial[k] !== undefined)
        .map((k) => [k, initial[k]]),
    ),
  );
  const skipped: string[] = result?.skipped || [];
  const setSkipped = (ids: string[]) => onResult({ ...result, skipped: ids });
  const [busy, setBusy] = useState(false),
    [error, setError] = useState('');
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    api('/me/preferences')
      .then((p) => {
        if (alive.current) setNormalMinutes(p.max_minutes);
      })
      .catch((e) => {
        if (alive.current && !(e instanceof SessionChangedError)) setError(e.message);
      });
    return () => {
      alive.current = false;
    };
  }, []);
  const baseMinutes = minutes ?? normalMinutes;
  // An unloaded preference is unknown, not a 20-minute allowance. Null lets the
  // server apply the saved limit before the quick-scene cap, even during a slow GET.
  const effectiveMinutes =
    baseMinutes === null ? null : scenario === 'quick' ? Math.min(baseMinutes, 20) : baseMinutes;
  const candidates = result?.candidates || [];
  const remaining = candidates.filter((c: any) => !skipped.includes(c.recipe.id));
  const visible = remaining.slice(0, 3);
  function changed() {
    onResult(null);
    setError('');
  }
  function selectScenario(value: string) {
    changed();
    setScenario(value);
    if (PRESETS[value]) setWeights(PRESETS[value].weights);
    if (value === 'default') setMinutes(null);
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
  async function recommend() {
    if (
      effectiveMinutes !== null &&
      (!Number.isInteger(effectiveMinutes) || effectiveMinutes < 1 || effectiveMinutes > 480)
    )
      throw new Error('用时上限须为1至480的整数');
    const request = {
      ...extra,
      scenario,
      score_weights: weights,
      max_minutes: effectiveMinutes,
      include_optional: optional,
      budget: budget || null,
    };
    const data = await api('/recommendations', 'POST', request);
    if (alive.current) {
      onResult({ ...data, request, manualMinutes: minutes });
    }
  }
  const discovery = () =>
    onDiscover(result?.constraints || { ...extra, max_minutes: effectiveMinutes });
  const empty = emptyView(result);
  // A request that names its own equipment ignores the saved list, so adding to it would not help.
  const offerEquipment = empty.missingEquipment.length > 0 && !('equipment' in extra);
  async function addEquipment() {
    const saved = await api('/me/preferences');
    await api('/me/preferences', 'PUT', {
      ...saved,
      equipment: withEquipment(saved.equipment || [], empty.missingEquipment),
    });
    await recommend();
  }
  return (
    <section className="panel recommendation-panel">
      <details
        className="recommendation-conditions"
        open={conditionsOpen}
        onToggle={(e) => setConditionsOpen(e.currentTarget.open)}
      >
        <summary>调整条件</summary>
        <fieldset disabled={busy} className="recommendation-controls">
          <label>
            推荐场景
            <select value={scenario} onChange={(e) => selectScenario(e.target.value)}>
              {Object.entries(PRESETS)
                .filter(([key]) => key !== 'nutrition' || nutritionEnabled)
                .map(([key, p]) => (
                  <option value={key} key={key}>
                    {p.label}
                  </option>
                ))}
              <option value="custom">自定义</option>
            </select>
          </label>
          <label>
            本次用时上限（分钟）
            <input
              type="number"
              min="1"
              max="480"
              step="1"
              value={effectiveMinutes ?? ''}
              placeholder="使用厨房偏好"
              onChange={(e) => {
                changed();
                setScenario('custom');
                setMinutes(e.target.value === '' ? null : Number(e.target.value));
              }}
            />
          </label>
          {scenario === 'quick' && (
            <small>最多20分钟；切换其他场景会恢复手动基线或厨房偏好的用时。</small>
          )}
          {scenario === 'less_shopping' && <p>优先少缺几种食材，不代表价格最低。</p>}
          {scenario === 'nutrition' && (
            <p>按今天还差的关注项给菜加分，菜按「我吃 1 份」计算；营养数据不足的菜排在后面。</p>
          )}
          <details className="recommendation-options">
            <summary>预算与更多偏好</summary>
            <label>
              本次补购预算（元，可留空）
              <input
                type="number"
                min="0"
                step="0.01"
                value={budget}
                onChange={(e) => {
                  changed();
                  setScenario('custom');
                  setBudget(e.target.value);
                }}
              />
            </label>
            <label>
              本餐使用可选配料
              <input
                type="checkbox"
                checked={optional}
                onChange={(e) => {
                  changed();
                  setScenario('custom');
                  setOptional(e.target.checked);
                }}
              />
            </label>
            <details>
              <summary>推荐评分权重</summary>
              <p>厨具、忌口、数量和预算检查始终有效。成本权重启用时，未知价格排在完整报价之后。</p>
              {(Object.keys(WEIGHT_LABELS) as (keyof Weights)[])
                .filter((k) => k !== 'nutrition' || nutritionEnabled || weights.nutrition > 0)
                .map((k) => (
                  <label key={k}>
                    {WEIGHT_LABELS[k]}
                    <input
                      type="number"
                      min="0"
                      max="100"
                      step="1"
                      value={weights[k]}
                      onChange={(e) => {
                        changed();
                        setScenario('custom');
                        setWeights({ ...weights, [k]: Number(e.target.value) });
                      }}
                    />
                  </label>
                ))}
            </details>
          </details>
          {result && (
            <p className="muted">
              {result.personalization?.enabled ? '个性化排序已开启' : '个性化排序已关闭'}
              {result.personalization?.history_count
                ? ` · 基于最近${result.personalization.history_count}次完成记录`
                : ' · 偏好仍在积累'}
            </p>
          )}
          <button onClick={() => void run(recommend)}>{busy ? '处理中…' : '生成本餐推荐'}</button>
        </fieldset>
      </details>
      {error && <p role="alert">{error}</p>}
      {result && (
        <>
          {scenario === 'nutrition' && result.nutrition && result.nutrition.status !== 'ok' && (
            <p className="muted">{gapStatusText(result.nutrition.status)}</p>
          )}
          {result.nutritionStale && (
            <p role="status">刚记了一餐，营养标签还是之前算的。重新推荐会按新的缺口排。</p>
          )}
          {candidates.length === 0 && empty.noRecipes ? (
            <div className="recommendation-empty">
              <p>还没有菜谱。录入或发现一道菜谱后，这里会按库存帮你挑。</p>
              <div className="row">
                <button className="secondary" onClick={discovery}>
                  发现菜谱
                </button>
              </div>
            </div>
          ) : candidates.length === 0 ? (
            <div className="recommendation-empty">
              <p>没有符合条件的菜谱，请核对厨具、用时与忌口设置。</p>
              <ul>
                {empty.reasons.map((line) => (
                  <li key={line}>{line}</li>
                ))}
              </ul>
              {empty.overlap && (
                <p className="muted">同一道菜可能有多个排除原因，以上数量不可相加为菜谱总数。</p>
              )}
              {offerEquipment && (
                <p>
                  这些菜要用到{empty.missingEquipment.join('、')}
                  。家里有的话，点一下加进厨房偏好，再重新推荐。
                </p>
              )}
              <div className="row">
                {offerEquipment && (
                  <button disabled={busy} onClick={() => void run(addEquipment)}>
                    {equipmentButton(empty.missingEquipment)}
                  </button>
                )}
                <button className="secondary" onClick={onSettings}>
                  调整厨房偏好
                </button>
                <button className="secondary" onClick={discovery}>
                  发现菜谱
                </button>
              </div>
            </div>
          ) : visible.length === 0 ? (
            <div role="status">
              <p>本次候选已看完</p>
              <div className="row">
                <button disabled={busy} onClick={() => setSkipped([])}>
                  重置本次候选
                </button>
                <button className="secondary" onClick={onSettings}>
                  调整条件
                </button>
                <button className="secondary" onClick={discovery}>
                  发现菜谱
                </button>
              </div>
            </div>
          ) : (
            <div className="recommendation-cards">
              {visible.map((c: any) => {
                const nutritionOk = !!c.nutrition && result.nutrition?.status === 'ok';
                const tags = cardTags(
                  c,
                  nutritionOk ? fitTags(c.nutrition, hideEnergy) : [],
                  scenario,
                );
                const minutesText = minutesLine(c.time_estimate),
                  needs = needsLine(c);
                return (
                  <article className="recommendation-card" key={c.recipe.id}>
                    <RecipeArt
                      names={(c.recipe.ingredients || []).map((i: any) => i.name).join('、')}
                    />
                    <div className="card-body">
                      <h3>
                        {c.recipe.name}
                        {Number(c.servings) !== 1 && ` · ${c.servings} 人份`}
                      </h3>
                      <p className="card-meta">
                        {minutesText && (
                          <span>
                            <Icon name="clock" />
                            {minutesText}
                          </span>
                        )}
                        {needs && (
                          <span className={c.can_cook_now ? 'ready' : 'missing'}>
                            <Icon name={c.can_cook_now ? 'check' : 'cart'} />
                            {needs}
                          </span>
                        )}
                      </p>
                      {tags.length > 0 && (
                        <p className="card-tags">
                          {tags.map((tag) => (
                            <span className="tag" key={tag}>
                              {tag}
                            </span>
                          ))}
                        </p>
                      )}
                      <details className="card-why">
                        <summary>为什么推荐</summary>
                        <p className="time-estimate">{timeLabel(c.time_estimate)}</p>
                        {stockLine(c) && <p>{stockLine(c)}</p>}
                        {!c.can_cook_now && (
                          <p>
                            需采购{c.missing_ingredient_count ?? c.shopping.length}种食材：
                            {c.shopping
                              .map(
                                (i: any) =>
                                  i.name + ' ' + Number(i.missing_quantity) + units[i.unit],
                              )
                              .join('；')}
                          </p>
                        )}
                        {priceLine(c) && <p>{priceLine(c)}</p>}
                        {nutritionOk && fitLine(c.nutrition, hideEnergy) && (
                          <p>{fitLine(c.nutrition, hideEnergy)}</p>
                        )}
                        <ul className="preference-explanation">
                          {preferenceText(c) !== NO_HISTORY && (
                            <li>
                              {c.recipe.name}：{preferenceText(c)}
                            </li>
                          )}
                          {c.memory_preference?.reasons?.map((r: any) => (
                            <li key={`${r.category}:${r.target}`}>
                              长期偏好：
                              {r.category === 'time'
                                ? `${r.target}分钟内`
                                : r.category === 'cooking_method'
                                  ? methodName(r.target)
                                  : r.target}
                              （{r.polarity > 0 ? '偏好' : '少推荐'}）
                            </li>
                          ))}
                          <li>{reasonLine(c, scenario)}</li>
                        </ul>
                      </details>
                    </div>
                    <div className="recommendation-actions">
                      <button disabled={busy} onClick={() => onCook(c)}>
                        开始做饭
                      </button>
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={() => setSkipped([...skipped, c.recipe.id])}
                      >
                        换一道
                      </button>
                      <MoreActions label="更多">
                        {nutritionEnabled && nutritionOk && c.nutrition.fit !== null && (
                          <button
                            className="secondary"
                            aria-expanded={addonsFor === c.recipe.id}
                            onClick={() =>
                              setAddonsFor(addonsFor === c.recipe.id ? '' : c.recipe.id)
                            }
                          >
                            再加一样
                          </button>
                        )}
                        <button className="secondary" disabled={busy} onClick={() => onAdd(c)}>
                          加入采购组合
                        </button>
                        <button
                          disabled={busy}
                          onClick={() => void run(() => onSave(c, result.request))}
                        >
                          保存这餐方案
                        </button>
                        {onFavorite && (
                          <button
                            className={favorites?.[c.recipe.id]?.favorite ? 'chosen' : 'secondary'}
                            aria-pressed={!!favorites?.[c.recipe.id]?.favorite}
                            disabled={busy}
                            onClick={() =>
                              void run(async () => {
                                await onFavorite(c, {
                                  favorite: !favorites?.[c.recipe.id]?.favorite,
                                  rating:
                                    (favorites?.[c.recipe.id]?.rating as
                                      'neutral' | 'like' | 'dislike') || 'neutral',
                                });
                              })
                            }
                          >
                            {favorites?.[c.recipe.id]?.favorite ? '已收藏' : '收藏'}
                          </button>
                        )}
                      </MoreActions>
                    </div>
                    {nutritionEnabled && addonsFor === c.recipe.id && (
                      <NutritionAddons
                        api={api}
                        recipeId={c.recipe.id}
                        includeOptional={c.include_optional}
                        hideEnergy={hideEnergy}
                        onLogged={async () => {
                          // The scores were worked out before this meal; say so rather than
                          // re-rank the cards under the user's hand.
                          onResult({ ...result, nutritionStale: true });
                          await onMealLogged?.();
                        }}
                      />
                    )}
                  </article>
                );
              })}
            </div>
          )}
          {candidates.length > 0 && candidates.length < 3 && (
            <button className="text-button" onClick={discovery}>
              只有 {candidates.length} 道合适的菜，去发现更多
            </button>
          )}
        </>
      )}
    </section>
  );
}
