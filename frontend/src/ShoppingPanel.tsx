import React, { useEffect, useRef, useState } from 'react';
import { SessionChangedError } from './session';
import { placeText } from './inventoryText';

type Api = (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
type Ingredient = { id: string; name: string; unit: string };
const units: Record<string, string> = { g: '克', kg: '千克', ml: '毫升', l: '升', piece: '个' };
// Lines arrive with the server's default place ("fridge"); show and save the form's own name.
// The server sends three decimals ("100.000"); a person reads "100", as on the inventory page.
const plain = (quantity: unknown) =>
  typeof quantity === 'string' && /^\d+\.\d+$/.test(quantity)
    ? quantity.replace(/0+$/, '').replace(/\.$/, '')
    : quantity;
const readable = (items: any[]) =>
  items.map((item) => ({
    ...item,
    quantity: plain(item.quantity),
    location: placeText(item.location || ''),
  }));

export default function ShoppingPanel({
  api,
  items,
  onChanged,
  refreshSignal,
  focusId,
}: {
  refreshSignal: number;
  focusId?: string;
  api: Api;
  items: Ingredient[];
  onChanged: () => Promise<void>;
}) {
  const [quotes, setQuotes] = useState<any[]>([]),
    [lists, setLists] = useState<any[]>([]);
  const [busy, setBusy] = useState(false),
    [notice, setNotice] = useState('');
  const [selected, setSelected] = useState('');
  const alive = useRef(true);
  const keys = useRef(new Map<string, string>());
  async function load() {
    const [q, s] = await Promise.all([api('/quotes'), api('/shopping')]);
    if (alive.current) {
      setQuotes(q);
      setLists(s);
    }
  }
  async function run(action: () => Promise<any>) {
    setBusy(true);
    setNotice('');
    try {
      return await action();
    } catch (e) {
      if (alive.current && !(e instanceof SessionChangedError))
        setNotice(e instanceof Error ? e.message : '请求失败，请重试');
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  async function write(path: string, body: unknown) {
    const sig = JSON.stringify([path, body]);
    let key = keys.current.get(sig);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(sig, key);
    }
    const result = await api(path, 'POST', body, key);
    keys.current.delete(sig);
    return result;
  }
  useEffect(() => {
    alive.current = true;
    void run(load);
    return () => {
      alive.current = false;
    };
  }, [refreshSignal]);
  useEffect(() => {
    if (focusId && lists.some((list) => list.id === focusId))
      document.getElementById('shopping-' + focusId)?.scrollIntoView({ block: 'center' });
  }, [focusId, lists]);
  const quote = quotes.find((q) => q.ingredient_id === selected);
  return (
    <div className="shopping-workspace">
      <p role="status">{notice}</p>
      <button className="secondary" disabled={busy} onClick={() => void run(load)}>
        刷新报价与采购
      </button>
      <section className="panel">
        <h2>采购草稿与记录</h2>
        {!lists.length && <p className="muted">还没有要买的东西。</p>}
        {lists.map((list) => (
          <PurchaseEditor
            key={list.id}
            list={list}
            busy={busy}
            onCheck={(ids) =>
              run(async () => {
                const saved = await write('/shopping/' + list.id + '/check', {
                  expected_version: list.version,
                  checked_ingredient_ids: ids,
                });
                if (alive.current)
                  setLists((rows) => rows.map((r) => (r.id === saved.id ? saved : r)));
              })
            }
            onSave={(lines) =>
              run(async () => {
                const saved = await write('/shopping/' + list.id + '/edit', {
                  expected_version: list.version,
                  items: lines,
                });
                if (alive.current)
                  setLists((rows) => rows.map((r) => (r.id === saved.id ? saved : r)));
                setNotice('草稿已保存，尚未入库。');
                return saved;
              })
            }
            onAction={(action) =>
              run(async () => {
                await write('/shopping/' + list.id + '/' + action, {
                  expected_version: list.version,
                });
                await load();
                await onChanged();
                setNotice(
                  action === 'confirm'
                    ? '整单已入库。请到菜谱页按当前库存更新方案。'
                    : action === 'close'
                      ? '清单已关闭，没有增加库存。'
                      : '采购已取消。',
                );
              })
            }
          />
        ))}
      </section>
      <section className="panel quotes-panel">
        <details id="quote-settings">
          <summary>包装报价与预算参考</summary>
          <label>
            食材
            <select value={selected} onChange={(e) => setSelected(e.target.value)}>
              <option value="">请选择</option>
              {items.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}（{units[i.unit]}）
                </option>
              ))}
            </select>
          </label>
          {selected && (
            <form
              key={selected}
              onSubmit={(e) => {
                e.preventDefault();
                const f = new FormData(e.currentTarget);
                void run(async () => {
                  await write('/quotes', {
                    ingredient_id: selected,
                    expected_version: quote?.version || 0,
                    package_quantity: f.get('quantity'),
                    package_price: f.get('price'),
                    source: f.get('source'),
                    observed_on: f.get('date'),
                    currency: 'CNY',
                  });
                  await load();
                  setNotice('报价已保存，重新生成推荐即可使用。');
                });
              }}
            >
              <div className="row">
                <label>
                  每包装数量（{units[items.find((i) => i.id === selected)?.unit || '']}）
                  <input
                    name="quantity"
                    required
                    type="number"
                    min="0.001"
                    step="0.001"
                    defaultValue={quote?.package_quantity}
                  />
                </label>
                <label>
                  每包装价格（元）
                  <input
                    name="price"
                    required
                    type="number"
                    min="0"
                    step="0.01"
                    defaultValue={quote?.package_price}
                  />
                </label>
              </div>
              <label>
                报价来源
                <input
                  name="source"
                  required
                  maxLength={80}
                  defaultValue={quote?.source || '手动记录'}
                />
              </label>
              <label>
                观察日期
                <input name="date" required type="date" defaultValue={quote?.observed_on} />
              </label>
              <button disabled={busy}>保存报价</button>
            </form>
          )}
          {quotes.map((q) => (
            <p key={q.id}>
              {q.name} · {Number(q.package_quantity)} {units[q.unit]} / 包 · ¥{q.package_price} ·{' '}
              {q.source} · {q.observed_on} ·{' '}
              {q.price_status === 'stale' ? '报价已过期' : '估计价格'}
            </p>
          ))}
        </details>
      </section>
    </div>
  );
}

