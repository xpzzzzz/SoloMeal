import test from 'node:test';
import assert from 'node:assert/strict';
import {
  amountText,
  coverageText,
  enoughData,
  fitLine,
  fitTags,
  gapStatusText,
  mealPreviewText,
  progress,
  remainingText,
  roundAmount,
  shanghaiToday,
  statusText,
  targetText,
  unitOf,
  visibleTargets,
} from '../.test-build/nutritionText.js';
import { errorText } from '../.test-build/errorText.js';

test('amounts round by size and always read as estimates', () => {
  assert.equal(roundAmount('energy_kcal', '178.5'), '180');
  assert.equal(roundAmount('sodium_mg', '523.4'), '520');
  assert.equal(roundAmount('protein_g', '52.875'), '53');
  assert.equal(roundAmount('iron_mg', '0.84'), '0.8');
  assert.equal(amountText('protein_g', '7.1'), '约 7.1 克');
  assert.equal(amountText('vitamin_a_ug', '160'), '约 160 微克');
  assert.equal(amountText('fat_g', null), '暂无数据');
  assert.equal(unitOf('energy_kcal'), '千卡');
});

test('coverage below 80% or unknown is not enough to judge', () => {
  assert.equal(coverageText('0.75'), '数据覆盖 75%');
  assert.match(coverageText(null), /覆盖率未知/);
  assert.equal(enoughData('0.8'), true);
  assert.equal(enoughData('0.79'), false);
  assert.equal(enoughData(null), false);
});

test('targets use neutral wording for minimums, limits and reference amounts', () => {
  const row = (kind, target, amount, remaining, status = 'near') => ({
    key: kind === 'max' ? 'sodium_mg' : 'protein_g',
    kind,
    target,
    amount,
    coverage: '1',
    ratio: '0.5',
    remaining,
    status,
  });
  assert.equal(remainingText(row('min', '60', '52.9', '7.1')), '还差 约 7.1 克');
  assert.equal(remainingText(row('min', '60', '70', '-10')), '已够');
  assert.equal(remainingText(row('max', '2000', '197.5', '1802.5')), '还剩 约 1800 毫克 额度');
  assert.equal(remainingText(row('max', '2000', '2500', '-500')), '超出 约 500 毫克');
  assert.equal(targetText({ key: 'energy_kcal', kind: 'around', target: '2000' }), '约 2000 千卡');
  assert.equal(targetText({ key: 'fat_g', kind: 'max', target: '60' }), '不超过 60 克');
  assert.equal(statusText('met', 'around'), '差不多');
  assert.equal(statusText('over', 'max'), '已超过');
  assert.equal(statusText('insufficient_data', 'min'), '数据不足');
  // Nothing logged yet reads as not started, whatever the server's status.
  assert.equal(statusText('insufficient_data', 'min', true), '还没记录');
  assert.equal(progress('1.4'), 1);
  assert.equal(progress(null), 0);
  const rows = [{ key: 'energy_kcal' }, { key: 'protein_g' }];
  assert.deepEqual(visibleTargets(rows, true), [{ key: 'protein_g' }]);
});

test('the date default follows Asia/Shanghai, not the browser clock', () => {
  assert.equal(shanghaiToday(new Date('2026-12-10T17:30:00Z')), '2026-12-11');
  assert.equal(shanghaiToday(new Date('2026-12-10T15:59:00Z')), '2026-12-10');
});

test('new nutrition error codes have Chinese text', () => {
  for (const code of [
    'NUTRITION_REFERENCE_UNKNOWN',
    'MEAL_PORTION_EXCEEDS',
    'MEAL_NOT_ACTIVE',
    'MEAL_FIELD_MISMATCH',
    'MEAL_DATE_OUT_OF_RANGE',
    'NUTRITION_DISABLED',
  ])
    assert.match(errorText({ code, message: 'x' }), /[一-鿿]/, code);
});

test('a recommended portion reads as what it fills and which limits it passes', () => {
  const view = {
    fit: 0.42,
    coverage: '1',
    items: [
      { key: 'protein_g', kind: 'min', amount: '22.5', share: '30', ratio: '0.75' },
      { key: 'fiber_g', kind: 'min', amount: '0.4', share: '12.5', ratio: '0.03' },
      { key: 'vegetable_g', kind: 'min', amount: '300', share: '150', ratio: '2' },
      { key: 'sodium_mg', kind: 'max', amount: '900', share: '600', ratio: '1.5' },
      { key: 'energy_kcal', kind: 'max', amount: '450', share: '0', ratio: null },
    ],
  };
  // Under 10% is not worth a tag; a minimum never reads over 100%.
  assert.deepEqual(fitTags(view), ['补蛋白质 75%', '补蔬菜 100%', '钠偏高', '能量偏高']);
  assert.deepEqual(fitTags(view, true), ['补蛋白质 75%', '补蔬菜 100%', '钠偏高']);
  const none = { key: 'dairy_g', kind: 'min', amount: '0', share: '150', ratio: '0' };
  // A minimum the dish adds nothing to is left out of the sentence.
  assert.equal(
    fitLine({ ...view, items: [view.items[0], none, view.items[3], view.items[4]] }),
    '吃 1 份：蛋白质约 23 克，补上这顿该补的 75%；钠约 900 毫克，用掉这顿剩余额度的 150%；' +
      '能量约 450 千卡，这顿已没有剩余额度。',
  );
  assert.equal(
    fitLine({ ...view, items: [view.items[0]] }, false, ''),
    '蛋白质约 23 克，补上这顿该补的 75%。',
  );
  const within = { key: 'sodium_mg', kind: 'max', amount: '45', share: '600', ratio: '0.08' };
  assert.deepEqual(fitTags({ ...view, items: [within] }), []);
  const unknown = { fit: null, coverage: '0.5', items: view.items };
  assert.deepEqual(fitTags(unknown), ['营养数据不足']);
  assert.match(fitLine(unknown), /营养数据不足/);
  assert.deepEqual(fitTags(undefined), []);
  assert.match(gapStatusText('insufficient_data'), /数据不足/);
  assert.equal(gapStatusText('ok'), '');
});

test('the assistant meal card shows the server estimate, never a model number', () => {
  const food = {
    meal_slot: 'lunch',
    grams: '200',
    energy_kcal: '240',
    protein_g: '45',
    coverage: '1',
  };
  assert.deepEqual(mealPreviewText(food), [
    '午餐 · 吃 200 克',
    '能量约 240 千卡 · 蛋白质约 45 克 · 数据覆盖 100%',
  ]);
  assert.deepEqual(mealPreviewText(food, true)[1], '蛋白质约 45 克 · 数据覆盖 100%');
  const stock = {
    meal_slot: 'snack',
    quantity: '250.000',
    unit: 'ml',
    protein_g: '8.3',
    coverage: '1',
  };
  assert.equal(mealPreviewText(stock)[0], '加餐 · 吃 250 毫升，确认后从库存扣减');
  const cooked = { meal_slot: 'dinner', portion: '1.00', servings: 2, coverage: null };
  assert.equal(mealPreviewText(cooked)[0], '晚餐 · 吃 1 份（这次做了 2 人份）');
  assert.match(mealPreviewText(cooked)[1], /覆盖率未知/);
});
