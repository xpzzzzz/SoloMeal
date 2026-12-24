import test from 'node:test';
import assert from 'node:assert/strict';
import { inCookingOrder, inLibraryOrder, matchesRecipe } from '../.test-build/recipeLibrary.js';

const dish = (name, more = {}) => ({ name, ingredients: [], ...more });
const starter = (place, name) =>
  dish(name, { source_type: 'starter', source_ref: `${place}-dish` });

test('own dishes come before the built-in ones, which keep the order of the list', () => {
  const listed = inLibraryOrder([
    starter('02', '红烧肉'),
    dish('妈妈的面', { source_type: 'manual', source_ref: null }),
    starter('10', '番茄牛腩'),
    starter('01', '番茄炒蛋'),
    dish('爸爸的汤'),
  ]);
  assert.deepEqual(
    listed.map((r) => r.name),
    ['爸爸的汤', '妈妈的面', '番茄炒蛋', '红烧肉', '番茄牛腩'],
  );
});

test('a recipe lists what makes the dish, then the seasoning, then what can be left out', () => {
  const line = (name, quantity, unit, more = {}) => ({ name, quantity, unit, ...more });
  const lines = [
    line('盐', '2.000', 'g', { is_staple: true }),
    line('香菜', '100.000', 'g', { optional: true }),
    line('葱', '20.000', 'g'),
    line('食用油', '10.000', 'ml', { is_staple: true }),
    line('番茄', '150.000', 'g'),
    line('鸡蛋', '2.000', 'piece'),
  ];
  const before = lines.map((l) => l.name);
  assert.deepEqual(
    inCookingOrder(lines).map((l) => l.name),
    ['鸡蛋', '番茄', '葱', '食用油', '盐', '香菜'],
  );
  assert.deepEqual(
    lines.map((l) => l.name),
    before,
    '原来的列表不被改动',
  );
});

test('a search looks at the name and at what is in the dish', () => {
  const recipe = dish('地三鲜', { ingredients: [{ name: '土豆' }, { name: '茄子' }] });
  assert.equal(matchesRecipe(recipe, '土豆'), true);
  assert.equal(matchesRecipe(recipe, ' 三鲜 '), true);
  assert.equal(matchesRecipe(recipe, ''), true);
  assert.equal(matchesRecipe(recipe, '鸡蛋'), false);
});
