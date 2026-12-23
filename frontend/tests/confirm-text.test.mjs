import test from 'node:test';
import assert from 'node:assert/strict';
import { confirmLines } from '../.test-build/confirmText.js';

test('stocking up shows the amount, the place and the day in the words of the stock page', () => {
  const preview = {
    action: '入库',
    name: '番茄',
    quantity: '500.000',
    unit: 'g',
    location: 'fridge',
    expires_on: '2026-12-30',
  };
  assert.deepEqual(confirmLines(preview), ['番茄', '入库 500 克 · 放冷藏 · 2026-12-30 到期']);
  assert.deepEqual(confirmLines({ ...preview, location: '冰箱上层', expires_on: null }), [
    '番茄',
    '入库 500 克 · 放冰箱上层 · 没有记到期日',
  ]);
});

test('foods this confirmation leaves out are named on the card', () => {
  const note = '一次确认一种；还有鸡蛋没记，确认后说一声「继续」。';
  const preview = { name: '番茄', quantity: '2', unit: 'piece', location: '冷藏', note };
  assert.equal(confirmLines(preview).at(-1), note);
});

test('cooking lists what will be used, and undoing says which time it was', () => {
  const ingredients = [{ name: '大米', quantity: '80.000', unit: 'g' }];
  assert.deepEqual(confirmLines({ name: '白米饭', servings: 1, ingredients }), [
    '白米饭 · 1 人份',
    '大米 · 80 克',
  ]);
  const undo = {
    name: '白米饭',
    cooked_at: '2026-12-22T10:05:00',
    ingredients: [{ ...ingredients[0], archived: true }],
  };
  assert.deepEqual(confirmLines(undo, new Date('2026-12-23T04:00:00Z')), [
    '白米饭 · 昨天 18:05 做的',
    '大米 · 80 克（恢复数量后仍保持归档）',
  ]);
});
