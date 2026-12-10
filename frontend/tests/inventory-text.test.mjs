import test from 'node:test';
import assert from 'node:assert/strict';
import { guessLocation, locationFor } from '../.test-build/inventoryText.js';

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
