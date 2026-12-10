import { useEffect, useState } from 'react';
import type { Api, Ingredient, Perform } from './kitchen';
import { units } from './kitchen';
import { FOOD_GROUPS, label, SLOTS, SOURCES, unitOf } from './nutritionText';

type Source = 'cooking' | 'inventory' | 'food' | 'label' | 'note';
const LABEL_FIELDS = ['energy_kcal', 'protein_g', 'fat_g', 'carbohydrate_g', 'sodium_mg'];
const UNIT_CHOICES: Record<string, string[]> = {
  g: ['g', 'kg'],
  ml: ['ml', 'l'],
  piece: ['piece'],
};

export function defaultSlot(now = new Date()): string {
  const hour = (now.getUTCHours() + 8) % 24;
  if (hour >= 4 && hour < 10) return 'breakfast';
  if (hour >= 10 && hour < 15) return 'lunch';
  if (hour >= 15 && hour < 21) return 'dinner';
  return 'snack';
}

// 记一餐: five ways in, from cooked leftovers to a name alone.
export default function MealLogForm({
  api,
  mutation,
  perform,
  busy,
  items,
  day,
  onLogged,
}: {
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  busy: boolean;
  items: Ingredient[];
  day: string;
  onLogged: (meal: any) => Promise<void>;
}) {
  const [source, setSource] = useState<Source>('cooking');
  const [slot, setSlot] = useState(defaultSlot());
  const [leftovers, setLeftovers] = useState<any[]>([]);
  const [cookingId, setCookingId] = useState('');
  const [portion, setPortion] = useState('1');
  const [ingredientId, setIngredientId] = useState('');
  const [quantity, setQuantity] = useState('');
  const [unit, setUnit] = useState('g');
  const [query, setQuery] = useState('');
  const [foods, setFoods] = useState<any[]>([]);
  const [referenceId, setReferenceId] = useState('');
  const [grams, setGrams] = useState('');
  const [name, setName] = useState('');
  const [basis, setBasis] = useState<'g' | 'ml'>('g');
  const [amount, setAmount] = useState('');
  const [per100, setPer100] = useState<Record<string, string>>({});
  const [group, setGroup] = useState('');
  async function loadLeftovers() {
    const rows = await api('/meals/leftovers');
    setLeftovers(rows);
    setCookingId((current) =>
      rows.some((row: any) => row.cooking_id === current) ? current : rows[0]?.cooking_id || '',
    );
  }
  useEffect(() => {
    void perform(loadLeftovers);
  }, []);
  const ingredient = items.find((i) => i.id === ingredientId);
  function body() {
    if (source === 'cooking') return { type: source, cooking_id: cookingId, portion };
    if (source === 'inventory')
      return { type: source, ingredient_id: ingredientId, quantity, unit };
    if (source === 'food') return { type: source, reference_id: referenceId, grams };
    if (source === 'label')
      return {
        type: source,
        name,
        basis,
        amount,
        food_group: group || null,
        per_100: Object.fromEntries(Object.entries(per100).filter(([, value]) => value.trim())),
      };
    return { type: source, name };
  }
  const ready =
    source === 'cooking'
      ? !!cookingId && !!portion
      : source === 'inventory'
        ? !!ingredientId && !!quantity
        : source === 'food'
          ? !!referenceId && !!grams
          : source === 'label'
            ? !!name.trim() && !!amount && Object.values(per100).some((v) => v.trim())
            : !!name.trim();
  return (
    <section className="panel meal-log-form">
      <h2>记一餐</h2>
      <div className="workspace-tabs" role="tablist" aria-label="记录来源">
        {(Object.keys(SOURCES) as Source[]).map((id) => (
          <button
            key={id}
            role="tab"
            aria-selected={source === id}
            className={source === id ? 'active' : ''}
            onClick={() => setSource(id)}
          >
            {SOURCES[id]}
          </button>
        ))}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void perform(async () => {
            const meal = await mutation('/meals', {
              eaten_on: day,
              meal_slot: slot,
              source: body(),
            });
            setQuantity('');
            setGrams('');
            setAmount('');
            setName('');
            setPer100({});
            await onLogged(meal);
            await loadLeftovers();
          });
        }}
      >
        <label>
          餐次
          <select value={slot} onChange={(e) => setSlot(e.target.value)}>
            {Object.entries(SLOTS).map(([id, text]) => (
              <option key={id} value={id}>
                {text}
              </option>
            ))}
          </select>
        </label>
        {source === 'cooking' &&
          (leftovers.length === 0 ? (
            <p className="muted">
              近 3 天没有还没吃完的做饭记录。做完一道菜后，这里可以记下吃了几份。
            </p>
          ) : (
            <>
              <label>
                哪次做的饭
                <select value={cookingId} onChange={(e) => setCookingId(e.target.value)}>
                  {leftovers.map((row) => (
                    <option key={row.cooking_id} value={row.cooking_id}>
                      {row.title} · 做了 {row.servings} 份，还剩 {Number(row.remaining)} 份
                    </option>
                  ))}
                </select>
              </label>
              <label>
                我吃了几份
                <input
                  inputMode="decimal"
                  value={portion}
                  onChange={(e) => setPortion(e.target.value)}
                />
              </label>
            </>
          ))}
        {source === 'inventory' && (
          <>
            <label>
              食材
              <select
                value={ingredientId}
                onChange={(e) => {
                  setIngredientId(e.target.value);
                  const picked = items.find((i) => i.id === e.target.value);
                  setUnit(picked?.unit || 'g');
                }}
              >
                <option value="">选择库存里的食材</option>
                {items.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              数量
              <input
                inputMode="decimal"
                value={quantity}
                onChange={(e) => setQuantity(e.target.value)}
              />
            </label>
            <label>
              单位
              <select value={unit} onChange={(e) => setUnit(e.target.value)}>
                {(UNIT_CHOICES[ingredient?.unit || 'g'] || ['g']).map((u) => (
                  <option key={u} value={u}>
                    {units[u]}
                  </option>
                ))}
              </select>
            </label>
            <p className="footnote">按先到期先用从库存扣减；删除这条记录会把食材放回库存。</p>
          </>
        )}
        {source === 'food' && (
          <>
            <label>
              搜索参考食物
              <input
                value={query}
                placeholder="例如：牛奶、苹果、米饭"
                onChange={(e) => {
                  const q = e.target.value;
                  setQuery(q);
                  if (q.trim())
                    void api('/nutrition/foods?q=' + encodeURIComponent(q.trim()) + '&limit=8')
                      .then((result) => setFoods(result.items))
                      .catch(() => setFoods([]));
                  else setFoods([]);
                }}
              />
            </label>
            {foods.length > 0 && (
              <label>
                选择食物
                <select value={referenceId} onChange={(e) => setReferenceId(e.target.value)}>
                  <option value="">请选择</option>
                  {foods.map((food) => (
                    <option key={food.id} value={food.id}>
                      {food.name}
                      {food.aliases.length ? '（' + food.aliases.slice(0, 3).join('、') + '）' : ''}
                    </option>
                  ))}
                </select>
              </label>
            )}
            <label>
              吃了多少克（可食部分）
              <input inputMode="decimal" value={grams} onChange={(e) => setGrams(e.target.value)} />
            </label>
          </>
        )}
        {source === 'label' && (
          <>
            <label>
              名称
              <input value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              营养成分表按
              <select value={basis} onChange={(e) => setBasis(e.target.value as 'g' | 'ml')}>
                <option value="g">每 100 克</option>
                <option value="ml">每 100 毫升</option>
              </select>
            </label>
            {LABEL_FIELDS.map((key) => (
              <label key={key}>
                {label(key)}（{unitOf(key)}）
                <input
                  inputMode="decimal"
                  value={per100[key] || ''}
                  onChange={(e) => setPer100({ ...per100, [key]: e.target.value })}
                />
              </label>
            ))}
            <label>
              吃了多少{basis === 'g' ? '克' : '毫升'}
              <input
                inputMode="decimal"
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
            </label>
            <label>
              食物类别（可不填）
              <select value={group} onChange={(e) => setGroup(e.target.value)}>
                <option value="">不填</option>
                {Object.entries(FOOD_GROUPS).map(([id, text]) => (
                  <option key={id} value={id}>
                    {text}
                  </option>
                ))}
              </select>
            </label>
            <p className="footnote">能量请填千卡；包装上只有千焦时，除以 4.184。</p>
          </>
        )}
        {source === 'note' && (
          <>
            <label>
              吃了什么
              <input
                value={name}
                placeholder="例如：公司食堂午饭"
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <p className="footnote">只记名称不算营养，这一天会显示「数据不足」。</p>
          </>
        )}
        <div className="row">
          <button disabled={busy || !ready}>记下这一餐</button>
        </div>
      </form>
    </section>
  );
}