function PurchaseEditor({
  list,
  busy,
  onSave,
  onAction,
  onCheck,
}: {
  list: any;
  busy: boolean;
  onSave: (lines: any[]) => Promise<any>;
  onCheck: (ids: string[]) => Promise<any>;
  onAction: (action: string) => Promise<void>;
}) {
  const [lines, setLines] = useState<any[]>(readable(list.items));
  const [dirty, setDirty] = useState(false),
    [confirming, setConfirming] = useState(false);
  const combined = list.origin.kind === 'recipe_combination';
  useEffect(() => {
    if (!dirty) setLines(readable(list.items));
    setConfirming(false);
  }, [list.version]);
  const allChecked = lines.every((l) =>
    (list.checked_ingredient_ids || []).includes(l.ingredient_id),
  );
  function edit(index: number, field: string, value: string) {
    setDirty(true);
    setConfirming(false);
    setLines(lines.map((line, n) => (n === index ? { ...line, [field]: value } : line)));
  }
  return (
    <section
      id={'shopping-' + list.id}
      className="panel purchase-editor"
      data-version={list.version}
    >
      <h3>{list.origin.recipe_name}</h3>
      {(list.status !== 'draft' || list.origin.budget !== null) && (
        <p>
          {list.status === 'completed'
            ? '已购买入库'
            : list.status === 'closed'
              ? '已通过其他方式入库，清单已关闭'
              : list.status === 'cancelled'
                ? '已取消'
                : ''}
          {list.status !== 'draft' && list.origin.budget !== null && ' · '}
          {list.origin.budget !== null && '补购预算 ¥' + list.origin.budget}
        </p>
      )}
      <details>
        <summary>原方案缺料与估价</summary>
        {list.origin.shopping.map((i: any) => (
          <p key={i.ingredient_id}>
            {i.name} · 缺 {Number(i.missing_quantity)} {units[i.unit]} ·{' '}
            {i.estimated_cost === null ? '价格未知或过期' : '估计 ¥' + i.estimated_cost} ·{' '}
            {i.source || '无报价来源'} {i.observed_on || ''}
          </p>
        ))}
      </details>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void onSave(
            lines.map(({ name, ...line }) => ({
              ...line,
              expires_on: line.expires_on || null,
              expiry_source: line.expires_on ? line.expiry_source : 'unknown',
              actual_cost: line.actual_cost === '' ? null : line.actual_cost,
            })),
          ).then((saved) => {
            if (saved) {
              setLines(readable(saved.items));
              setDirty(false);
              setConfirming(false);
            }
          });
        }}
      >
        <fieldset disabled={busy || list.status !== 'draft'}>
          {lines.map((line, n) => (
            <div className="purchase-line" key={line.ingredient_id}>
              <h4>{line.name}</h4>
              {combined && (
                <label>
                  已买 · {line.name}
                  <input
                    type="checkbox"
                    disabled={dirty}
                    checked={(list.checked_ingredient_ids || []).includes(line.ingredient_id)}
                    onChange={(e) =>
                      void onCheck(
                        e.target.checked
                          ? [...list.checked_ingredient_ids, line.ingredient_id]
                          : list.checked_ingredient_ids.filter(
                              (id: string) => id !== line.ingredient_id,
                            ),
                      )
                    }
                  />
                </label>
              )}
              <div className="row">
                <label>
                  实际购买量（{units[line.unit]}）
                  <input
                    required
                    type="number"
                    min={line.unit === 'piece' ? '1' : '0.001'}
                    step={line.unit === 'piece' ? '1' : '0.001'}
                    value={line.quantity}
                    onChange={(e) => edit(n, 'quantity', e.target.value)}
                  />
                </label>
                <label>
                  本项实际总价（元，可留空）
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={line.actual_cost ?? ''}
                    onChange={(e) => edit(n, 'actual_cost', e.target.value)}
                  />
                </label>
              </div>
              <details className="purchase-more">
                <summary>存放和到期</summary>
                <div className="row">
                  <label>
                    存放位置
                    <input
                      required
                      maxLength={40}
                      value={line.location}
                      onChange={(e) => edit(n, 'location', e.target.value)}
                    />
                  </label>
                  <label>
                    到期日期
                    <input
                      type="date"
                      value={line.expires_on || ''}
                      onChange={(e) => {
                        setDirty(true);
                        setConfirming(false);
                        setLines(
                          lines.map((v, i) =>
                            i === n
                              ? {
                                  ...v,
                                  expires_on: e.target.value || null,
                                  expiry_source: e.target.value ? 'user' : 'unknown',
                                }
                              : v,
                          ),
                        );
                      }}
                    />
                  </label>
                  <label>
                    日期来源
                    <select
                      disabled={!line.expires_on}
                      value={line.expiry_source}
                      onChange={(e) => edit(n, 'expiry_source', e.target.value)}
                    >
                      <option value="unknown">未知</option>
                      <option value="user">用户填写</option>
                      <option value="package">包装标注</option>
                      <option value="estimate">估计</option>
                    </select>
                  </label>
                </div>
              </details>
              {list.status === 'draft' && (
                <button
                  type="button"
                  className="text-button"
                  disabled={lines.length === 1}
                  onClick={() => {
                    setDirty(true);
                    setConfirming(false);
                    setLines(lines.filter((_, i) => i !== n));
                  }}
                >
                  不购买此项
                </button>
              )}
            </div>
          ))}
        </fieldset>
        {list.status === 'draft' && (
          <div className="row">
            <button disabled={busy || !dirty}>保存采购修改</button>
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => void onAction('cancel')}
            >
              取消采购
            </button>
            {combined && (
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => {
                  if (window.confirm('确认已通过小票等其他方式入库？关闭清单不会增加库存。'))
                    void onAction('close');
                }}
              >
                已通过其他方式入库，关闭清单
              </button>
            )}
            <button
              type="button"
              disabled={busy || dirty || (combined && !allChecked)}
              onClick={() => setConfirming(true)}
            >
              核对并入库
            </button>
          </div>
        )}
      </form>
      {combined && list.status === 'draft' && (
        <p>全部勾选后才能入库。已经用小票入库的，关闭清单就行。</p>
      )}
      {dirty && <p>有未保存的修改，请先保存。</p>}
      {confirming && (
        <div role="group" aria-label="采购确认">
          <p>入库 {lines.length} 样食材？</p>
          <button disabled={busy} onClick={() => void onAction('confirm')}>
            确认已购买并整单入库
          </button>
          <button className="secondary" disabled={busy} onClick={() => setConfirming(false)}>
            返回核对
          </button>
        </div>
      )}
    </section>
  );
}
