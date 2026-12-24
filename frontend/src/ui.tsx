import type { ReactNode } from 'react';
import { badgeKind, dishKinds, TONES, type Kind } from './dishArt';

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

// A picture of the dish drawn from its ingredients: a plate with up to three foods on it. It
// works for saved, imported and newly typed recipes alike, with no image files to fetch.
export function RecipeArt({ names = '', compact = false }: { names?: string; compact?: boolean }) {
  const kinds = dishKinds(names.split(/[、,，]/));
  const spots = SPOTS[kinds.length] || SPOTS[1];
  return (
    <div
      className={'recipe-art art-' + kinds[0] + (compact ? ' compact' : '')}
      style={{ background: TONES[kinds[0]] }}
      aria-hidden="true"
      data-kinds={kinds.join(' ')}
    >
      <svg viewBox="0 0 300 155" fill="none">
        <ellipse cx="150" cy="134" rx="72" ry="8" fill="#233f3018" />
        <ellipse cx="150" cy="80" rx="82" ry="60" fill="#fffaf1" />
        <ellipse cx="150" cy="80" rx="66" ry="47" stroke="#e2e0cf" strokeWidth="1.5" />
        {kinds.map((kind, n) => (
          <g
            key={kind}
            transform={`translate(${spots[n][0]} ${spots[n][1]}) scale(${spots[n][2]})`}
          >
            {FOODS[kind]}
          </g>
        ))}
        <path
          d="M241 48v29m-7-29v16q7 9 14 0V48m-7 28v43M60 47v72m0-72c-12 7-12 26 0 30"
          stroke="#54765d"
          strokeWidth="3"
          strokeLinecap="round"
        />
      </svg>
    </div>
  );
}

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

