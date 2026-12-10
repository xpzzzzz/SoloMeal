import { useEffect, useState } from 'react';
import IngredientNutritionPanel from './IngredientNutritionPanel';
import type { Api, Ingredient, Perform } from './kitchen';
import MealLogForm from './MealLogForm';
import NutritionAddons from './NutritionAddons';
import NutritionTargets from './NutritionTargets';
import {
  amountText,
  coverageText,
  enoughData,
  reasonText,
  shanghaiToday,
  SLOTS,
  SOURCES,
  type TargetRow,
} from './nutritionText';

// 营养: one day's meals against the targets, the last 7 days, and the data gaps to fix.
export default function NutritionPage({
  api,
  mutation,
  perform,
  busy,
  items,
  onInventoryChanged,
}: {
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  busy: boolean;
  items: Ingredient[];
  onInventoryChanged: () => Promise<void>;
}) {
  const today = shanghaiToday();
  const [day, setDay] = useState(today);
  const [report, setReport] = useState<any>(null);
  const [week, setWeek] = useState<any>(null);
  const [fixing, setFixing] = useState('');
  // Bumped after every logged meal so the "加一样" list is worked out again.
  const [logged, setLogged] = useState(0);
  async function load(date = day) {
    const [daily, summary] = await Promise.all([
      api('/nutrition/days/' + date),
      api('/nutrition/summary?days=7'),
    ]);
    setReport(daily);
    setWeek(summary);
  }
  useEffect(() => {
    void perform(() => load(day));
  }, [day]);
  const hideEnergy = !!report?.profile?.hide_energy;
  const focus: string[] = report?.profile?.focus || [];
  const targets: TargetRow[] = report?.targets || [];
  const focused = targets.filter((row) => focus.includes(row.key));
  const others = targets.filter((row) => !focus.includes(row.key));
  const bySlot = Object.keys(SLOTS).map((slot) => ({
    slot,
    meals: (report?.meals || []).filter((meal: any) => meal.meal_slot === slot),
  }));
  return (
    <div className="nutrition-page">
      <section className="panel">
        <div className="panel-heading">
          <h2>{day === today ? '今天吃了什么' : day + ' 吃了什么'}</h2>
          <label className="inline-label">
            日期
            <input
              type="date"
              value={day}
              max={today}
              onChange={(e) => e.target.value && setDay(e.target.value)}
            />
          </label>
        </div>
        {!report ? (
          <p className="muted">正在读取…</p>
        ) : (
          <>
            <p className={enoughData(report.totals.coverage) ? 'muted' : ''}>
              {report.meals.length === 0
                ? '这一天还没有记录。'
                : coverageText(report.totals.coverage) +
                  (enoughData(report.totals.coverage) ? '' : '，数据不足，先不判断够不够')}
            </p>
            {bySlot
              .filter((group) => group.meals.length)
              .map((group) => (
                <div key={group.slot} className="meal-slot">
                  <h3>{SLOTS[group.slot]}</h3>
                  <ul>
                    {group.meals.map((meal: any) => (
                      <li key={meal.id} className="row">
                        <span>
                          {meal.title}
                          {meal.portion ? ` · ${Number(meal.portion)} 份` : ''}
                          <small className="muted">
                            {' '}
                            {SOURCES[meal.source_type]}
                            {!hideEnergy &&
                              ' · ' + amountText('energy_kcal', meal.nutrients.energy_kcal.amount)}
                            {' · 蛋白质 ' +
                              amountText('protein_g', meal.nutrients.protein_g.amount)}
                          </small>
                        </span>
                        <button
                          className="secondary"
                          disabled={busy}
                          onClick={() => {
                            const back =
                              meal.source_type === 'inventory' ? '，并把食材放回库存' : '';
                            if (window.confirm('删除这条记录' + back + '？'))
                              void perform(async () => {
                                await mutation(
                                  '/meals/' + meal.id,
                                  { expected_version: meal.version },
                                  'DELETE',
                                );
                                await load();
                                if (meal.source_type === 'inventory') await onInventoryChanged();
                              });
                          }}
                        >
                          删除
                        </button>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            {focused.length > 0 && (
              <>
                <h3>关注项</h3>
                <NutritionTargets
                  rows={focused}
                  hideEnergy={hideEnergy}
                  empty={report.meals.length === 0}
                />
              </>
            )}
            {others.length > 0 && (
              <details>
                <summary>其他指标</summary>
                <NutritionTargets
                  rows={others}
                  hideEnergy={hideEnergy}
                  empty={report.meals.length === 0}
                />
              </details>
            )}
            {report.missing.length > 0 && (
              <div className="nutrition-missing">
                <h3>缺数据的条目</h3>
                <ul>
                  {report.missing.map((item: any, n: number) => (
                    <li key={n}>
                      {item.name}：{reasonText(item.reason)}
                      {item.ingredient_id && (
                        <button
                          className="text-button"
                          onClick={() => setFixing(item.ingredient_id)}
                        >
                          补数据
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="footnote">
              数值按参考数据估算，只作日常参考，不是医疗或营养建议。目标来源：
              {report.profile.source}。
            </p>
          </>
        )}
      </section>
      {day === today && (
        <section className="panel">
          <NutritionAddons
            key={logged}
            api={api}
            hideEnergy={hideEnergy}
            standalone
            onLogged={async () => {
              await load();
              await onInventoryChanged();
            }}
          />
        </section>
      )}
      <MealLogForm
        api={api}
        mutation={mutation}
        perform={perform}
        busy={busy}
        items={items}
        day={day}
        onLogged={async (meal) => {
          await load();
          setLogged((n) => n + 1);
          if (meal.source_type === 'inventory') await onInventoryChanged();
        }}
      />
      {week && (
        <section className="panel">
          <div className="panel-heading">
            <h2>近 7 天</h2>
            <span className="muted">{week.counted_days} 天记录了两餐以上，参与平均</span>
          </div>
          {week.counted_days === 0 ? (
            <p className="muted">记录满两餐的日子还不够，先不计算平均。</p>
          ) : (
            <NutritionTargets
              rows={week.targets.filter((row: TargetRow) => focus.includes(row.key))}
              hideEnergy={hideEnergy}
            />
          )}
        </section>
      )}
      <IngredientNutritionPanel
        api={api}
        mutation={mutation}
        perform={perform}
        busy={busy}
        focusId={fixing}
        onChanged={() => load()}
      />
    </div>
  );
}
