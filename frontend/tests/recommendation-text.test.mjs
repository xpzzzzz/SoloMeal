import test from 'node:test';
import assert from 'node:assert/strict';
import {
  emptyView,
  equipmentButton,
  priceLine,
  reasonLine,
  remainingText,
  stockLine,
  withEquipment,
} from '../.test-build/recommendationText.js';

test('an empty kitchen is told it has no recipes, not to check its settings', () => {
  const view = emptyView({ candidates: [], rejected: [], rejection_counts: {} });
  assert.equal(view.noRecipes, true);
  assert.deepEqual(view.reasons, []);
  assert.equal(view.overlap, false);
});

test('missing tools are gathered from every rejected recipe, the most needed first', () => {
  const view = emptyView({
    rejected: [
      { recipe_id: '1', reasons: ['MISSING_EQUIPMENT'], missing_equipment: ['煮锅'] },
      { recipe_id: '2', reasons: ['MISSING_EQUIPMENT'], missing_equipment: ['炒锅'] },
      { recipe_id: '3', reasons: ['MISSING_EQUIPMENT'], missing_equipment: [' 炒锅 ', 'Oven'] },
      { recipe_id: '4', reasons: ['MISSING_EQUIPMENT'], missing_equipment: ['oven'] },
    ],
    rejection_counts: { TIME_LIMIT: 0, MISSING_EQUIPMENT: 4 },
  });
  assert.equal(view.noRecipes, false);
  assert.deepEqual(view.missingEquipment, ['Oven', '炒锅', '煮锅']);
  assert.deepEqual(view.reasons, ['缺少厨具：4道']);
  assert.equal(view.overlap, false, '只有一种原因时不提示数量不可相加');
  const both = emptyView({
    rejected: [{ recipe_id: '1', reasons: ['TIME_LIMIT', 'EXCLUDED_INGREDIENT'] }],
    rejection_counts: { TIME_LIMIT: 1, EXCLUDED_INGREDIENT: 1 },
  });
  assert.deepEqual(both.reasons, ['超出用时上限：1道', '含排除食材：1道']);
  assert.equal(both.overlap, true);
  assert.deepEqual(both.missingEquipment, []);
});

test('the equipment button names a short list and adds only what is new', () => {
  assert.equal(equipmentButton(['炒锅', '煮锅']), '我有炒锅、煮锅');
  assert.equal(equipmentButton(['炒锅', '煮锅', '烤箱', '蒸锅']), '这4样厨具我都有');
  assert.deepEqual(withEquipment(['炒锅', 'Oven'], ['oven', '煮锅']), ['炒锅', 'Oven', '煮锅']);
});

test('the last line of a card never claims a penalty that was not applied', () => {
  const card = (over) => ({
    shopping: [{}],
    can_cook_now: false,
    score_components: { expiry_coverage: 0, recent_repetitions: 0 },
    ...over,
  });
  assert.equal(reasonLine(card({}), 'default'), '最近7天没做过');
  assert.equal(
    reasonLine(
      card({ score_components: { expiry_coverage: 0, recent_repetitions: 2 } }),
      'default',
    ),
    '最近7天做过2次，排序稍往后放',
  );
  assert.equal(
    reasonLine(card({ can_cook_now: true, shopping: [] }), 'default'),
    '当前食材已满足本餐用量',
  );
  assert.equal(
    reasonLine(
      card({ score_components: { expiry_coverage: 0.5, recent_repetitions: 0 } }),
      'default',
    ),
    '能用上快到期的食材，约占用量的50%',
  );
  assert.equal(reasonLine(card({}), 'less_shopping'), '缺口共1种，优先减少采购种类');
  assert.equal(
    reasonLine(card({ can_cook_now: true, shopping: [] }), 'less_shopping'),
    '当前食材已满足本餐用量',
    '不缺东西时不说「缺口共0种」',
  );
});

test('the count of cards not shown is left out when there are none', () => {
  assert.equal(remainingText(3, 3), '');
  assert.equal(remainingText(2, 2), '');
  assert.equal(remainingText(3, 5), '还有2道符合条件，点「换一道」会换上来。');
});

test('a card says how many ingredients are at home and what buying the rest costs', () => {
  const recipe = {
    ingredients: [
      { name: '番茄', optional: false },
      { name: '鸡蛋', optional: false },
      { name: '干面条', optional: false },
      { name: '葱', optional: true },
    ],
  };
  const card = (over) => ({ recipe, include_optional: false, can_cook_now: false, ...over });
  assert.equal(stockLine(card({ can_cook_now: true, shopping: [] })), '', '都齐了由下一行说');
  assert.equal(
    stockLine(card({ shopping: [{}], missing_ingredient_count: 1 })),
    '3样食材家里有2样够用',
  );
  assert.equal(
    stockLine(card({ include_optional: true, shopping: [{}], missing_ingredient_count: 1 })),
    '4样食材家里有3样够用',
  );
  assert.equal(
    stockLine(card({ shopping: [{}, {}, {}], missing_ingredient_count: 3 })),
    '3样食材家里都不够',
  );
  assert.equal(priceLine(card({ shopping: [] })), '');
  assert.equal(
    priceLine(card({ shopping: [{}], price_complete: true, known_purchase_cost: '6.50' })),
    '买齐约 ¥6.50',
  );
  assert.equal(
    priceLine(card({ shopping: [{}, {}], price_complete: false, known_purchase_cost: '3.00' })),
    '已知至少 ¥3.00，还有食材没有报价',
  );
  assert.equal(
    priceLine(card({ shopping: [{}], price_complete: false, known_purchase_cost: '0' })),
    '还没有这些食材的报价，估不出要花多少钱',
  );
});
