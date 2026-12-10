import test from 'node:test';
import assert from 'node:assert/strict';
import {
  amountText,
  coverageText,
  enoughData,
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
  ])
    assert.match(errorText({ code, message: 'x' }), /[一-鿿]/, code);
});
