import { useRef, useState } from 'react';
import {
  COOKING_METHODS,
  MAX_METHODS,
  methodName,
  methodsFromStored,
  toggleMethod,
  methodText,
} from './cookingMethods';
import { units, type Api, type Ingredient, type Perform, type Recipe } from './kitchen';

export default function RecipeEditor({
  items,
  api,
  perform,
  busy,
  refresh,
  initial,
  onClose,
}: {
  initial: Recipe | null;
  onClose: () => void;
  items: Ingredient[];
  api: Api;
  perform: Perform;
  busy: boolean;
  refresh: () => Promise<void>;
}) {
  const [lines, setLines] = useState(
    initial
      ? initial.ingredients.map((i) => ({
          ingredient_id: i.ingredient_id,
          quantity: i.quantity,
          optional: !!i.optional,
        }))
      : [{ ingredient_id: '', quantity: '', optional: false }],
  );
  const [methods, setMethods] = useState<string[]>(methodsFromStored(initial?.cooking_methods));
  const editKeys = useRef(new Map<string, string>());
  return (
    <details className="panel recipe-editor" id="recipe-editor" open={initial ? true : undefined}>
      <summary>{initial ? '编辑「' + initial.name + '」' : '添加自己的菜谱'}</summary>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const f = new FormData(form);
          void perform(async () => {
            const body = {
              ...(initial ? { expected_version: initial.version } : {}),
              name: f.get('name'),
              servings: Number(f.get('servings')),
              minutes: Number(f.get('minutes')),
              equipment: String(f.get('equipment'))
                .split(/[,，]/)
                .map((x) => x.trim())
                .filter(Boolean),
              source: f.get('source'),
              steps: String(f.get('steps'))
                .split('\n')
                .map((x) => x.trim())
                .filter(Boolean),
              cooking_methods: methods,
              ingredients: lines.map((line) => ({
                ...line,
                unit: items.find((i) => i.id === line.ingredient_id)?.unit,
              })),
            };
            const signature = JSON.stringify(body);
            let key = editKeys.current.get(signature);
            if (!key) {
              key = crypto.randomUUID();
              editKeys.current.set(signature, key);
            }
            await api(
              initial ? '/recipes/' + initial.id : '/recipes',
              initial ? 'PUT' : 'POST',
              body,
              key,
            );
            editKeys.current.delete(signature);
            onClose();
            form.reset();
            setLines([{ ingredient_id: '', quantity: '', optional: false }]);
            setMethods([]);
            await refresh();
          });
        }}
      >
        <label>
          菜谱名称
          <input name="name" required maxLength={100} defaultValue={initial?.name} />
        </label>
        <div className="row">
          <label>
            人数
            <input
              name="servings"
              type="number"
              min="1"
              max="10"
              defaultValue={initial?.servings || 1}
              required
            />
          </label>
          <label>
            用时（分钟）
            <input
              name="minutes"
              type="number"
              min="1"
              max="480"
              defaultValue={initial?.minutes || 20}
              required
            />
          </label>
        </div>
        <label>
          厨具（逗号分隔）
          <input
            name="equipment"
            defaultValue={initial?.equipment.join(',')}
            required
            placeholder="电饭锅,炒锅"
          />
        </label>
        <label>
          来源
          <input
            name="source"
            required
            defaultValue={initial?.source || '个人食谱'}
            maxLength={500}
          />
        </label>
        <label>
          做法（每行一步）
          <textarea name="steps" defaultValue={initial?.steps.join('\n')} required rows={4} />
        </label>
        <div className="method-picker">
          <span>烹饪方式（最多 {MAX_METHODS} 个，用于以后筛选）</span>
          <div className="method-options">
            {COOKING_METHODS.map((m) => (
              <label key={m}>
                <input
                  type="checkbox"
                  checked={methods.includes(m)}
                  disabled={!methods.includes(m) && methods.length >= MAX_METHODS}
                  onChange={() => setMethods((old) => toggleMethod(old, m))}
                />
                {methodName(m)}
              </label>
            ))}
          </div>
          {methods.length > 0 && <small>已选：{methodText(methods)}</small>}
        </div>
        <p>
          用量以以上人数为准，勾选可选配料后，默认不使用；明确选用时才计入需求与扣减。至少保留一种必需食材。
        </p>
        {lines.map((line, n) => (
          <div className="row" key={n}>
            <label>
              食材
              <select
                required
                value={line.ingredient_id}
                onChange={(e) =>
                  setLines(
                    lines.map((v, i) => (i === n ? { ...v, ingredient_id: e.target.value } : v)),
                  )
                }
              >
                <option value="">请选择</option>
                {items.map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.name}（{units[i.unit]}）
                  </option>
                ))}
              </select>
            </label>
            <label>
              数量
              <input
                required
                type="number"
                min="0.001"
                step="0.001"
                value={line.quantity}
                onChange={(e) =>
                  setLines(lines.map((v, i) => (i === n ? { ...v, quantity: e.target.value } : v)))
                }
              />
            </label>
            <label>
              可选配料
              <input
                type="checkbox"
                checked={line.optional}
                onChange={(e) =>
                  setLines(
                    lines.map((v, i) => (i === n ? { ...v, optional: e.target.checked } : v)),
                  )
                }
              />
            </label>
            <button
              type="button"
              className="secondary"
              disabled={lines.length === 1}
              onClick={() => setLines(lines.filter((_, i) => i !== n))}
            >
              移除
            </button>
          </div>
        ))}
        <div className="row">
          <button
            className="secondary"
            type="button"
            disabled={lines.length >= 40}
            onClick={() =>
              setLines([...lines, { ingredient_id: '', quantity: '', optional: false }])
            }
          >
            增加食材
          </button>
          <button disabled={busy || !items.length}>保存菜谱</button>
          {initial && (
            <button type="button" className="secondary" disabled={busy} onClick={onClose}>
              取消编辑
            </button>
          )}
        </div>
      </form>
    </details>
  );
}
