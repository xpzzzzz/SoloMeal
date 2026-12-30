import { confirmLines, stockedText, stockRows } from './confirmText';
import { mealPreviewText } from './nutritionText';

const DONE: Record<string, string> = {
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
        {run.result?.action === 'prepare_inventory'
          ? stockedText(run.result.operation_result)
          : DONE[run.result?.action] || '已保存这一餐。'}
        {run.result?.note}
      </p>
    );
  if (run.status !== 'awaiting_confirmation') return null;
  const preview = run.pending.preview;
  const rows = preview ? stockRows(preview) : [];
  return (
    <section className="chat-card">
      {preview ? (
        <>
          <h3>
            确认{preview.action}
            {rows.length > 0 && ` ${rows.length} 样`}？
          </h3>
          {rows.length > 0 && (
            <ul className="chat-stock">
              {rows.map((row, n) => (
                <li key={n}>
                  <b>
                    {row.name}
                    {row.isNew && <small>新食材</small>}
                  </b>
                  <span>{row.amount}</span>
                  <small>{row.where}</small>
                </li>
              ))}
            </ul>
          )}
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
