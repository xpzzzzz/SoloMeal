import { useEffect, useMemo, useRef, useState } from 'react';
import { Icon } from './ui';
import AgentConfirm from './AgentConfirm';
import AgentDishes from './AgentDishes';
import AgentFeedback from './AgentFeedback';
import AgentSteps from './AgentSteps';
import { MemoryManager, MemorySuggestion } from './AgentMemory';
import ScheduleDraft from './ScheduleDraft';
import { displayMessages } from './agentMessages';
import { conditionText } from './agentSteps';
import { errorText } from './errorText';
import type { Api } from './kitchen';
import { runDraft } from './scheduleText';
import { watchRun, type ConnectionState } from './sse';

const PROMPTS = [
  '用现有食材推荐一顿简单的饭',
  '推荐20分钟内能做好的菜',
  '接下来三天的晚饭帮我排，预算60元',
  '冰箱里快坏的菜，帮我排几顿用掉',
  '明天中午两个人吃，要有鱼',
];
// Nothing more happens to a run in one of these.
const FINISHED = ['completed', 'approved', 'cancelled'];

// `live` turns false once the person has moved on: a late answer must not take the page back.
type Job = (live: () => boolean) => Promise<void>;

export default function AgentPanel({
  api,
  token,
  onChanged,
  onCook,
  onAdd,
  onSchedule,
  hideEnergy = false,
  memory = false,
}: {
  api: Api;
  token: string;
  onChanged: () => Promise<void>;
  onCook: (candidate: any) => void;
  onAdd: (candidate: any) => void;
  // Opens the page that shows the arranged meals.
  onSchedule: () => void;
  hideEnergy?: boolean;
  // Whether there is a memory service whose entries can be looked through.
  memory?: boolean;
}) {
  const [sessions, setSessions] = useState<any[]>([]);
  const [run, setRun] = useState<any>(null),
    [busy, setBusy] = useState(false),
    [stopping, setStopping] = useState(false),
    [error, setError] = useState(''),
    [message, setMessage] = useState('');
  const [savedMemories, setSavedMemories] = useState<Record<string, boolean>>({});
  const [connection, setConnection] = useState<ConnectionState>('connecting'),
    [connectionAttempt, setConnectionAttempt] = useState(0);
  const active = useRef(true),
    job = useRef(0),
    history = useRef<HTMLDetailsElement>(null),
    input = useRef<HTMLTextAreaElement>(null),
    question = useRef<HTMLDivElement>(null),
    follow = useRef(false);
  useEffect(() => {
    active.current = true;
    return () => {
      active.current = false;
    };
  }, []);
  const cursors = useRef(new Map<string, string>());
  const settled = !!run && [...FINISHED, 'failed'].includes(run.status);
  const waiting = run?.status === 'awaiting_confirmation';
  const working = !!run && (run.status === 'running' || (run.status === 'ready' && busy));
  function updateRun(next: any) {
    if (!active.current) return;
    setRun((previous: any) =>
      previous?.id === next.id && previous.event_seq > next.event_seq ? previous : next,
    );
  }
  useEffect(() => {
    if (!run || settled) return;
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
      setError(e instanceof Error ? e.message : '进度连接中断，请重新连接');
    });
    return () => controller.abort();
  }, [run?.id, settled, token, connectionAttempt]);
  // A failed sync still restarts the progress watch, otherwise a run can sit on a stopped stream until the next focus.
  useEffect(() => {
    let active = true;
    async function sync() {
      try {
        const [s, current] = await Promise.all([
          api('/agent/sessions'),
          run ? api('/agent/runs/' + run.id) : Promise.resolve(null),
        ]);
        if (!active) return;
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
    const s = await api('/agent/sessions');
    if (active.current) setSessions(s);
  }
  async function perform(fn: Job) {
    const mine = ++job.current;
    const live = () => active.current && job.current === mine;
    setBusy(true);
    setError('');
    try {
      await fn(live);
      if (live()) await refresh();
    } catch (e) {
      if (live()) setError(e instanceof Error ? e.message : '请求失败');
    } finally {
      if (live()) setBusy(false);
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
  async function advance(current: any, live: () => boolean) {
    if (live()) updateRun(current);
    for (let i = 0; i < 9 && live() && current.status === 'ready'; i++) {
      current = await api('/agent/runs/' + current.id + '/advance', 'POST');
      if (live()) updateRun(current);
    }
  }
  const act = (action: 'approve' | 'cancel' | 'retry', id = run.id) =>
    mutate('/agent/runs/' + id + '/' + action);

  const send: Job = async (live) => {
    if (history.current) history.current.open = false;
    let previous = run;
    // Going on talking is an answer too: what was still open is dropped, and what was said stays.
    if (previous && !FINISHED.includes(previous.status)) {
      previous = await act('cancel', previous.id);
      if (live()) updateRun(previous);
    }
    const created = await createRun({
      message,
      ...(previous
        ? { session_id: previous.session_id, expected_session_version: previous.session_version }
        : {}),
    });
    if (!live()) return;
    setMessage('');
    follow.current = true;
    await advance(created, live);
  };

  // The step in flight cannot be called back, but its answer no longer counts, here or on the server.
  async function stop() {
    const id = run.id;
    job.current++;
    follow.current = false;
    setStopping(true);
    setError('');
    try {
      updateRun(await act('cancel', id));
      await refresh();
    } catch (e) {
      // It may have finished just before; then the answer is there and nothing went wrong.
      const now = await api('/agent/runs/' + id).catch(() => null);
      if (now) updateRun(now);
      if (active.current && !FINISHED.includes(now?.status))
        setError(e instanceof Error ? e.message : '请求失败');
    } finally {
      if (active.current) {
        setStopping(false);
        setBusy(false);
      }
    }
  }
  function open(id: string) {
    if (history.current) history.current.open = false;
    void perform(async (live) => {
      const chosen = await api('/agent/runs/' + id);
      if (!live()) return;
      follow.current = true;
      setRun(chosen);
    });
  }
  useEffect(() => {
    void perform(refresh);
  }, []);
  // The question goes to the top and the answer grows below it; once more when it is all there.
  useEffect(() => {
    if (!follow.current || !run) return;
    question.current?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    if (settled || waiting) follow.current = false;
  }, [run?.id, settled, waiting]);
  useEffect(() => {
    const field = input.current;
    if (!field) return;
    field.style.height = 'auto';
    field.style.height = field.scrollHeight + 'px';
  }, [message]);

  // Kept while the run stays the same, so that a redraw does not ask for the arrangement again.
  const draft = useMemo(() => runDraft(run), [run?.id, run?.event_seq]);
  const latest = !run || run.id === run.latest_run_id;
  const said = run ? displayMessages(run.messages, run.context_summary, run.result) : [];
  // The answer of this run comes after the steps that led to it.
  const asked = said.map((m) => m.role).lastIndexOf('user');
  const conditions = conditionText(run?.constraints);
  const bubble = (m: { role: string; content: string }, key: number) => (
    <div
      className={'chat-message ' + (m.role === 'user' ? 'from-user' : 'from-assistant')}
      ref={key === asked ? question : undefined}
      key={key}
    >
      <span className="sr-only">{m.role === 'user' ? '你' : '助手'}：</span>
      {m.content}
    </div>
  );
  return (
    <section className="agent-panel" data-status={run?.status} data-steps={run?.steps}>
      <header className="chat-bar">
        <h1>助手</h1>
        {run && (
          <button
            type="button"
            className="secondary"
            disabled={busy}
            onClick={() => {
              setRun(null);
              setError('');
            }}
          >
            新对话
          </button>
        )}
      </header>
      {sessions.length > 0 && (
        <details className="conversation-history" ref={history}>
          <summary>以前的对话</summary>
          {sessions.map((s) => (
            <button
              className="text-button"
              key={s.id}
              disabled={busy}
              onClick={() => open(s.latest_run_id)}
            >
              {s.title}
            </button>
          ))}
        </details>
      )}
      {memory && <MemoryManager api={api} onChanged={() => setSavedMemories({})} />}
      <div className="chat-conversation">
        {!run && (
          <div className="assistant-intro">
            <h2>想怎么吃？</h2>
            <div className="prompt-chips">
              {PROMPTS.map((prompt) => (
                <button
                  type="button"
                  className="secondary"
                  key={prompt}
                  onClick={() => {
                    setMessage(prompt);
                    input.current?.focus();
                  }}
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}
        {!latest && (
          <p role="status">
            这段对话在别的页面又接着聊了。
            <button
              type="button"
              className="text-button"
              disabled={busy}
              onClick={() => open(run.latest_run_id)}
            >
              看最新的
            </button>
          </p>
        )}
        {run && (
          <>
            {said.slice(0, asked + 1).map(bubble)}
            <AgentSteps run={run} working={working} />
            {said.slice(asked + 1).map((m, n) => bubble(m, asked + 1 + n))}
            {run.status === 'cancelled' && <p className="chat-done">已停止。</p>}
            {run.result?.error && (
              <p role="alert" className="error">
                没有答成：{errorText(run.result.error)}
              </p>
            )}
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
                latest={latest}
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
                const id = run.id + ':' + e.step;
                return (
                  <MemorySuggestion
                    key={id}
                    suggestion={e.result.memory_suggestion}
                    saved={!!savedMemories[id]}
                    busy={busy}
                    onSave={() =>
                      void perform(async () => {
                        try {
                          await api('/me/memories/confirm', 'POST', {
                            run_id: run.id,
                            step: e.step,
                            ...e.result.memory_suggestion,
                          });
                          setSavedMemories((previous) => ({ ...previous, [id]: true }));
                        } catch {
                          throw new Error('保存结果未确认；请读取记忆并检查服务状态，勿重复创建。');
                        }
                      })
                    }
                  />
                );
              })}
            <AgentConfirm
              run={run}
              busy={busy}
              hideEnergy={hideEnergy}
              onApprove={() =>
                void perform(async () => {
                  updateRun(await act('approve'));
                  await onChanged();
                })
              }
              onCancel={() => void perform(async () => updateRun(await act('cancel')))}
            />
            {!busy && ['ready', 'running', 'failed'].includes(run.status) && (
              <div className="row">
                {run.status === 'ready' ? (
                  <button onClick={() => void perform((live) => advance(run, live))}>
                    接着回答
                  </button>
                ) : (
                  <button
                    className="secondary"
                    onClick={() => void perform(async (live) => advance(await act('retry'), live))}
                  >
                    重试
                  </button>
                )}
              </div>
            )}
            {(run.status === 'completed' || run.status === 'approved') && (
              <AgentFeedback key={'mark:' + run.id} run={run} api={api} onMarked={updateRun} />
            )}
          </>
        )}
      </div>
      <form
        className="chat-composer"
        onSubmit={(e) => {
          e.preventDefault();
          // Enter sends without the button, so what turns the button off counts here too.
          if (!working && !busy && latest && message.trim()) void perform(send);
        }}
      >
        {run && !settled && connection === 'reconnecting' && (
          <p role="status">连接中断，正在自动重连…</p>
        )}
        {run && !settled && connection === 'stopped' && (
          <p role="status">
            进度连接已停止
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
          </p>
        )}
        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}
        {conditions && latest && <p className="chat-conditions">这次对话按：{conditions}</p>}
        <div className="chat-input">
          <textarea
            ref={input}
            aria-label="想安排怎样的一餐？"
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            onKeyDown={(e) => {
              // Enter picks a word while typing Chinese, and starts a new line on a phone.
              if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return;
              if (!window.matchMedia('(pointer: fine)').matches) return;
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }}
            required
            maxLength={4000}
            rows={1}
            placeholder="想怎么吃，直接说"
          />
          {working ? (
            <button type="button" disabled={stopping} onClick={() => void stop()}>
              <Icon name="stop" />
              停止
            </button>
          ) : (
            <button disabled={busy || !message.trim() || !latest}>发送</button>
          )}
        </div>
      </form>
    </section>
  );
}
