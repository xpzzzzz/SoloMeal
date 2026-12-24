import test from 'node:test';
import assert from 'node:assert/strict';
import { clock, stepFoods, stepSize } from '../.test-build/cookingStep.js';

const foods = [
  { name: '番茄', amount: '2 个' },
  { name: '鸡蛋', amount: '3 个' },
  { name: '食用油', amount: '15 毫升' },
  { name: '盐', amount: '2 克' },
];
const steps = [
  '番茄切块，鸡蛋打散加少许盐',
  '热锅放油，倒入蛋液',
  '下番茄炒出汁',
  '加盐装盘',
  '关火',
];

test('a step shows the ingredients it mentions, by full or short name', () => {
  assert.deepEqual(stepFoods(steps, 1, foods), [
    { name: '鸡蛋', amount: '共 3 个' },
    { name: '食用油', amount: '15 毫升' },
  ]);
  assert.deepEqual(stepFoods(steps, 4, foods), []);
  assert.deepEqual(stepFoods(steps, 9, foods), []);
});

test('an amount shared by several steps is marked as the total', () => {
  assert.deepEqual(stepFoods(steps, 3, foods), [{ name: '盐', amount: '共 2 克' }]);
});

test('a short name that could mean two ingredients picks neither', () => {
  const oils = [
    { name: '食用油', amount: '15 毫升' },
    { name: '香油', amount: '5 毫升' },
  ];
  assert.deepEqual(stepFoods(['放油烧热', '淋香油'], 0, oils), []);
  assert.deepEqual(stepFoods(['放油烧热', '淋香油'], 1, oils), [oils[1]]);
});

test('letters shrink as a step gets longer', () => {
  assert.equal(stepSize('洗米'), 'huge');
  assert.equal(stepSize('热锅放油，倒入蛋液，炒到刚凝固就盛出'), 'large');
  assert.equal(stepSize('字'.repeat(60)), 'medium');
  assert.equal(stepSize('字'.repeat(200)), 'small');
});

test('the clock counts minutes past the hour', () => {
  assert.equal(clock(0), '00:00');
  assert.equal(clock(125_900), '02:05');
  assert.equal(clock(75 * 60_000), '75:00');
});
