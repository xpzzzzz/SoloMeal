import {
  amountText,
  label,
  progress,
  remainingText,
  statusText,
  targetText,
  type TargetRow,
  visibleTargets,
} from './nutritionText';

// Progress against each target in neutral words; a day without enough data says so instead.
// A day with nothing logged yet lists only the targets, without empty bars and zero amounts.
export default function NutritionTargets({
  rows,
  hideEnergy,
  empty = false,
}: {
  rows: TargetRow[];
  hideEnergy: boolean;
  empty?: boolean;
}) {
  return (
    <ul className={'nutrition-targets' + (empty ? ' nothing-logged' : '')}>
      {visibleTargets(rows, hideEnergy).map((row) => (
        <li key={row.key} className={empty ? 'status-empty' : 'status-' + row.status}>
          <div className="row">
            <strong>{label(row.key)}</strong>
            <span className="muted">{targetText(row)}</span>
            <span className="tag">{statusText(row.status, row.kind, empty)}</span>
          </div>
          {!empty && (
            <>
              <meter
                aria-label={label(row.key) + '进度'}
                min={0}
                max={1}
                value={progress(row.ratio)}
              />
              <small>
                已吃 {amountText(row.key, row.amount)}
                {row.status === 'insufficient_data' ? '' : '，' + remainingText(row)}
              </small>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}
