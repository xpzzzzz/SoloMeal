import test from 'node:test';
import assert from 'node:assert/strict';
import { missingText, takenText, usedAmounts, mealLines } from '../.test-build/cookingStock.js';

const recipe = {
  servings: 1,
  ingredients: [
    { ingredient_id: 'tomato', name: '番茄', quantity: '150.000', unit: 'g' },
    { ingredient_id: 'egg', name: '鸡蛋', quantity: '2.000', unit: 'piece' },
    { ingredient_id: 'oil', name: '食用油', quantity: '10.000', unit: 'ml' },
    { ingredient_id: 'herb', name: '香菜', quantity: '5.000', unit: 'g', optional: true },
  ],
};
const items = [
  { id: 'tomato' },
  { id: 'egg' },
  { id: 'oil', is_staple: true },
  { id: 'herb', is_staple: false },
];
const batch = (ingredient_id, quantity, expiry_status = 'fresh', archived = false) => ({
  ingredient_id,
  quantity,
  expiry_status,
  archived,
});
const enough = [batch('tomato', '500.000'), batch('egg', '6.000')];
const lines = (batches, servings = 1, optional = false) =>
  mealLines(recipe, servings, optional, batches, items);

test('a stocked kitchen says nothing, and a staple nobody entered is not missing', () => {
  assert.equal(missingText(lines(enough)), '');
  assert.equal(takenText(lines(enough), {}), '');
});

test('before cooking, what is short is named with how much', () => {
  const short = [batch('tomato', '140.000'), batch('egg', '1.000')];
  assert.equal(missingText(lines(short)), '库存里还差番茄 10 克、鸡蛋 1 个。');
  assert.equal(missingText(lines(short, 2)), '库存里还差番茄 160 克、鸡蛋 3 个。', '按做饭人数算');
  assert.equal(missingText(lines([])), '库存里还差番茄 150 克、鸡蛋 2 个。');
  // Food past its date or put away is not there to cook with.
  assert.equal(
    missingText(lines([batch('tomato', '500', 'expired'), batch('egg', '9', 'fresh', true)])),
    '库存里还差番茄 150 克、鸡蛋 2 个。',
  );
  assert.equal(missingText(lines(enough, 1, true)), '库存里还差香菜 5 克。', '选了可选食材才算');
});

test('several batches of one food add up without float noise', () => {
  const thirds = [batch('tomato', '0.1'), batch('tomato', '0.2'), batch('tomato', '149.7')];
  assert.equal(missingText(lines([...thirds, batch('egg', '2')])), '');
});

test('before recording, it says what the shelf cannot cover', () => {
  const none = [batch('egg', '6')];
  assert.equal(
    takenText(lines([...none, batch('tomato', '140')]), {}),
    '番茄只剩 140 克，会用完。',
  );
  assert.equal(takenText(lines(none), {}), '库存里没有番茄，不扣。');
  assert.equal(
    takenText(lines([...none, batch('tomato', '100'), batch('tomato', '60', 'expired')]), {}),
    '番茄会扣已到期的那份。',
  );
  assert.equal(
    takenText(lines([batch('tomato', '100'), batch('tomato', '20', 'expired')]), {}),
    '番茄只剩 120 克，会用完。库存里没有鸡蛋，不扣。',
  );
  // It follows what the person types: 140 g is exactly what is left, and none used is none missing.
  assert.equal(takenText(lines([...none, batch('tomato', '140')]), { tomato: '140' }), '');
  assert.equal(takenText(lines(none), { tomato: '0' }), '');
  assert.equal(takenText(lines(enough), { egg: '7' }), '鸡蛋只剩 6 个，会用完。');
  // A staple with nothing entered stays quiet; one that is running out does not.
  assert.equal(
    takenText(lines([...enough, batch('oil', '4', 'unknown')]), {}),
    '食用油只剩 4 毫升，会用完。',
  );
});

test('only the amounts that differ from the recipe are sent', () => {
  const rows = lines(enough, 2);
  assert.deepEqual(usedAmounts(rows, {}), { used: [], error: '' });
  assert.deepEqual(usedAmounts(rows, { tomato: '300', egg: '4' }).used, []);
  assert.deepEqual(usedAmounts(rows, { tomato: '280.5', egg: '5', herb: '3', oil: '0' }).used, [
    { ingredient_id: 'tomato', quantity: '280.5' },
    { ingredient_id: 'egg', quantity: '5' },
    { ingredient_id: 'oil', quantity: '0' },
    { ingredient_id: 'herb', quantity: '3' },
  ]);
});

test('an amount that cannot be read is named instead of guessed', () => {
  const rows = lines(enough);
  assert.equal(usedAmounts(rows, { tomato: '' }).error, '「番茄」用了多少？请填数字，没用就填 0。');
  assert.equal(usedAmounts(rows, { egg: '1.5' }).error, '「鸡蛋」用了多少？请填整数，没用就填 0。');
  for (const typed of ['-1', '1e3', '1.2345', '123456789'])
    assert.ok(usedAmounts(rows, { tomato: typed }).error, typed);
});

test('a draft saved before ingredients had ids still opens', () => {
  const old = { servings: 1, ingredients: [{ name: '米', quantity: '80', unit: 'g' }] };
  assert.deepEqual(mealLines(old, 1, false, enough, items), []);
});
