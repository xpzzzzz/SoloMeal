import { useState } from 'react';
import type { Api } from './kitchen';

const methodLabels: Record<string, string> = {
  stir_fry: '炒',
  steam: '蒸',
  boil: '煮',
  stew: '炖',
  bake: '烤',
  pan_fry: '煎',
  cold: '凉拌',
};
const kinds: Record<string, string> = {
  ingredient: '食材',
  cooking_method: '烹饪方式',
  time: '用时',
};

// A lasting taste the assistant heard in the conversation; it is kept only once the person agrees.
export function MemorySuggestion({
  suggestion: p,
  saved,
  busy,
  onSave,
}: {
  suggestion: any;
  saved: boolean;
  busy: boolean;
  onSave: () => void;
}) {
  return (
    <section className="chat-card">
      <h3>保存这条长期偏好？</h3>
      <p>
        {kinds[p.category]}：
        {p.category === 'cooking_method' ? methodLabels[p.target] || p.target : p.target}
        {p.category === 'time' ? ' 分钟内' : ''} · {p.polarity === 1 ? '倾向' : '少推荐'}
      </p>
      {saved ? (
        <p role="status">已确认保存这条长期偏好。</p>
      ) : (
        <button disabled={busy} onClick={onSave}>
          确认保存偏好
        </button>
      )}
    </section>
  );
}

export function MemoryManager({ api, onChanged }: { api: Api; onChanged: () => void }) {
  const [items, setItems] = useState<any[] | null>(null),
    [busy, setBusy] = useState(false),
    [notice, setNotice] = useState('');
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setNotice('');
    try {
      await action();
    } catch {
      onChanged();
      setItems(null);
      setNotice('记忆服务不可用或结果未确认，请重新读取后再操作。');
    } finally {
      setBusy(false);
    }
  }
  async function load() {
    setItems(await api('/me/memories'));
  }
  function edit(id: string, changes: object) {
    setItems((rows) => rows?.map((row) => (row.id === id ? { ...row, ...changes } : row)) || null);
  }
  return (
    <details className="remembered">
      <summary>记住的口味</summary>
      <p>只影响推荐的先后，忌口照旧。</p>
      <button type="button" className="secondary" disabled={busy} onClick={() => void run(load)}>
        读取记忆
      </button>
      {items?.length === 0 && <p>暂无可管理的记忆。</p>}
      {items?.map((item) => (
        <div key={item.id}>
          <label>
            类别
            <select
              value={item.category}
              disabled={busy}
              onChange={(e) => edit(item.id, { category: e.target.value, target: '', polarity: 1 })}
            >
              <option value="ingredient">食材</option>
              <option value="cooking_method">烹饪方式</option>
              <option value="time">用时（分钟内）</option>
            </select>
          </label>
          <label>
            对象
            {item.category === 'cooking_method' ? (
              <select
                value={item.target}
                disabled={busy}
                onChange={(e) => edit(item.id, { target: e.target.value })}
              >
                <option value="">请选择</option>
                {Object.entries(methodLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            ) : (
              <input
                value={item.target}
                maxLength={80}
                disabled={busy}
                onChange={(e) => edit(item.id, { target: e.target.value })}
              />
            )}
          </label>
          <label>
            倾向
            <select
              value={item.polarity}
              disabled={busy || item.category === 'time'}
              onChange={(e) => edit(item.id, { polarity: Number(e.target.value) })}
            >
              <option value={1}>偏好</option>
              <option value={-1}>少推荐</option>
            </select>
          </label>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await api('/me/memories/' + encodeURIComponent(item.id), 'PUT', {
                  category: item.category,
                  target: item.target,
                  polarity: item.polarity,
                });
                onChanged();
                await load();
                setNotice('已更新记忆。');
              })
            }
          >
            保存修改
          </button>
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() =>
              void run(async () => {
                await api('/me/memories/' + encodeURIComponent(item.id), 'DELETE');
                onChanged();
                await load();
                setNotice('已删除记忆。');
              })
            }
          >
            删除
          </button>
        </div>
      ))}
      {notice && <p role="status">{notice}</p>}
    </details>
  );
}
