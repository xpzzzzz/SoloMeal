import InventoryEditor from './InventoryEditor';
import { units, type Api, type Batch, type Cook, type Ingredient, type Perform } from './kitchen';
import { Icon, openSection } from './ui';
import { locationFor } from './inventoryText';

// 食材库存: batch overview, search, manual stock-in and the batch editor.
export default function InventoryPage({
  items,
  batches,
  meals,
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
  meals: Cook[];
  query: string;
  onQuery: (query: string) => void;
  busy: boolean;
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  refresh: () => Promise<void>;
  onReceipts: () => void;
}) {
  const count = batches.filter(
    (b) => Number(b.quantity) > 0 && b.expiry_status !== 'expired',
  ).length;
  const expiring = batches.filter(
    (b) => Number(b.quantity) > 0 && b.expiry_status === 'expiring_soon',
  ).length;
  const shownBatches = batches.filter((b) => b.name.includes(query.trim()));
  return (
    <>
      <div className="page-toolbar">
        <p className="muted">先用已有的，再买需要的。</p>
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
      <div className="stats">
        <section>
          <span>可用库存批次</span>
          <strong>
            {count}
            <small>批</small>
          </strong>
        </section>
        <section>
          <span>三天内到期</span>
          <strong>
            {expiring}
            <small>批</small>
          </strong>
        </section>
        <section>
          <span>已记录的餐食</span>
          <strong>
            {meals.filter((h) => h.status === 'completed').length}
            <small>餐</small>
          </strong>
        </section>
      </div>
      <label className="search-field">
        搜索食材
        <input
          type="search"
          placeholder="找找冰箱里有什么…"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
        />
      </label>
      <section className="panel">
        <div className="panel-heading">
          <h2>冰箱与储物架</h2>
          <span className="muted">按批次管理</span>
        </div>
        {shownBatches.length === 0 ? (
          <div className="empty">
            <h3>暂无未归档的库存批次</h3>
            <p>可以录入新批次，或在上方查看并恢复已归档批次。</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>食材</th>
                  <th>剩余</th>
                  <th>日期</th>
                  <th>状态</th>
                </tr>
              </thead>
              <tbody>
                {shownBatches.map((b) => (
                  <tr key={b.id}>
                    <td>
                      <b>{b.name}</b>
                      <small>{b.location}</small>
                    </td>
                    <td>
                      {Number(b.quantity)} {units[b.unit]}
                    </td>
                    <td>{b.expires_on || '未填写'}</td>
                    <td>
                      <span className={'tag ' + b.expiry_status}>
                        {
                          (
                            {
                              expired: '已到期',
                              expiring_soon: '临期',
                              fresh: '日期充足',
                              unknown: '日期未知',
                            } as Record<string, string>
                          )[b.expiry_status]
                        }
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="footnote">日期用于提醒；已到期批次保留记录，不参与做饭扣减。</p>
      </section>
      <details className="panel entry-panel" id="inventory-entry">
        <summary>手动添加库存</summary>
        <p className="muted">选择食材，记下数量和存放位置。新食材可以先添加种类。</p>
        <div className="entry-grid">
          <section className="panel">
            <h2>添加食材种类</h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                const form = e.currentTarget;
                const f = new FormData(form);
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
            <form
              onSubmit={(e) => {
                e.preventDefault();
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
                    // Start on where this ingredient usually goes; the person can still change it.
                    const item = items.find((i) => i.id === e.target.value);
                    const place = e.currentTarget.form?.elements.namedItem('location');
                    if (item && place instanceof HTMLSelectElement)
                      place.value = locationFor(item, batches);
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
