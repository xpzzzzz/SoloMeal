import { useState } from 'react';
import type { Api } from './kitchen';

// One tap says an answer is wrong; saying why is up to the person. The mark is kept with the answer,
// so that real mistakes can be looked at later.
export default function AgentFeedback({
  run,
  api,
  onMarked,
}: {
  run: any;
  api: Api;
  onMarked: (run: any) => void;
}) {
  const [note, setNote] = useState(''),
    [busy, setBusy] = useState(false),
    [failed, setFailed] = useState(false);
  const marked = run.wrong_note != null;
  async function mark(wrong: boolean, why = '') {
    setBusy(true);
    setFailed(false);
    try {
      onMarked(await api('/agent/runs/' + run.id + '/feedback', 'POST', { wrong, note: why }));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="chat-feedback">
      {!marked && (
        <button className="text-button" disabled={busy} onClick={() => void mark(true)}>
          答得不对
        </button>
      )}
      {marked && (
        <span role="status">
          {run.wrong_note ? `记下了：${run.wrong_note}` : '记下了。'}
          <button className="text-button" disabled={busy} onClick={() => void mark(false)}>
            撤回
          </button>
        </span>
      )}
      {marked && !run.wrong_note && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void mark(true, note);
          }}
        >
          <input
            aria-label="哪里不对"
            placeholder="哪里不对？不写也行"
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
          <button className="secondary" disabled={busy || !note.trim()}>
            补充
          </button>
        </form>
      )}
      {failed && <span role="alert">没有记上，请重试。</span>}
    </div>
  );
}
