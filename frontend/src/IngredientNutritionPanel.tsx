import { useEffect, useState } from 'react';
import type { Api, Perform } from './kitchen';
import { units } from './kitchen';
import { FOOD_GROUPS, label, settingStatusText, unitOf } from './nutritionText';

type Setting = {
  ingredient_id: string;
  name: string;
  unit: string;
  status: string;
  version: number;
  reference: { id: string; name: string; note: string } | null;
  per_100: Record<string, string>;
  basis: 'g' | 'ml';
  label: string | null;
  food_group: string | null;
  grams_per_piece: string | null;
  g_per_ml: string | null;
  edible_fraction: string | null;
  overrides: Record<string, string | null>;
};
const CUSTOM_FIELDS = [
  'energy_kcal',
  'protein_g',
  'fat_g',
  'carbohydrate_g',
  'fiber_g',
  'sugars_g',
  'sodium_mg',
];

function Editor({
  api,
  mutation,
  perform,
  busy,
  setting,
  onSaved,
  onCancel,
}: {
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  busy: boolean;
  setting: Setting;
  onSaved: (next: Setting) => void;
  onCancel: () => void;
}) {
  const [mode, setMode] = useState(
    setting.status === 'custom' ? 'custom' : setting.status === 'skip' ? 'skip' : 'reference',
  );
  const [query, setQuery] = useState('');
  const [foods, setFoods] = useState<any[]>(setting.reference ? [setting.reference] : []);
  const [referenceId, setReferenceId] = useState(setting.reference?.id || '');
  const [piece, setPiece] = useState(setting.overrides.grams_per_piece || '');
  const [density, setDensity] = useState(setting.overrides.g_per_ml || '');
  const [edible, setEdible] = useState(setting.overrides.edible_fraction || '');
  const [basis, setBasis] = useState<'g' | 'ml'>(setting.basis);
  const [per100, setPer100] = useState<Record<string, string>>(
    setting.status === 'custom' ? setting.per_100 : {},
  );
  const [note, setNote] = useState(setting.label || '');
  const [group, setGroup] = useState(setting.overrides.food_group || '');
  const blank = (value: string) => (value.trim() ? value.trim() : null);
  function payload() {
    const shared = {
      food_group: group || null,
      grams_per_piece: setting.unit === 'piece' ? blank(piece) : null,
      g_per_ml: blank(density),
      edible_fraction: mode === 'reference' ? blank(edible) : null,
      expected_version: setting.version,
    };
    if (mode === 'reference') return { mode, reference_id: referenceId, ...shared };
    if (mode === 'custom')
      return {
        mode,
        basis,
        label: blank(note),
        per_100: Object.fromEntries(Object.entries(per100).filter(([, value]) => value.trim())),
        ...shared,
      };
    return { mode, ...shared, g_per_ml: null, grams_per_piece: null };
  }
  return (
    <form
      className="nutrition-editor"
      onSubmit={(e) => {
        e.preventDefault();
        void perform(async () => {
          onSaved(
            await mutation(
              '/ingredients/' + setting.ingredient_id + '/nutrition',
              payload(),
              'PUT',
            ),
          );
        });
      }}
    >
      <fieldset>
        <legend>{setting.name} 的营养数据</legend>
        {(
          [
            ['reference', '用参考食物'],
            ['custom', '按包装营养成分表填写'],
            ['skip', '不计营养（例如水）'],
          ] as [string, string][]
        ).map(([id, text]) => (
          <label className="check-label" key={id}>
            <input
              type="radio"
              name={'mode-' + setting.ingredient_id}
              checked={mode === id}
              onChange={() => setMode(id)}
            />
            {text}
          </label>
        ))}
      </fieldset>
      {mode === 'reference' && (
        <>
          <label>
            搜索参考食物
            <input
              value={query}
              placeholder="例如：西红柿"
              onChange={(e) => {
                const q = e.target.value;
                setQuery(q);
                if (q.trim())
                  void api('/nutrition/foods?q=' + encodeURIComponent(q.trim()) + '&limit=8')
                    .then((result) => setFoods(result.items))
                    .catch(() => setFoods([]));
              }}
            />
          </label>
          <label>
            参考食物
            <select value={referenceId} onChange={(e) => setReferenceId(e.target.value)}>
              <option value="">请选择</option>
              {foods.map((food) => (
                <option key={food.id} value={food.id}>
                  {food.name}
                  {food.note ? '（' + food.note + '）' : ''}
                </option>
              ))}
            </select>
          </label>
          <label>
            可食部比例（0–1，留空用参考值）
            <input inputMode="decimal" value={edible} onChange={(e) => setEdible(e.target.value)} />
          </label>
        </>
      )}
      {mode === 'custom' && (
        <>
          <label>
            营养成分表按
            <select value={basis} onChange={(e) => setBasis(e.target.value as 'g' | 'ml')}>
              <option value="g">每 100 克</option>
              <option value="ml">每 100 毫升</option>
            </select>
          </label>
          {CUSTOM_FIELDS.map((key) => (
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
            备注（可不填）
            <input value={note} onChange={(e) => setNote(e.target.value)} />
          </label>
        </>
      )}
      {mode !== 'skip' && (
        <>
          {setting.unit === 'piece' && (
            <label>
              每个多少克（可食部分
              {setting.grams_per_piece ? '，参考值 ' + setting.grams_per_piece : ''}）
              <input inputMode="decimal" value={piece} onChange={(e) => setPiece(e.target.value)} />
            </label>
          )}
          {(setting.unit === 'ml' || basis === 'ml') && (
            <label>
              每毫升多少克{setting.g_per_ml ? '（参考值 ' + setting.g_per_ml + '）' : ''}
              <input
                inputMode="decimal"
                value={density}
                onChange={(e) => setDensity(e.target.value)}
              />
            </label>
          )}
          <label>
            食物类别
            <select value={group} onChange={(e) => setGroup(e.target.value)}>
              <option value="">{mode === 'reference' ? '用参考食物的类别' : '不填'}</option>
              {Object.entries(FOOD_GROUPS).map(([id, text]) => (
                <option key={id} value={id}>
                  {text}
                </option>
              ))}
            </select>
          </label>
        </>
      )}
      <div className="row">
        <button disabled={busy || (mode === 'reference' && !referenceId)}>保存</button>
        <button type="button" className="secondary" onClick={onCancel}>
          取消
        </button>
      </div>
    </form>
  );
}

// 食材营养数据: what each ingredient is matched to, and the place to fix a gap.
export default function IngredientNutritionPanel({
  api,
  mutation,
  perform,
  busy,
  focusId,
  onChanged,
}: {
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  busy: boolean;
  focusId: string;
  onChanged: () => Promise<void>;
}) {
  const [rows, setRows] = useState<Setting[]>([]);
  const [onlyGaps, setOnlyGaps] = useState(true);
  const [editing, setEditing] = useState('');
  const [open, setOpen] = useState(false);
  useEffect(() => {
    void perform(async () => setRows(await api('/nutrition/ingredients')));
  }, []);
  useEffect(() => {
    if (focusId) {
      setOnlyGaps(false);
      setEditing(focusId);
      setOpen(true);
    }
  }, [focusId]);
  const shown = rows.filter(
    (row) => !onlyGaps || row.status === 'unmatched' || row.ingredient_id === editing,
  );
  const gaps = rows.filter((row) => row.status === 'unmatched').length;
  return (
    <details
      className="panel ingredient-nutrition"
      open={open}
      onToggle={(e) => setOpen((e.currentTarget as HTMLDetailsElement).open)}
    >
      <summary>
        食材营养数据
        {gaps > 0 && <span className="muted"> · {gaps} 种缺数据</span>}
      </summary>
      <label className="check-label">
        <input type="checkbox" checked={onlyGaps} onChange={(e) => setOnlyGaps(e.target.checked)} />
        只看未匹配的食材
      </label>
      {shown.length === 0 ? (
        <p className="muted">{onlyGaps ? '所有食材都有营养数据了。' : '还没有食材。'}</p>
      ) : (
        <ul className="nutrition-list">
          {shown.map((row) => (
            <li key={row.ingredient_id}>
              <div className="row">
                <span>
                  <strong>{row.name}</strong>（{units[row.unit] || row.unit}）·{' '}
                  {settingStatusText(row.status)}
                  {row.reference ? ' · ' + row.reference.name : ''}
                  {row.status === 'custom' && row.label ? ' · ' + row.label : ''}
                </span>
                {editing !== row.ingredient_id && (
                  <button className="secondary" onClick={() => setEditing(row.ingredient_id)}>
                    {row.status === 'unmatched' ? '补数据' : '修改'}
                  </button>
                )}
              </div>
              {editing === row.ingredient_id && (
                <Editor
                  api={api}
                  mutation={mutation}
                  perform={perform}
                  busy={busy}
                  setting={row}
                  onCancel={() => setEditing('')}
                  onSaved={(next) => {
                    setRows((all) =>
                      all.map((r) => (r.ingredient_id === next.ingredient_id ? next : r)),
                    );
                    setEditing('');
                    void onChanged();
                  }}
                />
              )}
            </li>
          ))}
        </ul>
      )}
    </details>
  );
}
