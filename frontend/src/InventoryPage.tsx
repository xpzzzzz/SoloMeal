import { useRef, useState } from 'react';
import InventoryEditor from './InventoryEditor';
import { units, type Api, type Batch, type Ingredient, type Perform } from './kitchen';
import { FoodBadge, Icon, openSection } from './ui';
import { locationFor, placeText, stockTag } from './inventoryText';

// 食材库存: batch overview, search, manual stock-in and the batch editor.
export default function InventoryPage({
  items,
  batches,
  query,
  onQuery,
  busy,
  api,
  mutation,
  perform,
  refresh,
  onReceipts,
}: {
  items: Ingredient[];
  batches: Batch[];
  query: string;
  onQuery: (query: string) => void;
  busy: boolean;
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  refresh: () => Promise<void>;
  onReceipts: () => void;
}) {
  // A used-up batch leaves the shelf. It stays in the editor below, to put right a wrong amount.
  const shownBatches = batches.filter(
    (b) => Number(b.quantity) > 0 && b.name.includes(query.trim()),
  );
  const entry = useRef<HTMLFormElement>(null);
  const [known, setKnown] = useState('');
  // Start on where this ingredient usually goes; the person can still change it.
  function suggestPlace(item: Ingredient) {
    const place = entry.current?.elements.namedItem('location');
    if (place instanceof HTMLSelectElement) place.value = locationFor(item, batches);
  }
  // A kitchen starts with the foods of its recipes, so the one being added is often there already.
  function pickKnown(item: Ingredient) {
    const fields = entry.current?.elements;
    const food = fields?.namedItem('ingredient');
    if (food instanceof HTMLSelectElement) food.value = item.id;
    suggestPlace(item);
    setKnown(`「${item.name}」已经有了，直接填数量就行。`);
    const quantity = fields?.namedItem('quantity');
    if (quantity instanceof HTMLInputElement) quantity.focus();
  }
  return (
    <>
      <div className="page-toolbar">
        <div className="row">
          <button onClick={() => openSection('inventory-entry')}>
            <Icon name="plus" />
            添加库存
          </button>
          <button className="secondary" onClick={onReceipts}>
            <Icon name="receipt" />
            小票录入
          </button>
        </div>
      </div>
      <label className="search-field">
        <span className="sr-only">搜索食材</span>
        <input
          type="search"
          placeholder="搜索食材"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
        />
      </label>
      <section className="panel">
        <div className="panel-heading">
          <h2>冰箱与储物架</h2>
        </div>
        {shownBatches.length === 0 ? (
          <div className="empty">
            <h3>{query.trim() ? '没有找到这样的食材' : '冰箱里还没有食材'}</h3>
          </div>
        ) : (
          <ul className="stock-grid">
            {shownBatches.map((b) => {
              const tag = stockTag(b);
              return (
                <li className={'stock-tile ' + b.expiry_status} key={b.id}>
                  <FoodBadge name={b.name} />
                  <div>
                    <b>{b.name}</b>
                    <span>
                      {Number(b.quantity)} {units[b.unit]}
                    </span>
                    <small>{placeText(b.location)}</small>
                  </div>
                  {tag && <span className={'tag ' + b.expiry_status}>{tag}</span>}
                </li>
              );
            })}
          </ul>
        )}
      </section>
      <details className="panel entry-panel" id="inventory-entry">
        <summary>手动添加库存</summary>
        <div className="entry-grid">
          <section className="panel">
            <h2>添加食材种类</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const f = new FormData(form);
                const name = String(f.get('name')).trim().toLowerCase();
                const item = items.find((i) => i.name === name);
                if (item) {
                  form.reset();
                  pickKnown(item);
                  return;
                }
                void perform(async () => {
                  await api('/ingredients', 'POST', {
                    name: f.get('name'),
                    unit: f.get('unit'),
                  });
                  form.reset();
                  await refresh();
                });
              }}
            >
              <label>
                食材名称
                <input name="name" required maxLength={80} placeholder="例如：鸡蛋、番茄" />
              </label>
              <label>
                计量单位
                <select name="unit">
                  <option value="g">克</option>
                  <option value="ml">毫升</option>
                  <option value="piece">个</option>
                </select>
              </label>
              <button disabled={busy}>添加种类</button>
            </form>
          </section>
          <section className="panel">
            <h2>记一笔入库</h2>
            {known && <p role="status">{known}</p>}
            <form
              ref={entry}
              onSubmit={(e) => {
                e.preventDefault();
                setKnown('');
                const form = e.currentTarget;
                const f = new FormData(form);
                const selected = items.find((i) => i.id === f.get('ingredient'));
                void perform(async () => {
                  await mutation('/inventory', {
                    ingredient_id: selected?.id,
                    quantity: f.get('quantity'),
                    unit: selected?.unit,
                    expires_on: f.get('expires') || null,
                    expiry_source: f.get('expires') ? 'user' : 'unknown',
                    location: f.get('location'),
                  });
                  form.reset();
                  await refresh();
                });
              }}
            >
              <label>
                食材
                <select
                  name="ingredient"
                  required
                  defaultValue=""
                  aria-label="入库食材"
                  onChange={(e) => {
                    setKnown('');
                    const item = items.find((i) => i.id === e.target.value);
                    if (item) suggestPlace(item);
                  }}
                >
                  <option value="" disabled>
                    选择已添加的食材
                  </option>
                  {items.map((i) => (
                    <option value={i.id} key={i.id}>
                      {i.name}（{units[i.unit]}）
                    </option>
                  ))}
                </select>
              </label>
              <label>
                数量
                <input name="quantity" type="number" min="0.001" step="0.001" required />
              </label>
              <div className="row">
                <label>
                  到期日期
                  <input name="expires" type="date" />
                </label>
                <label>
                  存放位置
                  <select name="location">
                    <option>冷藏</option>
                    <option>冷冻</option>
                    <option>常温</option>
                  </select>
                </label>
              </div>
              <button disabled={busy || !items.length}>确认入库</button>
            </form>
          </section>
        </div>
      </details>
      <InventoryEditor items={items} batches={batches} api={api} refresh={refresh} />
    </>
  );
}
