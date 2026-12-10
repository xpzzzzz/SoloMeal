import { useState } from 'react';
import type { Api } from './kitchen';
import {
  amountText,
  coverageText,
  enoughData,
  FOOD_GROUPS,
  label,
  reasonText,
  roundAmount,
} from './nutritionText';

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
          <p className="muted">
            {coverageText(data.coverage)}
            {!enoughData(data.coverage) && '，数据不足，以下数值偏少'}
          </p>
          <ul>
            {SHOWN.filter((key) => !hideEnergy || key !== 'energy_kcal').map((key) => (
              <li key={key}>
                {label(key)}
                <span>{amountText(key, data.nutrients[key]?.amount)}</span>
              </li>
            ))}
          </ul>
          {Object.keys(data.food_groups).length > 0 && (
            <p className="footnote">
              {Object.entries(data.food_groups)
                .map(
                  ([group, grams]) =>
                    `${FOOD_GROUPS[group] || group} ${roundAmount('g', grams)} 克`,
                )
                .join('，')}
            </p>
          )}
          {missing.length > 0 && (
            <p className="footnote">
              缺数据：
              {missing.map((item: any) => `${item.name}（${reasonText(item.reason)}）`).join('、')}
              。可在「营养」页的食材营养数据里补上。
            </p>
          )}
          <p className="footnote">油、盐和调料按用量全部计入，不计烹调损失。</p>
        </>
      )}
    </details>
  );
}
