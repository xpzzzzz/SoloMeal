import { clickAction } from './support.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  addKindAndBatch,
  desktopContext,
  launchBrowser,
  makeApi,
  openPage,
  openPreferences,
  reveal,
  shot,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

test('无可行菜谱和未知补购预算在页面解释；做完的方案照实记下，菜谱改过才要求更新', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await desktopContext(browser);
    const page = await openPage(context, server.url);
    const api = makeApi(server.url);
    await signUp(page, 'ui_planning_0914', 'planning-fixture-1');
    await addKindAndBatch(page, { name: '鸡蛋', quantity: '1', location: '冷藏' });
    const token = await api.signIn('ui_planning_0914', 'planning-fixture-1');
    const batch = (await api.call(token, '/inventory')).data[0];
    await useTab(page, '我的菜谱');
    const recipe = page.locator('details.panel').filter({ hasText: '添加自己的菜谱' });
    await recipe.locator('summary').click();
    await recipe.getByLabel('菜谱名称').fill('边界煮蛋');
    await recipe.getByLabel('厨具（逗号分隔）').fill('煮锅');
    await recipe.getByLabel('做法（每行一步）').fill('煮熟鸡蛋');
    await recipe.locator('select').selectOption({ label: '鸡蛋（个）' });
    await recipe.getByLabel('数量', { exact: true }).fill('2');
    await recipe.getByRole('button', { name: '保存菜谱' }).click();
    await page.locator('.recipe').getByRole('heading', { name: '边界煮蛋', exact: true }).waitFor();
    await page.getByRole('button', { name: '生成本餐推荐' }).click();
    await waitText(page, /没有符合条件的菜谱，请核对厨具、用时与忌口设置/);
    assert.equal(await page.getByRole('button', { name: '保存这餐方案' }).count(), 0);

    await openPreferences(page);
    await page.getByLabel('现有厨具（逗号分隔）').fill('煮锅');
    const saved = page.waitForResponse(
      (r) => r.url().endsWith('/me/preferences') && r.request().method() === 'PUT',
    );
    await page.getByRole('button', { name: '保存偏好' }).click();
    assert.equal((await saved).status(), 200);
    await useTab(page, '我的菜谱');
    await (await reveal(page.getByLabel('本次补购预算（元，可留空）'))).fill('10');
    await clickAction(page, '生成本餐推荐');
    await reveal(page.locator('.recommendation-card .card-why'));
    await waitText(page, /还没有这些食材的报价，估不出要花多少钱/);
    await clickAction(page, '保存这餐方案');
    await waitText(page, /已保存方案/);
    const modal = page.locator('.modal');
    const openDone = () => page.getByRole('button', { name: '确认做完', exact: true }).click();
    const confirmDone = () => modal.getByRole('button', { name: '确认做完', exact: true }).click();
    await openDone();
    await modal.getByText('鸡蛋只剩 1 个，会用完。').waitFor();
    await modal.getByRole('button', { name: '暂不记录' }).click();
    assert.deepEqual((await api.call(token, '/cooking')).data, []);
    assert.equal(Number((await api.call(token, '/inventory')).data[0].quantity), 1);

    await useTab(page, '食材库存');
    const editor = page.locator('details.panel').filter({ hasText: '盘点、编辑与归档批次' });
    await editor.locator('summary').click();
    await editor.getByLabel('需要编辑的批次').selectOption(batch.id);
    await editor.getByLabel(/实际剩余数量/).fill('4');
    await editor.getByRole('button', { name: '保存批次', exact: true }).click();
    await waitText(page, /批次已保存/);
    // The recipe changed after the plan was saved, so the plan no longer says what was cooked.
    const saved1 = (await api.call(token, '/recipes')).data[0];
    const edited = await api.call(token, '/recipes/' + saved1.id, 'PUT', {
      name: saved1.name,
      servings: saved1.servings,
      minutes: saved1.minutes,
      equipment: saved1.equipment,
      steps: ['煮熟鸡蛋', '过凉水'],
      source: saved1.source,
      ingredients: [{ ingredient_id: batch.ingredient_id, quantity: '2', unit: 'piece' }],
      expected_version: saved1.version,
    });
    assert.equal(edited.status, 200);
    await useTab(page, '我的菜谱');
    await openDone();
    await confirmDone();
    await waitText(page, /方案已过期：菜谱、库存、日期或偏好有变化，请更新方案后再确认/);
    assert.deepEqual((await api.call(token, '/cooking')).data, []);
    assert.equal(Number((await api.call(token, '/inventory')).data[0].quantity), 4);
    assert.equal((await api.call(token, '/plans')).data[0].status, 'pending');
    await shot(page, 'planning-stale-confirmation.png');
    await modal.getByRole('button', { name: '暂不记录' }).click();
    await clickAction(page, '按当前库存更新');
    await waitText(page, /方案已按最新库存更新/);

    // Stock moved on after the plan was saved and its budget is still unknown. The meal is made
    // all the same, so it is recorded as it was.
    const now = (await api.call(token, '/inventory')).data[0];
    await api.call(token, '/inventory/' + now.id, 'PATCH', {
      quantity: '3',
      location: now.location,
      expires_on: now.expires_on,
      expiry_source: now.expiry_source,
      expected_version: now.version,
    });
    await openDone();
    await confirmDone();
    await waitText(page, /已记录，库存同步更新/);
    assert.equal((await api.call(token, '/cooking')).data.length, 1);
    assert.equal(Number((await api.call(token, '/inventory')).data[0].quantity), 1);
    assert.equal((await api.call(token, '/plans')).data[0].status, 'completed');
    assert.deepEqual(page.problems, []);
    await context.close();
  } finally {
    await browser?.close();
    await server.stop();
  }
});
