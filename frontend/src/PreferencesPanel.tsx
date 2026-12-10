import { useEffect, useRef, useState } from 'react';
import { methodName } from './cookingMethods';
import type { Api, Ingredient, Perform } from './kitchen';

export default function PreferencesPanel({
  api,
  perform,
  busy,
  items,
}: {
  api: Api;
  perform: Perform;
  busy: boolean;
  items: Ingredient[];
}) {
  const [value, setValue] = useState({
    equipment: [] as string[],
    excluded_ingredients: [] as string[],
    default_servings: 1,
    max_minutes: 30,
    personal_time_enabled: true,
    personalization_enabled: true,
  });
  const [personalization, setPersonalization] = useState<any>(null);
  const edited = useRef(false);
  const edit = (next: typeof value) => {
    edited.current = true;
    setValue(next);
  };
  useEffect(() => {
    void perform(async () => {
      const [stored, summary] = await Promise.all([
        api('/me/preferences'),
        api('/me/personalization'),
      ]);
      if (!edited.current) setValue(stored);
      setPersonalization(summary);
    });
  }, []);
  return (
    <section className="panel preferences">
      <h2>厨房偏好</h2>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void perform(async () => {
            const saved = await api('/me/preferences', 'PUT', {
              ...value,
              equipment: value.equipment.map((x) => x.trim()).filter(Boolean),
              excluded_ingredients: value.excluded_ingredients.map((x) => x.trim()).filter(Boolean),
            });
            setValue(saved);
            setPersonalization(await api('/me/personalization'));
          });
        }}
      >
        <label>
          现有厨具（逗号分隔）
          <input
            value={value.equipment.join(',')}
            onChange={(e) => edit({ ...value, equipment: e.target.value.split(/[,，]/) })}
          />
        </label>
        <label>
          不吃的食材（逗号分隔）
          <input
            value={value.excluded_ingredients.join(',')}
            onChange={(e) =>
              edit({ ...value, excluded_ingredients: e.target.value.split(/[,，]/) })
            }
          />
        </label>
        <div className="row">
          <label>
            默认人数
            <input
              type="number"
              min="1"
              max="10"
              value={value.default_servings}
              onChange={(e) => edit({ ...value, default_servings: Number(e.target.value) })}
            />
          </label>
          <label>
            最多用时（分钟）
            <input
              type="number"
              min="1"
              max="480"
              value={value.max_minutes}
              onChange={(e) => edit({ ...value, max_minutes: Number(e.target.value) })}
            />
          </label>
        </div>
        <label>
          按我做过的实际用时估计
          <input
            type="checkbox"
            checked={value.personal_time_enabled}
            onChange={(e) => edit({ ...value, personal_time_enabled: e.target.checked })}
          />
        </label>
        <label>
          按我的习惯个性化推荐
          <input
            type="checkbox"
            checked={value.personalization_enabled}
            onChange={(e) => edit({ ...value, personalization_enabled: e.target.checked })}
          />
        </label>
        <p className="footnote">
          开启后，完成记录和收藏/评价会影响推荐排序；关闭后恢复原有库存、临期和重复次数排序。它与个人用时估计开关独立。
        </p>
        <button disabled={busy}>保存偏好</button>
      </form>
      {personalization && (
        <div className="preference-summary">
          <h3>我的偏好摘要</h3>
          <p>
            {personalization.message} · 最近{personalization.window_days}天完成记录{' '}
            {personalization.history_count} 条。
          </p>
          {personalization.top_ingredients.length > 0 && (
            <p>
              常用食材：
              {personalization.top_ingredients
                .map(
                  (x: any) => items.find((i) => i.id === x.ingredient_id)?.name || x.ingredient_id,
                )
                .join('、')}
            </p>
          )}
          {personalization.top_methods.length > 0 && (
            <p>
              常用方式：
              {personalization.top_methods.map((x: any) => methodName(x.method)).join('、')}
            </p>
          )}
          <small>这是基于你的真实完成记录与反馈的可解释摘要，不是模型训练结果。</small>
        </div>
      )}
    </section>
  );
}
