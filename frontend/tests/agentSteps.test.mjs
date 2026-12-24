import test from 'node:test';
import assert from 'node:assert/strict';
import { conditionText, nowText, stepLines, stepSummary } from '../.test-build/agentSteps.js';

const event = (step, tool, result = {}, args = {}) => ({ step, tool, result, arguments: args });
const run = (...events) => ({ status: 'completed', events });

test('each step says what was looked at and what came out', () => {
  const lines = stepLines(
    run(
      event(1, 'get_inventory', {
        batches: [
          { ingredient_id: 'a', quantity: '2', expiry_status: 'expiring_soon' },
          { ingredient_id: 'a', quantity: '1', expiry_status: 'fresh' },
          { ingredient_id: 'b', quantity: '3', expiry_status: 'unknown' },
          { ingredient_id: 'c', quantity: '0', expiry_status: 'fresh' },
        ],
      }),
      event(2, 'list_recipes', { matched: 0, recipes: [] }, { query: '佛跳墙' }),
      event(3, 'recommend_meal', { candidates: [{ can_cook_now: true }, { can_cook_now: false }] }),
      event(4, 'plan_meals', { schedule: { meals: [{}, {}, {}] } }),
      event(5, 'estimate_purchase', {
        price_status: 'estimate',
        packages: 2,
        estimated_cost: '12.50',
      }),
    ),
  );
  assert.deepEqual(
    lines.map((line) => [line.text, line.detail]),
    [
      ['看了库存', '有 2 种食材，1 种快到期'],
      ['查了「佛跳墙」', '没有找到'],
      ['挑了一遍菜', '2 道合适，1 道现在就能做'],
      ['把几顿饭排到一起算', '3 顿，合用一份库存和预算'],
      ['算了要买多少', '2 包，约 12.5 元'],
    ],
  );
  assert.ok(lines.every((line) => line.ok));
});

test('an empty kitchen and a food that is not there read differently', () => {
  const nothing = { batches: [] };
  assert.equal(stepLines(run(event(1, 'get_inventory', nothing)))[0].detail, '现在是空的');
  const looked = stepLines(run(event(1, 'get_inventory', nothing, { query: '鱼' })))[0];
  assert.deepEqual([looked.text, looked.detail], ['查了「鱼」', '没有找到']);
});

test('a failed step, a rewritten answer and a question are told as they were', () => {
  const lines = stepLines(
    run(
      event(1, 'get_inventory', { error: { code: 'INVALID_ARGUMENTS' } }),
      event(2, 'answer', { error: { code: 'UNSUPPORTED' } }),
      event(3, 'prepare_inventory', { question: '是哪一种？' }),
    ),
  );
  assert.deepEqual(
    lines.map((line) => [line.text, line.ok]),
    [
      ['有一步没成功，换了办法', false],
      ['检查回答时发现问题，重写了一遍', false],
      ['还差一点信息，先问你', true],
    ],
  );
});

test('a tool the page does not know yet still reads as a sentence', () => {
  assert.equal(stepLines(run(event(1, 'brand_new_tool')))[0].text, '查了一下资料');
  assert.doesNotMatch(nowText(run(event(1, 'brand_new_tool'))), /brand/);
});

test('the folded line names a repeated step once', () => {
  const looks = run(
    event(1, 'get_inventory', { batches: [] }),
    event(2, 'get_inventory', { batches: [] }),
    event(3, 'recommend_meal', { candidates: [] }),
  );
  assert.equal(stepSummary(looks), '看了库存，挑了一遍菜');
});

test('while it works, the page says what is going on now', () => {
  assert.equal(nowText({ status: 'running', events: [] }), '正在听懂你要什么…');
  assert.equal(nowText(run(event(1, 'recommend_meal'))), '正在比哪道最合适…');
  assert.equal(nowText(run(event(1, 'list_recipes', { error: {} }))), '正在换个办法…');
  assert.equal(nowText(run(event(1, 'answer', { error: {} }))), '正在重写…');
});

test('conditions still in force are one short line, and none means no line', () => {
  assert.equal(conditionText({}), '');
  assert.equal(conditionText(undefined), '');
  assert.equal(
    conditionText({ servings: 2, max_minutes: 20, excluded_ingredients: ['香菜'], budget: '60' }),
    '2 人份 · 20 分钟内 · 不放香菜 · 预算 60 元',
  );
});
