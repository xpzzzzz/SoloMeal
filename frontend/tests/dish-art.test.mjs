import test from 'node:test';
import assert from 'node:assert/strict';
import { brothOf, dishKinds, kindOf, TONES, vesselOf } from '../.test-build/dishArt.js';

test('a dish picture shows its main foods, not its seasonings', () => {
  assert.deepEqual(dishKinds(['盐', '鸡蛋', '食用油', '葱', '番茄']), ['egg', 'tomato']);
  assert.deepEqual(dishKinds(['盐', '鸡蛋', '葱', '番茄', '干面条']), ['noodle', 'egg', 'tomato']);
  assert.deepEqual(dishKinds(['盐', '鸡蛋', '食用油', '葱', '熟米饭']), ['rice', 'egg']);
});

test('names that contain another food are read as the food they are', () => {
  assert.equal(kindOf('鸡蛋'), 'egg', '不是肉');
  assert.equal(kindOf('鸡精'), null, '调味料');
  assert.equal(kindOf('牛奶'), 'dairy', '不是肉');
  assert.equal(kindOf('土豆'), 'potato', '不是豆腐');
  assert.equal(kindOf('番茄'), 'tomato');
  assert.equal(kindOf('茄子'), 'eggplant');
  assert.equal(kindOf('米粉'), 'noodle');
  assert.equal(kindOf('玉米'), 'corn', '不是米饭');
  assert.equal(kindOf('油麦菜'), 'greens', '不是油');
  assert.equal(kindOf('洋葱'), 'onion', '不是葱');
  assert.equal(kindOf('豆瓣酱'), null);
  assert.equal(kindOf('鸡胸肉'), 'poultry');
  assert.equal(kindOf('虾仁'), 'shrimp');
  assert.equal(kindOf('  '), null);
});

test('at most three foods are drawn, and an unknown dish still gets a plate', () => {
  const many = ['挂面', '猪肉', '鸡蛋', '番茄', '青菜', '香菇'];
  assert.deepEqual(dishKinds(many), ['noodle', 'meat', 'egg']);
  assert.deepEqual(dishKinds(['神秘零食', '盐']), ['generic']);
  assert.deepEqual(dishKinds([]), ['generic']);
  for (const kind of [...dishKinds(many), 'generic']) assert.match(TONES[kind], /^#[0-9a-f]{6}$/);
});

test('a stock tile draws fruit as fruit and a seasoning as a jar', async () => {
  const { badgeKind, dishKinds, TONES } = await import('../.test-build/dishArt.js');
  assert.equal(badgeKind('香蕉'), 'banana', '香蕉单独画成香蕉');
  assert.equal(badgeKind('苹果'), 'fruit');
  assert.equal(badgeKind('西瓜'), 'fruit', '西瓜是水果，不是瓜类蔬菜');
  assert.equal(badgeKind('菠萝'), 'fruit', '菠萝不是菠菜');
  assert.equal(badgeKind('盐'), 'seasoning');
  assert.equal(badgeKind('食用油'), 'oil', '油用油瓶，和盐罐分得开');
  assert.equal(badgeKind('酱油'), 'seasoning');
  assert.equal(badgeKind('神秘零食'), 'generic');
  assert.equal(badgeKind('菠菜'), 'greens');
  assert.deepEqual(dishKinds(['盐', '食用油']), ['generic'], '菜盘里仍不画调料');
  for (const kind of ['fruit', 'seasoning', 'oil', 'banana'])
    assert.match(TONES[kind], /^#[0-9a-f]{6}$/);
});

test('the dish name says what it is served in', () => {
  assert.equal(vesselOf('番茄蛋花汤'), 'soup');
  assert.equal(vesselOf('皮蛋瘦肉粥'), 'soup');
  assert.equal(vesselOf('蒸蛋羹'), 'bowl', '蛋羹不是汤');
  assert.equal(vesselOf('葱油拌面'), 'bowl');
  assert.equal(vesselOf('咖喱鸡肉饭'), 'bowl');
  assert.equal(vesselOf('土豆炖牛肉'), 'pot');
  assert.equal(vesselOf('番茄炒蛋'), 'plate');
  assert.notEqual(brothOf(['egg', 'tomato']), brothOf(['egg', 'seaweed']));
});
