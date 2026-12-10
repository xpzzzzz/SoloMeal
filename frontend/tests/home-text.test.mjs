import test from 'node:test';
import assert from 'node:assert/strict';
import {
  attentionText,
  cookedAtText,
  dayText,
  newestFirst,
  quantityText,
  READ_ONLY_SECTIONS,
  sectionTitle,
  shoppingText,
  TODO_EMPTY,
  todoMore,
} from '../.test-build/homeText.js';

test('expiry day text names the boundary days instead of a bare number', () => {
  assert.equal(dayText(-2), '已过期 2 天');
  assert.equal(dayText(0), '今天到期');
  assert.equal(dayText(1), '明天到期');
  assert.equal(dayText(3), '3 天后到期');
  assert.equal(dayText(null), '到期日期未知');
  assert.equal(dayText('abc'), '到期日期未知');
});

test('a row to handle names the food and amount; the day goes on its tag', () => {
  assert.equal(
    attentionText({ name: '米饭', quantity: '80', unit: 'g', days_left: -2 }),
    '米饭 80 克',
  );
  assert.equal(attentionText({ name: '鸡蛋', quantity: null, unit: 'piece' }), '鸡蛋 — 个');
  // The server's three decimals read the way the inventory page shows them.
  assert.equal(attentionText({ name: '熟米饭', quantity: '300.000', unit: 'g' }), '熟米饭 300 克');
  assert.equal(quantityText('12.500', 'g'), '12.5 克');
  assert.equal(quantityText('6', 'piece'), '6 个');
});

test('a shopping row says what is left to buy, or that the list only needs putting away', () => {
  assert.equal(
    shoppingText({ recipe_name: '番茄炒蛋', pending_count: 3, items_count: 4 }),
    '番茄炒蛋：还要买 3 样',
  );
  assert.equal(
    shoppingText({ recipe_name: '番茄炒蛋', pending_count: 0, items_count: 4 }),
    '番茄炒蛋：买齐了，记得入库',
  );
});

// The home block shows a few rows of each queue; the rest are counted, not dropped silently.
test('rows the home block leaves out are counted', () => {
  assert.equal(todoMore({ items: [1, 2], total_count: 2 }, { items: [1], list_count: 1 }), 0);
  assert.equal(
    todoMore({ items: new Array(5).fill({}), total_count: 9 }, { items: [1], list_count: 3 }),
    6,
  );
  assert.equal(todoMore(null, undefined), 0);
});

test('titles are Chinese and refresh leaves the recommendations alone', () => {
  assert.deepEqual([...READ_ONLY_SECTIONS], ['attention', 'shopping']);
  assert.deepEqual(['recommendations', 'nutrition', 'todo'].map(sectionTitle), [
    '今天推荐',
    '今日营养',
    '要处理',
  ]);
  assert.equal(sectionTitle('invented'), '这一栏');
  assert.match(TODO_EMPTY, /[一-鿿]/);
});

test('meal history names when each meal was cooked, newest first, on Shanghai days', () => {
  // 2026-12-10 22:30 in Shanghai.
  const now = new Date('2026-12-10T14:30:00Z');
  assert.equal(cookedAtText('2026-12-10T10:05:00', now), '今天 18:05');
  // 23:30 UTC the day before is already 07:30 today in Shanghai.
  assert.equal(cookedAtText('2026-12-09T23:30:00.123456', now), '今天 07:30');
  assert.equal(cookedAtText('2026-12-09T04:00:00Z', now), '昨天 12:00');
  assert.equal(cookedAtText('2026-12-01T11:00:00+00:00', now), '12月1日 19:00');
  assert.equal(cookedAtText('2025-12-31T01:00:00', now), '2025年12月31日 09:00');
  assert.equal(cookedAtText(null, now), '');
  assert.equal(cookedAtText('not a date', now), '');
  assert.deepEqual(
    newestFirst([
      { id: 'a', created_at: '2026-12-09T10:00:00' },
      { id: 'c', created_at: '2026-12-10T10:00:00' },
      { id: 'b', created_at: '2026-12-10T10:00:00' },
    ]).map((row) => row.id),
    ['c', 'b', 'a'],
  );
});