// Each food is drawn around (0, 0) within a radius of about 30.
const FOODS: Record<Kind, ReactNode> = {
  tomato: (
    <>
      <circle cx="-6" cy="4" r="20" fill="#db6b4c" />
      <circle cx="12" cy="-4" r="17" fill="#ea8961" />
      <path d="m-8-18 5 6 6-6-2 8 9 2-10 2-3 7-3-8-8-2 8-2z" fill="#50785c" />
      <ellipse cx="-16" cy="2" rx="3" ry="6" fill="#f4a086" />
    </>
  ),
  egg: (
    <>
      <path
        d="M-26-6c6-16 22-20 32-12 16-4 26 8 22 20 8 14-4 26-20 24-14 8-26 0-34-6-10-8-8-20 0-26"
        fill="#fff"
        stroke="#efe3c4"
        strokeWidth="2"
      />
      <circle cx="0" cy="2" r="11" fill="#e9b751" />
      <ellipse cx="-3" cy="-2" rx="4" ry="2.5" fill="#f9d68b" />
    </>
  ),
  greens: (
    <>
      <path d="M-24-2c-14-14 6-30 14-8-2 12-8 16-14 8" fill="#789a6d" />
      <path d="M-4-20c-8-14 16-16 12 2-4 10-10 10-12-2" fill="#8aab79" />
      <path d="M14 0c8-16 28-4 12 12-10 4-16-2-12-12" fill="#6b8f62" />
      <path d="M-8 6c4 12 24 16 18 26-12 2-22-10-18-26" fill="#90b27e" />
      <path d="m-18-6 6 8m6-18 2 8m16 6-6 8" stroke="#c4d5ab" strokeWidth="2" />
    </>
  ),
  noodle: (
    <>
      <ellipse cx="0" cy="4" rx="28" ry="20" fill="#f1dca6" />
      <path
        d="M-22-2q6-6 12 0t12 0 12 0 10 0M-24 6q6-6 12 0t12 0 12 0 12 0M-20 14q6-6 12 0t12 0 12 0 8 0"
        stroke="#d9b56a"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  rice: (
    <>
      <ellipse cx="0" cy="4" rx="27" ry="19" fill="#fbf8ef" stroke="#ece5cf" strokeWidth="2" />
      <path
        d="m-14-2 4 1m4-7 4 1m6 4 4 1m-24 9 4 1m10 2 4 1m8-5 4 1m-8-12 4 1"
        stroke="#ddd3b4"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  bread: (
    <>
      <path d="M-22 18v-22c-8-4-6-20 8-20h28c14 0 16 16 8 20v22z" fill="#d9a35f" />
      <path d="M-17 14v-20c-6-3-4-14 6-14h22c10 0 12 11 6 14v20z" fill="#f6e3b8" />
    </>
  ),
  meat: (
    <>
      <path
        d="M-24 0c-4-14 12-22 24-18 14-6 28 6 22 20 2 14-14 20-26 16-12 4-24-4-20-18"
        fill="#c8705a"
      />
      <path
        d="M-14-4q10-6 20 0t14 4M-12 8q10-4 22 2"
        stroke="#e8a891"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </>
  ),
  fish: (
    <>
      <path d="M-26 0c10-16 34-18 44 0-10 18-34 16-44 0z" fill="#f0a46a" />
      <path d="m18 0 12-12v24z" fill="#e48d55" />
      <circle cx="-14" cy="-3" r="2.5" fill="#5b4636" />
      <path
        d="M-4-8q4 8 0 16M4-9q4 9 0 18"
        stroke="#f6c49b"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </>
  ),
  tofu: (
    <>
      <rect
        x="-26"
        y="-12"
        width="22"
        height="22"
        rx="4"
        fill="#f7efd6"
        stroke="#e1d3ad"
        strokeWidth="2"
      />
      <rect
        x="2"
        y="-18"
        width="22"
        height="22"
        rx="4"
        fill="#f7efd6"
        stroke="#e1d3ad"
        strokeWidth="2"
      />
      <rect
        x="-8"
        y="6"
        width="22"
        height="22"
        rx="4"
        fill="#f3e8c8"
        stroke="#e1d3ad"
        strokeWidth="2"
      />
    </>
  ),
  mushroom: (
    <>
      <path d="M-24 0c0-16 12-24 24-24s24 8 24 24z" fill="#a8784f" />
      <path d="M-8 0h16l-2 20h-12z" fill="#efe2c8" />
      <circle cx="-8" cy="-12" r="3" fill="#c99c72" />
      <circle cx="8" cy="-8" r="2.5" fill="#c99c72" />
    </>
  ),
  root: (
    <>
      <rect x="-24" y="-14" width="20" height="18" rx="5" fill="#e9a24a" />
      <rect x="4" y="-16" width="20" height="18" rx="5" fill="#dfb766" />
      <rect x="-10" y="6" width="20" height="18" rx="5" fill="#eeb15a" />
    </>
  ),
  dairy: (
    <>
      <path d="M-14-22h28l-4 44h-20z" fill="#fff" stroke="#cfd9e4" strokeWidth="2.5" />
      <path d="M-12-8h24l-3 28h-18z" fill="#f4f7fb" />
    </>
  ),
  fruit: (
    <>
      <path d="M-4-18c14 2 26 14 26 30-6-10-16-16-28-18z" fill="#f2c94c" />
      <path d="M-4-18l-3-4" stroke="#8a6d2b" strokeWidth="2.5" strokeLinecap="round" />
      <circle cx="-8" cy="8" r="15" fill="#d9584a" />
      <path d="M-8-7q1-5 5-7" stroke="#6b4a2b" strokeWidth="2" strokeLinecap="round" />
      <path d="M-6-9q8-6 12 0-8 4-12 0z" fill="#5f8f5a" />
      <ellipse cx="-14" cy="4" rx="3" ry="5" fill="#ec8577" />
    </>
  ),
  seasoning: (
    <>
      <rect x="-11" y="-24" width="22" height="9" rx="3" fill="#7a8f6c" />
      <path
        d="M-15-14h30v34q0 6-6 6h-18q-6 0-6-6z"
        fill="#fffaf1"
        stroke="#cdbf9c"
        strokeWidth="2.5"
      />
      <rect x="-15" y="-2" width="30" height="12" fill="#e9c27a" />
    </>
  ),
  banana: (
    <>
      <path d="M-22-14c4 22 20 34 44 30-4 6-14 10-24 8C-16 20-26 4-22-14z" fill="#e9b93a" />
      <path d="M-16-20c2 22 18 34 40 30-2 5-12 9-22 7C-12 14-20 0-16-20z" fill="#f4d05a" />
      <path d="M-18-24l2 6m-6-4 2 6" stroke="#7a5a24" strokeWidth="3" strokeLinecap="round" />
    </>
  ),
  oil: (
    <>
      <rect x="-5" y="-28" width="10" height="7" rx="2" fill="#b98b2e" />
      <path d="M-5-21h10v8q9 4 9 14v21q0 6-6 6h-16q-6 0-6-6V1q0-10 9-14z" fill="#f0c95a" />
      <path d="M-9 3h18v16h-18z" fill="#fffaf1" />
      <ellipse cx="-6" cy="-4" rx="2" ry="5" fill="#f8de92" />
    </>
  ),
  generic: (
    <>
      <path d="M-26 6c0-18 52-18 52 0 0 12-12 18-26 18s-26-6-26-18z" fill="#f1e5c8" />
      <path
        d="M-14 2q4-6 8 0m6-4q4-6 8 0m6 4q4-6 8 0"
        stroke="#d6c398"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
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
