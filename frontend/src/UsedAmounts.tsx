import { takenText, usedAmounts, type MealLine, type Typed } from './cookingStock';
import { units } from './kitchen';

// What recording a meal takes off the shelf. Most meals follow the recipe, so the amounts stay
// folded; the line under them says what the shelf cannot cover, or which amount is unclear.
export default function UsedAmounts({
  lines,
  typed,
  onTyped,
  stockKnown = true,
  disabled = false,
}: {
  lines: MealLine[];
  typed: Typed;
  onTyped: (typed: Typed) => void;
  stockKnown?: boolean;
  disabled?: boolean;
}) {
  const { error } = usedAmounts(lines, typed);
  const taken = stockKnown ? takenText(lines, typed) : '';
  return (
    <>
      <details className="used-amounts">
        <summary>改实际用量</summary>
        <div>
          {lines.map((l) => (
            <label key={l.id}>
              {l.name}（{l.optional && '可选，'}
              {units[l.unit] ?? l.unit}）
              <input
                type="number"
                step="any"
                disabled={disabled}
                value={typed[l.id] ?? l.planned}
                onChange={(e) => onTyped({ ...typed, [l.id]: e.target.value })}
              />
            </label>
          ))}
        </div>
      </details>
      {error ? (
        <p role="alert" className="error">
          {error}
        </p>
      ) : (
        taken && <p>{taken}</p>
      )}
    </>
  );
}
