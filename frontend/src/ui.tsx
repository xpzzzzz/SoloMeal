import type { ReactNode } from 'react';
import { badgeKind, brothOf, dishKinds, TONES, vesselOf, type Vessel } from './dishArt';
import { FOODS } from './foodArt';

const paths: Record<string, string> = {
  today: 'M3 10 12 3l9 7M5 9v12h14V9M9 21v-7h6v7',
  inventory: 'M6 3h12v18H6zM6 10h12M9 6v2M9 13v4',
  recipes: 'M4 4h6a4 4 0 0 1 4 4v13a4 4 0 0 0-4-3H4zM14 8a4 4 0 0 1 4-4h3v14h-3a4 4 0 0 0-4 3',
  shopping: 'M5 8h14l2 13H3zM8 8V6a4 4 0 0 1 8 0v2',
  agent: 'M4 4h16v12H9l-5 4zM8 9h1M12 9h1M16 9h1',
  history: 'M3 5v5h5M3 10a9 9 0 1 1 2 8M12 7v5l3 2',
  nutrition:
    'M12 7c-2-2-6-2-7 2-1 4 2 11 5 11 1 0 1-1 2-1s1 1 2 1c3 0 6-7 5-11-1-4-5-4-7-2zM12 7c0-2 1-4 3-4',
  settings: 'M4 7h16M4 17h16M8 4v6M16 14v6',
  plus: 'M12 5v14M5 12h14',
  refresh: 'M20 5v5h-5M4 19v-5h5M5 8a8 8 0 0 1 13-3l2 5M4 14l2 5a8 8 0 0 0 13-3',
  receipt: 'M6 3h12v18l-3-2-3 2-3-2-3 2zM9 7h6M9 11h6M9 15h3',
  leaf: 'M4 20c0-9 4-14 16-16 0 12-5 16-12 16M4 20 15 9',
  spark: 'M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z',
  clock: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7v5l3 2',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  back: 'M15 5l-7 7 7 7',
  pause: 'M9 6v12M15 6v12',
  play: 'M8 5.5v13l10.5-6.5z',
  stop: 'M7 7h10v10H7z',
  list: 'M9 6h11M9 12h11M9 18h11M4.5 6h.01M4.5 12h.01M4.5 18h.01',
  voice: 'M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4',
  minus: 'M5 12h14',
  cart: 'M3 4h2l2.4 11h10.2L20 8H6.4M9 20h.01M17 20h.01',
};

export function Icon({ name }: { name: string }) {
  return (
    <svg
      className="ui-icon"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name] || paths.leaf} />
    </svg>
  );
}

// A picture of the dish drawn from its ingredients: up to three foods on a plate, or in the bowl
// or pot that its name asks for. It works for built-in, imported and newly typed recipes alike,
// with no image files to fetch.
export function RecipeArt({
  names = '',
  dish = '',
  compact = false,
}: {
  names?: string;
  dish?: string;
  compact?: boolean;
}) {
  const kinds = dishKinds(names.split(/[、,，]/));
  const vessel = vesselOf(dish);
  const spots = SPOTS[kinds.length] || SPOTS[1];
  const deep = vessel !== 'plate';
  return (
    <div
      className={'recipe-art art-' + kinds[0] + (compact ? ' compact' : '')}
      style={{ background: TONES[kinds[0]] }}
      aria-hidden="true"
      data-kinds={kinds.join(' ')}
      data-vessel={vessel}
    >
      <svg viewBox="0 0 300 155" fill="none">
        <ellipse cx="150" cy={deep ? 141 : 134} rx="72" ry="8" fill="#233f3018" />
        {VESSELS[vessel]}
        {vessel === 'soup' && <ellipse cx="150" cy="66" rx="76" ry="38" fill={brothOf(kinds)} />}
        <g transform={deep ? 'translate(7.5 -10) scale(.95 .9)' : undefined}>
          {kinds.map((kind, n) => (
            <g
              key={kind}
              transform={`translate(${spots[n][0]} ${spots[n][1]}) scale(${spots[n][2]})`}
            >
              {FOODS[kind]}
            </g>
          ))}
        </g>
        {deep ? (
          <path
            d="m243 34 9 88M257 33l3 89"
            stroke="#a8784f"
            strokeWidth="4"
            strokeLinecap="round"
          />
        ) : (
          <path
            d="M241 48v29m-7-29v16q7 9 14 0V48m-7 28v43M60 47v72m0-72c-12 7-12 26 0 30"
            stroke="#54765d"
            strokeWidth="3"
            strokeLinecap="round"
          />
        )}
      </svg>
    </div>
  );
}

const bowl = (
  <>
    <path d="M62 66c2 44 34 72 88 72s86-28 88-72z" fill="#e9ead9" />
    <path d="M118 134h64l-5 9h-54z" fill="#dcdcc8" />
    <ellipse cx="150" cy="66" rx="88" ry="46" fill="#fffaf1" />
    <ellipse cx="150" cy="66" rx="77" ry="39" stroke="#e2e0cf" strokeWidth="1.5" />
  </>
);
const VESSELS: Record<Vessel, ReactNode> = {
  plate: (
    <>
      <ellipse cx="150" cy="80" rx="82" ry="60" fill="#fffaf1" />
      <ellipse cx="150" cy="80" rx="66" ry="47" stroke="#e2e0cf" strokeWidth="1.5" />
    </>
  ),
  bowl,
  soup: bowl,
  pot: (
    <>
      <path d="M66 78H50M234 78h16" stroke="#7a5a45" strokeWidth="13" strokeLinecap="round" />
      <path d="M62 66v34c0 28 36 40 88 40s88-12 88-40V66z" fill="#8f6b52" />
      <ellipse cx="150" cy="66" rx="88" ry="46" fill="#a8846a" />
      <ellipse cx="150" cy="66" rx="77" ry="39" fill="#f3dfc0" />
    </>
  ),
};

// One food on its own, for a stock tile: the same drawings as the plates, on the same tones.
export function FoodBadge({ name }: { name: string }) {
  const kind = badgeKind(name);
  return (
    <span
      className="food-badge"
      style={{ background: TONES[kind] }}
      aria-hidden="true"
      data-kind={kind}
    >
      <svg viewBox="-34 -34 68 68" fill="none">
        {FOODS[kind]}
      </svg>
    </span>
  );
}

// Where each food sits on the plate, by how many there are: x, y and size.
const SPOTS: Record<number, [number, number, number][]> = {
  1: [[150, 80, 1.3]],
  2: [
    [126, 82, 0.95],
    [176, 78, 0.95],
  ],
  3: [
    [124, 70, 0.8],
    [176, 70, 0.8],
    [150, 101, 0.8],
  ],
};

export function MoreActions({
  children,
  label = '更多操作',
}: {
  children: ReactNode;
  label?: string;
}) {
  return (
    <details
      className="more-actions"
      onBlur={(e) => {
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget))
          e.currentTarget.open = false;
      }}
    >
      <summary>{label}</summary>
      <div
        className="more-actions-content"
        onClick={(e) => {
          if ((e.target as HTMLElement).closest('button')) {
            const menu = e.currentTarget.closest('details');
            if (menu) menu.open = false;
          }
        }}
      >
        {children}
      </div>
    </details>
  );
}

export { openSection } from './openSection';
