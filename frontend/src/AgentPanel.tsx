import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from './ui';
import AgentDishes from './AgentDishes';
import ScheduleDraft from './ScheduleDraft';
import { displayMessages } from './agentMessages';
import { confirmLines } from './confirmText';
import { errorText } from './errorText';
import { mealPreviewText } from './nutritionText';
import { runDraft } from './scheduleText';
import { watchRun, type ConnectionState } from './sse';
type API = (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
const methodLabels: Record<string, string> = {
  stir_fry: '炒',
  steam: '蒸',
  boil: '煮',
  stew: '炖',
  bake: '烤',
  pan_fry: '煎',
  cold: '凉拌',
};
const status: Record<string, string> = {
  ready: '可继续',
  running: '运行中',
  failed: '运行失败',
  awaiting_confirmation: '等待确认',
  approved: '操作已确认',
  completed: '已完成',
  cancelled: '已取消',
};
export default function AgentPanel({
  api,
  token,
  onChanged,
  onCook,
  onAdd,
  onSchedule,
  hideEnergy = false,
}: {
  api: API;
  token: string;
  onChanged: () => Promise<void>;
  onCook: (candidate: any) => void;
  onAdd: (candidate: any) => void;
  // Opens the page that shows the arranged meals.
  onSchedule: () => void;
  hideEnergy?: boolean;
}) {
  const [sessions, setSessions] = useState<any[]>([]);
  const [runs, setRuns] = useState<any[]>([]),
    [run, setRun] = useState<any>(null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [message, setMessage] = useState('');
  const [savedMemories, setSavedMemories] = useState<Record<string, boolean>>({});
  const [connection, setConnection] = useState<ConnectionState>('connecting'),
    [connectionAttempt, setConnectionAttempt] = useState(0);
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const cursors = useRef(new Map<string, string>());
  const terminal = run && ['completed', 'approved', 'cancelled', 'failed'].includes(run.status);
  function updateRun(next: any) {
    if (!active.current) return;
    setRun((previous: any) =>
      previous?.id === next.id && previous.event_seq > next.event_seq ? previous : next,
    );
  }
  useEffect(() => {
    if (!run || terminal) return;
    const controller = new AbortController();
    const id = run.id;
    void watchRun(
      id,
      token,
      cursors.current,
      controller.signal,
      async () => {
        const current = await api('/agent/runs/' + id);
        if (!controller.signal.aborted) {
          updateRun(current);
          if (current.status === 'approved') await onChanged();
        }
      },
      (state) => {
        if (!controller.signal.aborted) setConnection(state);
      },
    ).catch((e) => {
      if (controller.signal.aborted) return;
      setConnection('stopped');
      setError(e instanceof Error ? e.message : '进度连接中断，请从运行记录恢复');
    });
    return () => controller.abort();
  }, [run?.id, terminal, token, connectionAttempt]);
  // A failed sync still restarts the progress watch, otherwise a run can sit on a stopped stream until the next focus.
  useEffect(() => {
    let active = true;
    async function sync() {
      try {
        const [r, s, current] = await Promise.all([
          api('/agent/runs'),
          api('/agent/sessions'),
          run ? api('/agent/runs/' + run.id) : Promise.resolve(null),
        ]);
        if (!active) return;
        setRuns(r);
        setSessions(s);
        if (current) updateRun(current);
      } catch (e) {
        if (active) setError(e instanceof Error ? e.message : '同步失败，请重试');
      } finally {
        if (active) setConnectionAttempt((n) => n + 1);
      }
    }
    const visible = () => {
      if (document.visibilityState === 'visible') void sync();
    };
    window.addEventListener('focus', visible);
    window.addEventListener('online', visible);
    document.addEventListener('visibilitychange', visible);
    return () => {
      active = false;
      window.removeEventListener('focus', visible);
      window.removeEventListener('online', visible);
      document.removeEventListener('visibilitychange', visible);
    };
  }, [run?.id, token]);
  const keys = useRef(new Map<string, string>());
  async function mutate(path: string, body?: unknown) {
    const signature = JSON.stringify([path, body]);
    let key = keys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      keys.current.set(signature, key);
    }
    const value = await api(path, 'POST', body, key);
    keys.current.delete(signature);
    return value;
  }
  async function refresh() {
    if (!active.current) return;
    const [r, s] = await Promise.all([api('/agent/runs'), api('/agent/sessions')]);
    if (active.current) {
      setRuns(r);
      setSessions(s);
    }
  }
  async function perform(fn: () => Promise<void>) {
    setBusy(true);
    setError('');
    try {
      await fn();
      if (active.current) await refresh();
    } catch (e) {
      if (active.current) setError(e instanceof Error ? e.message : '请求失败');
    } finally {
      if (active.current) setBusy(false);
    }
  }
  async function createRun(body: unknown) {
    try {
      return await mutate('/agent/runs', body);
    } catch (error) {
      try {
        await refresh();
        if (run && active.current) updateRun(await api('/agent/runs/' + run.id));
      } catch {
        /* Keep the original submission error when synchronization also fails. */
      }
      throw error;
    }
  }
  async function advance(current: any) {
    updateRun(current);
    for (let i = 0; i < 9 && active.current && current.status === 'ready'; i++) {
      current = await api('/agent/runs/' + current.id + '/advance', 'POST');
      updateRun(current);
    }
  }
  useEffect(() => {
    void perform(refresh);
  }, []);
  // Kept while the run stays the same, so that a redraw does not ask for the arrangement again.
  const draft = useMemo(() => runDraft(run), [run?.id, run?.event_seq]);
  return (
    <section className="panel agent-panel">
      <div className="panel-heading">
        <div>
          <h2>
            <Icon name="agent" />
            一人食助手
          </h2>
          <p className="muted">查食材、想一顿、排好几天的饭都行。会改动数据的，都先请你确认。</p>
        </div>
        <button type="button" className="secondary" disabled={busy} onClick={() => setRun(null)}>
          开始新对话
        </button>
      </div>
      <div className="chat-conversation">
        {!run && (
          <div className="assistant-intro">
            <div className="assistant-orb">
              <Icon name="spark" />
            </div>
            <h3>想怎么吃？</h3>
            <p className="muted">哪几天、几个人、多少预算、想吃什么，直接说。</p>
            <div className="prompt-chips">
              {[
                '用现有食材推荐一顿简单的饭',
                '推荐20分钟内能做好的菜',
                '接下来三天的晚饭帮我排，预算60元',
                '冰箱里快坏的菜，帮我排几顿用掉',
                '明天中午两个人吃，要有鱼',
              ].map((prompt) => (
                <button
                  type="button"
                  className="secondary"
                  key={prompt}
                  onClick={() => setMessage(prompt)}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}{' '}
        {run && run.id !== run.latest_run_id && (
          <p role="status">
            当前显示历史运行，其他页面已继续此对话。
            <button
              type="button"
              className="text-button"
              disabled={busy}
              onClick={() =>
                void perform(async () => setRun(await api('/agent/runs/' + run.latest_run_id)))
              }
            >
              打开最新运行
            </button>
          </p>
        )}
        {run && !terminal && (
          <p role="status">
            {
              {
                connecting: '正在连接进度…',
                connected: '进度已连接',
                reconnecting: '连接中断，正在自动重连…',
                stopped: '进度连接已停止',
              }[connection]
            }
            {connection === 'stopped' && (
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  setError('');
                  setConnectionAttempt((n) => n + 1);
                }}
              >
                重新连接进度
              </button>
            )}
          </p>
        )}
        {run && (
          <div>
            <details>
              <summary>当前规划条件与上下文</summary>
              <p>
                人数：{run.constraints?.servings || '使用厨房偏好'} · 用时：
                {run.constraints?.max_minutes
                  ? run.constraints.max_minutes + '分钟'
                  : '使用厨房偏好'}
              </p>
              <p>
                厨具：{run.constraints?.equipment?.join('、') || '使用厨房偏好'} · 本轮排除：
                {run.constraints?.excluded_ingredients?.join('、') ||
                  '无额外排除（仍遵守已保存忌口）'}
              </p>
              <p>
                补购预算：
                {run.constraints?.budget == null ? '未设置' : run.constraints.budget + '元'} ·
                可选配料：{run.constraints?.include_optional ? '使用' : '不使用'}
              </p>
              {run.context_summary?.source_run_id && (
                <p>较长对话已截取近期文本；旧工具结果不用于判断当前库存，完整运行记录仍保留。</p>
              )}
            </details>
            <p className="run-state">
              <span className="tag">{status[run.status]}</span>
            </p>
            {displayMessages(run.messages, run.context_summary, run.result).map((m, i) => (
              <p
                className={'chat-message ' + (m.role === 'user' ? 'from-user' : 'from-assistant')}
                key={i}
                style={{ whiteSpace: 'pre-line' }}
              >
                <b>{m.role === 'user' ? '你' : '助手'}：</b>
                {m.content}
              </p>
            ))}
            {run.result?.error && <p role="alert">本次运行失败：{errorText(run.result.error)}</p>}
            <AgentDishes
              key={run.id}
              run={run}
              busy={busy}
              hideEnergy={hideEnergy}
              onCook={onCook}
              onAdd={onAdd}
            />
            {draft && (
              <ScheduleDraft
                key={'draft:' + run.id}
                draft={draft}
                busy={busy}
                latest={run.id === run.latest_run_id}
                api={api}
                onSave={async (body) => {
                  let failure: unknown;
                  await perform(async () => {
                    try {
                      await mutate('/schedule', body);
                    } catch (e) {
                      failure = e;
                      throw e;
                    }
                  });
                  if (failure) throw failure;
                }}
                onOpen={onSchedule}
              />
            )}
            {run.events
              .filter((e: any) => e.result?.memory_suggestion)
              .map((e: any) => {
                const p = e.result.memory_suggestion;
                const id = run.id + ':' + e.step;
                return (
                  <section key={id}>
                    <h3>保存这条长期偏好？</h3>
                    <p>
                      {
                        (
                          {
                            ingredient: '食材',
                            cooking_method: '烹饪方式',
                            time: '用时',
                          } as Record<string, string>
                        )[p.category]
                      }
                      ：
                      {p.category === 'cooking_method'
                        ? methodLabels[p.target] || p.target
                        : p.target}
                      {p.category === 'time' ? ' 分钟内' : ''} ·{' '}
                      {p.polarity === 1 ? '倾向' : '少推荐'}
                    </p>
                    <p>请核对内容；确认后才会发送给记忆服务，推荐时仅作为软偏好。</p>
                    {savedMemories[id] ? (
                      <p role="status">已确认保存这条长期偏好。</p>
                    ) : (
                      <button
                        disabled={busy}
                        onClick={() =>
                          void perform(async () => {
                            try {
                              await api('/me/memories/confirm', 'POST', {
                                run_id: run.id,
                                step: e.step,
                                ...p,
                              });
                              setSavedMemories((previous) => ({ ...previous, [id]: true }));
                            } catch {
                              throw new Error(
                                '保存结果未确认；请读取记忆并检查服务状态，勿重复创建。',
                              );
                            }
                          })
                        }
                      >
                        确认保存偏好
                      </button>
                    )}
                  </section>
                );
              })}
            <details className="technical-details">
              <summary>工具执行记录</summary>
              <p>已执行 {run.steps} 轮</p>
              {run.events.map((e: any) => (
                <div key={e.step}>
                  <h4>
                    {e.step}. {e.tool === 'answer' ? '回答没通过检查，已重写' : e.tool} ·{' '}
                    {e.elapsed_ms} ms
                  </h4>
                </div>
              ))}
            </details>
            {run.status === 'awaiting_confirmation' && (
              <section>
                {run.pending.preview ? (
                  <>
                    <h3>确认{run.pending.preview.action}？</h3>
                    {confirmLines(run.pending.preview).map((line, n) => (
                      <p key={n}>{line}</p>
                    ))}
                    {run.pending.preview.meal &&
                      mealPreviewText(run.pending.preview.meal, hideEnergy).map((line) => (
                        <p key={line}>{line}</p>
                      ))}
                    <p>确认有效期15分钟。对象变化后需重新准备操作。</p>
                  </>
                ) : (
                  <>
                    <h3>确认保存这餐方案？</h3>
                    <p>
                      {run.pending.state.recipe.name} ·{' '}
                      {run.events.at(-1)?.result.candidate.servings} 人份
                    </p>
                    <p>仅保存方案，不会扣减库存。库存或偏好变化后，需重新提出方案。</p>
                  </>
                )}
                <button
                  disabled={busy}
                  onClick={() =>
                    void perform(async () => {
                      setRun(await mutate('/agent/runs/' + run.id + '/approve'));
                      await onChanged();
                    })
                  }
                >
                  {run.pending.preview ? '确认' + run.pending.preview.action : '确认保存方案'}
                </button>
              </section>
            )}
            {run.status === 'approved' && run.result?.action && (
              <p role="status">
                {
                  (
                    {
                      prepare_inventory: '已入库。可在库存或用餐记录页查看。',
                      prepare_cooking: '已记录做饭并扣减库存。可在库存或用餐记录页查看。',
                      prepare_undo: '已撤销做饭并恢复食材。可在库存或用餐记录页查看。',
                      prepare_meal_log: '已记一餐。可在营养页查看，从库存吃的已经扣减。',
                    } as Record<string, string>
                  )[run.result.action]
                }
                {run.result.note}
              </p>
            )}
            <div className="row">
              {run.status === 'ready' && (
                <button disabled={busy} onClick={() => void perform(() => advance(run))}>
                  继续执行
                </button>
              )}
              {['failed', 'running'].includes(run.status) && (
                <button
                  disabled={busy}
                  onClick={() =>
                    void perform(async () => {
                      const ready = await mutate('/agent/runs/' + run.id + '/retry');
                      await advance(ready);
                    })
                  }
                >
                  恢复执行
                </button>
              )}
              {!['approved', 'completed', 'cancelled'].includes(run.status) && (
                <button
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    void perform(async () =>
                      setRun(await mutate('/agent/runs/' + run.id + '/cancel')),
                    )
                  }
                >
                  取消本次运行
                </button>
              )}
            </div>
          </div>
        )}
      </div>
      <form
        className="chat-composer"
        onSubmit={(e) => {
          e.preventDefault();
          void perform(async () => {
            const body = {
              message,
              ...(run && ['completed', 'approved', 'cancelled'].includes(run.status)
                ? { session_id: run.session_id, expected_session_version: run.session_version }
                : {}),
            };
            const created = await createRun(body);
            setMessage('');
            await advance(created);
          });
        }}
      >
        <label>
          想安排怎样的一餐？
          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            required
            maxLength={4000}
            rows={3}
            placeholder="比如：这周工作日的晚饭帮我排，两个人吃，预算80元，周三不在家"
          />
        </label>
        <button
          disabled={
            busy ||
            !message.trim() ||
            !!(
              run &&
              (!['completed', 'approved', 'cancelled'].includes(run.status) ||
                run.id !== run.latest_run_id)
            )
          }
        >
          发送
        </button>
      </form>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <MemoryManager api={api} onChanged={() => setSavedMemories({})} />
      <details className="conversation-history">
        <summary>我的对话（重新登录后可恢复）</summary>
        {sessions.map((s) => (
          <button
            className="text-button"
            key={s.id}
            disabled={busy}
            onClick={() =>
              void perform(async () => setRun(await api('/agent/runs/' + s.latest_run_id)))
            }
          >
            {s.title} · {s.runs.length} 次运行
          </button>
        ))}
      </details>
      <details className="technical-details">
        <summary>更多对话信息</summary>
        <details>
          <summary>所有运行记录（历史只读，续聊请打开最新对话）</summary>
          {runs.map((r) => (
            <button
              className="text-button"
              key={r.id}
              disabled={busy}
              onClick={() => void perform(async () => setRun(await api('/agent/runs/' + r.id)))}
            >
              {r.id.slice(0, 8)} · {status[r.status]}
            </button>
          ))}
        </details>
      </details>
    </section>
  );
}

function MemoryManager({ api, onChanged }: { api: API; onChanged: () => void }) {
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
    <details>
      <summary>管理长期偏好记忆</summary>
      <p>读取、纠正或删除记忆。记忆仅用于推荐软排序，忌口等硬条件仍优先。</p>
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
