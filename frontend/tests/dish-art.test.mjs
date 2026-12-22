import test from 'node:test';
import assert from 'node:assert/strict';
import { dishKinds, kindOf, TONES } from '../.test-build/dishArt.js';

test('a dish picture shows its main foods, not its seasonings', () => {
  assert.deepEqual(dishKinds(['盐', '鸡蛋', '食用油', '葱', '番茄']), ['egg', 'tomato']);
  assert.deepEqual(dishKinds(['盐', '鸡蛋', '葱', '番茄', '干面条']), ['noodle', 'egg', 'tomato']);
  assert.deepEqual(dishKinds(['盐', '鸡蛋', '食用油', '葱', '熟米饭']), ['rice', 'egg']);
});

test('names that contain another food are read as the food they are', () => {
  assert.equal(kindOf('鸡蛋'), 'egg', '不是肉');
  assert.equal(kindOf('鸡精'), null, '调味料');
  assert.equal(kindOf('牛奶'), 'dairy', '不是肉');
  assert.equal(kindOf('土豆'), 'root', '不是豆腐');
  assert.equal(kindOf('番茄'), 'tomato');
  assert.equal(kindOf('茄子'), 'greens');
  assert.equal(kindOf('米粉'), 'noodle');
  assert.equal(kindOf('玉米'), 'root');
  assert.equal(kindOf('油麦菜'), 'greens', '不是油');
  assert.equal(kindOf('洋葱'), 'greens');
  assert.equal(kindOf('豆瓣酱'), null);
  assert.equal(kindOf('鸡胸肉'), 'meat');
  assert.equal(kindOf('虾仁'), 'fish');
  assert.equal(kindOf('  '), null);
});

test('at most three foods are drawn, and an unknown dish still gets a plate', () => {
  const many = ['挂面', '猪肉', '鸡蛋', '番茄', '青菜', '香菇'];
  assert.deepEqual(dishKinds(many), ['noodle', 'meat', 'egg']);
  assert.deepEqual(dishKinds(['神秘零食', '盐']), ['generic']);
  assert.deepEqual(dishKinds([]), ['generic']);
  for (const kind of [...dishKinds(many), 'generic']) assert.match(TONES[kind], /^#[0-9a-f]{6}$/);
});
