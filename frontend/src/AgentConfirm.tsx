import { confirmLines } from './confirmText';
import { mealPreviewText } from './nutritionText';

const DONE: Record<string, string> = {
  prepare_inventory: '已入库。',
  prepare_cooking: '已记下这次做饭，库存也扣好了。',
  prepare_undo: '已撤销，食材放回库存了。',
  prepare_meal_log: '已记一餐。',
};

// What the assistant wants to change, for the person to agree to or not; afterwards, what was done.
export default function AgentConfirm({
  run,
  busy,
  hideEnergy,
  onApprove,
  onCancel,
}: {
  run: any;
  busy: boolean;
  hideEnergy: boolean;
  onApprove: () => void;
  onCancel: () => void;
}) {
  if (run.status === 'approved')
    return (
      <p className="chat-done" role="status">
        {DONE[run.result?.action] || '已保存这一餐。'}
        {run.result?.note}
      </p>
    );
  if (run.status !== 'awaiting_confirmation') return null;
  const preview = run.pending.preview;
  return (
    <section className="chat-card">
      {preview ? (
        <>
          <h3>确认{preview.action}？</h3>
          {confirmLines(preview).map((line, n) => (
            <p key={n}>{line}</p>
          ))}
          {preview.meal &&
            mealPreviewText(preview.meal, hideEnergy).map((line) => <p key={line}>{line}</p>)}
        </>
      ) : (
        <>
          <h3>确认保存这餐方案？</h3>
          <p>
            {run.pending.state.recipe.name} · {run.events.at(-1)?.result.candidate.servings}{' '}
            人份。只保存，不扣库存。
          </p>
        </>
      )}
      <div className="row">
        <button disabled={busy} onClick={onApprove}>
          {preview ? '确认' + preview.action : '确认保存方案'}
        </button>
        <button className="secondary" disabled={busy} onClick={onCancel}>
          不用了
        </button>
      </div>
    </section>
  );
}
