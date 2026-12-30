import assert from 'node:assert/strict';
import test from 'node:test';
import {
  billText,
  brokenDishes,
  dayName,
  dishNote,
  draftBody,
  keptAs,
  mealName,
  missedMeals,
  riceText,
  runDraft,
  unchanged,
  withoutMissed,
} from '../.test-build/scheduleText.js';

const THURSDAY = '2026-12-24';
const dish = (more = {}) => ({
  recipe_id: 'r1',
  name: '番茄炒蛋',
  minutes: 15,
  short: [],
  due: [],
  ...more,
});
const meal = (date, dishes, more = {}) => ({
  date,
  slot: 'dinner',
  servings: 1,
  conditions: {},
  dishes,
  ...more,
});
const line = (missing) => ({ missing_quantity: missing });

test('days read the way people say them', () => {
  const names = ['-2', '-1', '0', '1', '2', '3', '4', '8'].map((n) =>
    dayName(new Date(Date.UTC(2026, 11, 24 + Number(n))).toISOString().slice(0, 10), THURSDAY),
  );
  assert.deepEqual(names, ['前天', '昨天', '今天', '明天', '后天', '周日', '12月28日', '1月1日']);
  assert.equal(mealName({ date: '2026-12-25', slot: 'lunch' }, THURSDAY), '明天午饭');
});

test('a dish says what is missing before anything else', () => {
  const short = ['番茄', '鸡蛋', '葱', '盐'].map((name) => ({ ingredient_id: name, name }));
  assert.deepEqual(dishNote(dish({ short: short.slice(0, 2) })), {
    text: '缺番茄、鸡蛋',
    tone: 'missing',
  });
  assert.equal(dishNote(dish({ short })).text, '缺番茄、鸡蛋、葱等4样');
  assert.equal(dishNote(dish({ due: [{ name: '番茄' }] })).text, '先用掉番茄');
  assert.equal(dishNote(dish()).text, '食材齐了');
  assert.equal(dishNote(dish({ state: 'done', short })).text, '做过了');
  assert.equal(dishNote(dish({ state: 'gone' })).tone, 'missing');
});

test('an unknown price is never shown as nothing', () => {
  const bill = (cost, unpriced, lines = [line('100'), line('2'), line('0')]) => ({
    lines,
    known_purchase_cost: cost,
    price_complete: !unpriced,
    unpriced,
  });
  assert.equal(billText(bill('48.50', 0), '80.00'), '要买 2 样，约 48.5 元，预算 80 元');
  assert.equal(billText(bill('30', 1), null), '要买 2 样，至少 30 元（1 样没有报价）');
  assert.equal(billText(bill('0', 2), null), '要买 2 样，还没有报价');
  assert.equal(billText(bill('0', 0, [line('0.000')]), '80'), '食材都有，不用买');
  assert.equal(billText(null, null), '食材都有，不用买');
});

test('what was missed or can no longer be made is found', () => {
  const schedule = {
    version: 3,
    today: THURSDAY,
    prefer: null,
    budget: '80.00',
    meals: [
      meal('2026-12-23', [dish({ state: 'missed' })]),
      meal(THURSDAY, [dish({ state: 'done' }), dish({ recipe_id: 'r2', state: 'ready' })]),
      meal('2026-12-25', [dish({ recipe_id: 'r3', name: '红烧肉', state: 'gone' })]),
      meal('2026-12-26', [dish({ recipe_id: 'r4', name: '鱼', state: 'short', changed: true })]),
      meal('2026-12-27', [dish({ recipe_id: 'r5', state: 'short', changed: false })]),
    ],
  };
  assert.deepEqual(
    missedMeals(schedule).map((m) => m.date),
    ['2026-12-23'],
  );
  assert.deepEqual(brokenDishes(schedule), ['红烧肉', '鱼']);
  const body = withoutMissed(schedule);
  assert.deepEqual(
    body.meals.map((m) => m.recipe_ids),
    [['r2'], ['r3'], ['r4'], ['r5']],
  );
  assert.equal(body.expected_version, 3);
  assert.equal(body.clear_missed, true);
});

test('two dishes for two people are one serving of each, and stay so when saved', () => {
  const schedule = {
    version: 1,
    today: THURSDAY,
    meals: [meal(THURSDAY, [dish(), dish({ recipe_id: 'r2' })], { servings: 2, portion: 1 })],
  };
  const [saved] = withoutMissed(schedule).meals;
  assert.deepEqual([saved.servings, saved.portion], [2, 1]);
});

test('rice beside the dishes is named, and that there is too little of it', () => {
  assert.equal(riceText(meal(THURSDAY, [dish()], { rice: { short: false } })), '配米饭');
  assert.equal(riceText(meal(THURSDAY, [dish()], { rice: { short: true } })), '配米饭，大米不够');
  assert.equal(riceText(meal(THURSDAY, [dish()], { rice: null })), '');
  assert.equal(riceText(meal(THURSDAY, [dish()])), '');
});

test('a draft is saved as it was shown', () => {
  const draft = {
    as_of: THURSDAY,
    meals: [meal(THURSDAY, [dish()], { change: 'kept' })],
    removed: [],
    budget: '60.00',
    budget_from_now: true,
    prefer: '快',
    base_version: 2,
    clear_missed: false,
  };
  assert.deepEqual(draftBody(draft), {
    meals: [
      {
        date: THURSDAY,
        slot: 'dinner',
        servings: 1,
        portion: 1,
        conditions: {},
        recipe_ids: ['r1'],
      },
    ],
    budget: '60.00',
    budget_from_now: true,
    prefer: '快',
    expected_version: 2,
    clear_missed: false,
  });
  const now = { today: THURSDAY, meals: [meal(THURSDAY, [dish({ state: 'done' })])] };
  assert.equal(keptAs(draft, now), true, 'cooking a meal does not change what was agreed');
  assert.equal(
    keptAs(draft, { ...now, meals: [meal(THURSDAY, [dish({ recipe_id: 'r9' })])] }),
    false,
  );
  assert.equal(keptAs(draft, { ...now, meals: [] }), false);
  assert.equal(unchanged(draft), true);
  assert.equal(unchanged({ ...draft, removed: [{}] }), false);
  const run = {
    result: { response_source: 'schedule-response-v1', source_step: 2 },
    events: [
      { step: 1, result: {} },
      { step: 2, result: { schedule: draft } },
    ],
  };
  assert.equal(runDraft(run), draft);
  assert.equal(runDraft({ result: { message: '你好' }, events: run.events }), null);
  assert.equal(runDraft(null), null);
});
