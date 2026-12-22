import { useState } from 'react';
import type { Api } from './kitchen';
import { amountText, enoughData, label, reasonText } from './nutritionText';

const SHOWN = ['energy_kcal', 'protein_g', 'fat_g', 'carbohydrate_g', 'fiber_g', 'sodium_mg'];

// A recipe card's "每份营养（约）": read only when opened, so the list stays one request.
export default function RecipeNutrition({
  api,
  recipeId,
  hideEnergy,
}: {
  api: Api;
  recipeId: string;
  hideEnergy: boolean;
}) {
  const [data, setData] = useState<any>(null);
  const [error, setError] = useState('');
  async function load() {
    setError('');
    try {
      setData(await api('/recipes/' + recipeId + '/nutrition'));
    } catch (e) {
      setError(e instanceof Error ? e.message : '营养暂时读不到');
    }
  }
  const missing = (data?.items || []).filter((item: any) => item.reason && item.reason !== 'skip');
  return (
    <details
      className="recipe-nutrition"
      onToggle={(e) => {
        if ((e.target as HTMLDetailsElement).open && !data) void load();
      }}
    >
      <summary>每份营养（约）</summary>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p className="muted">正在计算…</p>}
      {data && (
        <>
          {!enoughData(data.coverage) && (
            <p className="muted">有些食材没有营养数据，实际会更多。</p>
          )}
          <ul>
            {SHOWN.filter((key) => !hideEnergy || key !== 'energy_kcal').map((key) => (
              <li key={key}>
                {label(key)}
                <span>{amountText(key, data.nutrients[key]?.amount)}</span>
              </li>
            ))}
          </ul>
          {missing.length > 0 && (
            <p className="footnote">
              缺数据：
              {missing.map((item: any) => `${item.name}（${reasonText(item.reason)}）`).join('、')}
              。
            </p>
          )}
        </>
      )}
    </details>
  );
}
