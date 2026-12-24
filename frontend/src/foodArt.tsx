import type { ReactNode } from 'react';
import type { Kind } from './dishArt';

// Each food is drawn around (0, 0) within a radius of about 30.
export const FOODS: Record<Kind, ReactNode> = {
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
  belly: (
    <>
      <rect x="-25" y="-17" width="50" height="35" rx="8" fill="#b9543f" />
      <path d="M-25-9q12-5 25 0t25 0v7q-12 5-25 0t-25 0z" fill="#f7ddcd" />
      <path d="M-25 6q12-4 25 0t25 0v5q-12 4-25 0t-25 0z" fill="#f2cdb9" />
    </>
  ),
  beef: (
    <>
      <path
        d="M-25-3c-1-17 20-22 32-15 15-3 23 11 17 22-3 14-19 18-30 13C-18 20-27 9-25-3z"
        fill="#9c4a3d"
      />
      <path
        d="M-16-5q8-7 15-1t13-2M-13 6q9-4 14 2t13-1M7-12l-3 7"
        stroke="#dba394"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  ribs: (
    <>
      <path d="M-27-12h54M-27 8h54" stroke="#f7efdf" strokeWidth="9" strokeLinecap="round" />
      <rect x="-18" y="-22" width="36" height="19" rx="8" fill="#a9523c" />
      <rect x="-16" y="-1" width="34" height="19" rx="8" fill="#b9634a" />
      <path d="M-10-15h14M-8 6h14" stroke="#dd9a80" strokeWidth="2.5" strokeLinecap="round" />
    </>
  ),
  poultry: (
    <>
      <path d="m10 9 13 13" stroke="#f7efdf" strokeWidth="7" strokeLinecap="round" />
      <circle cx="25" cy="19" r="4.5" fill="#f7efdf" />
      <circle cx="20" cy="25" r="4.5" fill="#f7efdf" />
      <path
        d="M-25-8c2-16 24-20 34-7 9 11 9 20 5 26-8 6-20 6-29 0-8-5-11-12-10-19z"
        fill="#cf8544"
      />
      <path d="M-17-10q6-8 15-6" stroke="#efbd84" strokeWidth="3" strokeLinecap="round" />
    </>
  ),
  shrimp: (
    <>
      <path
        d="M17-19C-7-25-26-9-22 9c3 13 18 17 28 10l-3-8c-7 3-13-1-13-7 0-9 11-13 27-11z"
        fill="#ee8d68"
      />
      <path d="m4 17 13-3-3 13z" fill="#dd7450" />
      <path
        d="M-18-3l9 3M-10-14l5 9M4-19l1 9M-18 11l9-4"
        stroke="#f8c5ac"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <circle cx="13" cy="-14" r="2" fill="#5b4636" />
    </>
  ),
  clam: (
    <>
      <path d="M-28 4c0-16 11-24 17-24S5-12 6 4c-10 9-25 9-34 0z" fill="#c9b08e" />
      <path d="M-11-18V8M-19-13l5 20M-3-13l-5 20" stroke="#a78a66" strokeWidth="2" />
      <path d="M-4 16c1-15 12-22 17-22s15 9 15 21c-9 9-24 9-32 1z" fill="#dcc7a6" />
      <path d="M13-4v24M6 0l4 19M20 0l-4 19" stroke="#b99c77" strokeWidth="2" />
    </>
  ),
  corn: (
    <g transform="rotate(35)">
      <path d="M-11 4c0-22 5-32 11-32s11 10 11 32c0 14-22 14-22 0z" fill="#f0c33f" />
      <path
        d="M-7-9h14M-9-1h18M-9 7h18M-4-18v32M4-18v32"
        stroke="#d9a427"
        strokeWidth="1.8"
        strokeLinecap="round"
      />
      <path
        d="M-13 0c-3 14 3 24 13 26C10 24 16 14 13 0 8 6 4 12 0 20-4 12-8 6-13 0z"
        fill="#8aab79"
      />
    </g>
  ),
  potato: (
    <>
      <path d="M-27 3c-2-13 10-20 21-16C5-15 9-2 3 7c-7 10-28 9-30-4z" fill="#d9ab62" />
      <path d="M-4 9C-3-3 11-8 21-2c10 7 7 21-4 24-11 2-22-3-21-13z" fill="#e8c27f" />
      <path
        d="M-18-3h.1M-9 3h.1M-10-6h.1M8 7h.1M17 5h.1M12 14h.1"
        stroke="#a97c3c"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </>
  ),
  carrot: (
    <>
      <circle cx="-12" cy="-8" r="13" fill="#e88a3c" />
      <circle cx="-12" cy="-8" r="7" stroke="#f4b377" strokeWidth="2.5" />
      <circle cx="13" cy="-5" r="12" fill="#ee9a50" />
      <circle cx="13" cy="-5" r="6" stroke="#f8c795" strokeWidth="2.5" />
      <circle cx="0" cy="13" r="12" fill="#e57f2e" />
      <circle cx="0" cy="13" r="6" stroke="#f4b377" strokeWidth="2.5" />
    </>
  ),
  eggplant: (
    <g transform="rotate(-38)">
      <path
        d="M-29 3c0-13 14-17 27-13C7-7 14-7 21-6c5 2 5 11 0 13C12 9 6 13-3 16c-14 4-26 0-26-13z"
        fill="#6f4d84"
      />
      <path d="M-19-3q9-6 18-2" stroke="#a585b8" strokeWidth="3" strokeLinecap="round" />
      <path
        d="M15-9q10-1 11 9 0 9-11 10 4-9 0-19zM25 0l8-1"
        fill="#7d9b68"
        stroke="#7d9b68"
        strokeWidth="3"
      />
    </g>
  ),
  cucumber: (
    <>
      <circle cx="-11" cy="-7" r="15" fill="#5f8f5a" />
      <circle cx="-11" cy="-7" r="11.5" fill="#dcebc2" />
      <circle cx="13" cy="7" r="15" fill="#6c9c64" />
      <circle cx="13" cy="7" r="11.5" fill="#e4f0cd" />
      <path
        d="M-11-12v2M-15-6h2M-7-6h-2M-11 0v-2M13 2v2M9 8h2M17 8h-2M13 14v-2"
        stroke="#a9c58a"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  broccoli: (
    <>
      <path d="M-7 6h14l-2 19h-10z" fill="#a9c58a" />
      <path d="m-6 10-12-6M6 10 18 4" stroke="#a9c58a" strokeWidth="6" />
      <circle cx="-15" cy="-3" r="11" fill="#4f8350" />
      <circle cx="15" cy="-3" r="11" fill="#4f8350" />
      <circle cx="0" cy="-13" r="13" fill="#5e9460" />
      <path
        d="M-5-17h.1M4-14h.1M-1-8h.1M-17-6h.1M-12 1h.1M14-6h.1M18 0h.1"
        stroke="#86b382"
        strokeWidth="4"
        strokeLinecap="round"
      />
    </>
  ),
  cauliflower: (
    <>
      <path d="M-26 2c2 16 14 22 26 22S24 18 26 2L0 12z" fill="#90b27e" />
      <circle cx="-13" cy="-3" r="12" fill="#f6efd9" />
      <circle cx="13" cy="-3" r="12" fill="#f6efd9" />
      <circle cx="0" cy="-12" r="13" fill="#fdf8e8" />
      <circle cx="0" cy="4" r="10" fill="#fdf8e8" />
      <path
        d="M-5-15h.1M4-12h.1M-15-5h.1M14-5h.1M0 4h.1"
        stroke="#e0d3ab"
        strokeWidth="4"
        strokeLinecap="round"
      />
    </>
  ),
  cabbage: (
    <>
      <circle r="25" fill="#a9c78c" />
      <path d="M-22 6C-20-14-4-22 8-20 0-8 0 10 6 24-8 26-20 18-22 6z" fill="#c5dba8" />
      <path d="M8-20C22-14 26 0 20 12 14 22 8 24 6 24 0 10 0-8 8-20z" fill="#dbe9c4" />
      <path
        d="M-16 8Q-10-6 2-12M-12 16Q-4 6 2 4M6 20Q8 4 14-8"
        stroke="#f2f7e2"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  gourd: (
    <>
      <path
        d="M-28 6C-26-14-12-20 0-20s26 6 28 26l-9 4C16-2 10-8 0-8S-16-2-19 10z"
        fill="#7fa374"
      />
      <path d="M-24 8C-22-9-10-15 0-15S22-9 24 8l-7 6C14 2 8-3 0-3S-14 2-17 14z" fill="#f1f5df" />
      <path
        d="M-14 22c1-9 7-13 14-13s13 4 14 13z"
        fill="#e2ecc9"
        stroke="#b5cc9b"
        strokeWidth="2"
      />
    </>
  ),
  pepper: (
    <>
      <path
        d="M-2-17c-13-7-23 3-21 17 2 13 9 23 16 23 4 0 5-3 7-3s3 3 7 3c8 0 14-10 16-23 2-14-9-24-21-17z"
        fill="#6fa055"
      />
      <path d="M0-14v31" stroke="#578546" strokeWidth="2.5" strokeLinecap="round" />
      <path d="M-14-7q-3 7 0 14" stroke="#a8cb8b" strokeWidth="3.5" strokeLinecap="round" />
      <path d="M0-16q0-8 7-10" stroke="#4c6f3f" strokeWidth="4" strokeLinecap="round" />
    </>
  ),
  hotpepper: (
    <>
      <path d="M-22-14c14 0 26 8 40 30-20-2-40-12-46-24z" fill="#6fa055" />
      <path d="M-6-22c14 2 26 14 32 32-18-6-32-16-38-28z" fill="#8bb86a" />
      <path d="m-24-12-6-6M-9-20l-4-7" stroke="#4c6f3f" strokeWidth="4" strokeLinecap="round" />
    </>
  ),
  chili: (
    <>
      <path d="M-20-12c12 0 24 8 34 26-18-2-34-10-40-20z" fill="#c23c2e" />
      <path d="M-4-20c12 2 22 12 28 28-16-5-28-14-33-24z" fill="#d9553f" />
      <path d="m-22-10-5-5M-6-19l-3-6" stroke="#6b8f62" strokeWidth="3.5" strokeLinecap="round" />
    </>
  ),
  beans: (
    <>
      <path
        d="M-26-6Q-2-24 24-14M-27 7Q0-10 27 0M-22 18Q2 4 25 14"
        stroke="#6b9a57"
        strokeWidth="8"
        strokeLinecap="round"
      />
      <path
        d="M-12-13h.1M0-15h.1M12-15h.1M-12 0h.1M2-3h.1M14-2h.1M-8 12h.1M4 10h.1M15 11h.1"
        stroke="#a5c98d"
        strokeWidth="4.5"
        strokeLinecap="round"
      />
    </>
  ),
  stalks: (
    <>
      <path
        d="M-22 20Q-14-4-20-22M-10 22Q-6-2-6-24M4 22Q2-2 8-24M16 20Q12-2 22-20"
        stroke="#6b9a57"
        strokeWidth="6"
        strokeLinecap="round"
      />
      <path
        d="M-22 21l1-6M-10 23v-7M4 23v-7M16 21l-1-6"
        stroke="#eef4dc"
        strokeWidth="6"
        strokeLinecap="round"
      />
      <rect x="-26" y="2" width="48" height="6" rx="3" fill="#d9b56a" />
    </>
  ),
  onion: (
    <>
      <path
        d="M0-24c4 8 24 10 24 28 0 12-11 20-24 20S-24 16-24 4c0-18 20-20 24-28z"
        fill="#a9668a"
      />
      <path
        d="M-11-6c-6 10-4 20 3 26M11-6c6 10 4 20-3 26M0-14v36"
        stroke="#d3a3bd"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
    </>
  ),
  nuts: (
    <>
      <path
        d="M-26-4c-2-12 12-16 18-8 5 4 9 3 14 5 9 4 7 18-3 18-7 0-9-5-14-6-7-1-14-1-15-9z"
        fill="#d6a566"
      />
      <path d="M2 12c3-9 13-7 17-3 9 5 5 17-4 15-7-1-15-3-13-12z" fill="#b5533c" />
      <path
        d="M-19-6h.1M-12-1h.1M1 1h.1M4-3h.1"
        stroke="#a87b40"
        strokeWidth="3"
        strokeLinecap="round"
      />
    </>
  ),
  seaweed: (
    <>
      <path
        d="M-26-4c4-14 16-10 22-16 10-4 20 2 26 12 6 10-2 16-6 22-10 8-20 2-28 4-12-4-18-12-14-22z"
        fill="#46574d"
      />
      <path
        d="M-16 0q8-8 14 0t14-4M-12 9q8-6 14 0t12-2"
        stroke="#7b9382"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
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
