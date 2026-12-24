import test from 'node:test';
import assert from 'node:assert/strict';
import { guessLocation, inPickingOrder, locationFor } from '../.test-build/inventoryText.js';

test('a new batch starts on the usual place for that kind of food', () => {
  assert.equal(guessLocation('食用油'), '常温');
  assert.equal(guessLocation('酱油'), '常温');
  assert.equal(guessLocation('干面条'), '常温');
  assert.equal(guessLocation('土豆'), '常温');
  assert.equal(guessLocation('米'), '常温');
  assert.equal(guessLocation('某种香料', true), '常温', '标为常备的调料放常温');
  assert.equal(guessLocation('速冻饺子'), '冷冻');
  assert.equal(guessLocation('番茄'), '冷藏');
  assert.equal(guessLocation('鸡蛋'), '冷藏');
  // Names that contain a pantry word but belong in the fridge.
  assert.equal(guessLocation('熟米饭'), '冷藏');
  assert.equal(guessLocation('黄油'), '冷藏');
  assert.equal(guessLocation('油麦菜'), '冷藏');
  assert.equal(guessLocation('豆腐'), '冷藏');
  assert.equal(guessLocation('玉米'), '冷藏', '只有单独的「米」才算粮食');
  assert.equal(guessLocation('蒜苗'), '冷藏');
});

test('the place used last time for the same ingredient wins over the guess', () => {
  const oil = { id: 'oil', name: '食用油', is_staple: true };
  const egg = { id: 'egg', name: '鸡蛋' };
  const batches = [
    { ingredient_id: 'egg', location: '冷藏' },
    { ingredient_id: 'egg', location: '常温' },
    { ingredient_id: 'oil', location: '冰箱上层' },
  ];
  assert.equal(locationFor(egg, batches), '常温');
  assert.equal(locationFor(oil, batches), '常温', '自定义位置不在选项里时按猜测');
  assert.equal(locationFor({ id: 'new', name: '牛奶' }, batches), '冷藏');
});

test('a stock tile shows a date only when it needs attention', async () => {
  const { stockTag, daysUntil } = await import('../.test-build/inventoryText.js');
  const today = new Date('2026-12-22T12:00:00Z');
  assert.equal(daysUntil('2026-12-23', today), 1);
  assert.equal(daysUntil('2026-12-20', today), -2);
  assert.equal(daysUntil('2027-01-01', today), 10, '跨年按日历天数算');
  assert.equal(daysUntil(null, today), null);
  assert.equal(
    stockTag({ expires_on: '2026-12-23', expiry_status: 'expiring_soon' }, today),
    '明天到期',
  );
  assert.equal(
    stockTag({ expires_on: '2026-12-22', expiry_status: 'expiring_soon' }, today),
    '今天到期',
  );
  assert.equal(
    stockTag({ expires_on: '2026-12-25', expiry_status: 'expiring_soon' }, today),
    '3 天后到期',
  );
  assert.equal(stockTag({ expires_on: '2026-12-20', expiry_status: 'expired' }, today), '已到期');
  assert.equal(
    stockTag({ expires_on: '2027-02-01', expiry_status: 'fresh' }, today),
    null,
    '日期充足不打标签',
  );
  assert.equal(stockTag({ expires_on: null, expiry_status: 'unknown' }, today), null);
});

test('the days left are counted from the day in China, as on the server', async () => {
  const { stockTag, daysUntil } = await import('../.test-build/inventoryText.js');
  const milk = { expires_on: '2026-12-23', expiry_status: 'expiring_soon' };
  assert.equal(stockTag(milk, new Date('2026-12-22T15:59:00Z')), '明天到期', '北京时间 23:59');
  assert.equal(stockTag(milk, new Date('2026-12-22T16:00:00Z')), '今天到期', '北京时间刚过零点');
  assert.equal(daysUntil('2026-12-22', new Date('2026-12-22T23:30:00Z')), -1, '第二天早上 7 点半');
});

test('a stored English default place reads as the form names it', async () => {
  const { placeText } = await import('../.test-build/inventoryText.js');
  assert.equal(placeText('fridge'), '冷藏');
  assert.equal(placeText('Freezer'), '冷冻');
  assert.equal(placeText('冰箱上层'), '冰箱上层', '自己写的位置原样显示');
});

test('foods to pick from are listed by name, the seasonings that are always at home last', () => {
  const foods = [
    { name: '盐', is_staple: true },
    { name: '土豆' },
    { name: '白糖', is_staple: true },
    { name: '鸡蛋', is_staple: false },
    { name: '白菜' },
  ];
  assert.deepEqual(
    inPickingOrder(foods).map((f) => f.name),
    ['白菜', '鸡蛋', '土豆', '白糖', '盐'],
  );
  assert.equal(foods[0].name, '盐', '原来的列表不被改动');
});
