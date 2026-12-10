// Each page has its own URL hash (#/inventory, #/recipes, ...), so a reload or the browser's
// back button lands on the page the user was looking at. Unknown hashes fall back to today.
export const PAGES = [
  'today',
  'nutrition',
  'inventory',
  'receipts',
  'recipes',
  'discovery',
  'shopping',
  'history',
  'settings',
  'agent',
] as const;

export type Page = (typeof PAGES)[number];

export function pageFromHash(hash: string): Page {
  const name = hash.replace(/^#\/?/, '');
  return (PAGES as readonly string[]).includes(name) ? (name as Page) : 'today';
}

export function hashFor(page: Page): string {
  return '#/' + page;
}
