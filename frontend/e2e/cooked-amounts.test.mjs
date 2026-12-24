import test from 'node:test';
import assert from 'node:assert/strict';
import {
  clickAction,
  desktopContext,
  horizontalOverflow,
  launchBrowser,
  makeApi,
  mobileContext,
  openPage,
  shot,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

const PASSWORD = 'amounts-fixture-2026';

// A recipe lists its ingredients in no particular order.
const short = (a, b) => new RegExp(`库存里还差(${a}、${b}|${b}、${a})。`);

// A kitchen the way it really is: a bit short of one food, one never entered, one bought twice.
async function kitchen(api, username) {
  const token = await api.signIn(username, PASSWORD);
  const kind = async (name, unit, is_staple = false) =>
    (await api.call(token, '/ingredients', 'POST', { name, unit, is_staple })).data.id;
  const [tomato, noodle, egg, oil] = [
    await kind('番茄', 'g'),
    await kind('干面条', 'g'),
    await kind('鸡蛋', 'piece'),
    await kind('食用油', 'ml', true),
  ];
  const buy = (ingredient_id, quantity, unit) =>
    api.call(token, '/inventory', 'POST', { ingredient_id, quantity, unit });
  await buy(tomato, '140', 'g');
  await buy(egg, '6', 'piece');
  const recipe = await api.call(token, '/recipes', 'POST', {
    name: '番茄鸡蛋面',
    servings: 1,
    minutes: 15,
    equipment: ['炒锅'],
    steps: ['炒番茄鸡蛋', '下面条'],
    source: '实际用量测试',
    ingredients: [
      { ingredient_id: tomato, quantity: '150', unit: 'g' },
      { ingredient_id: noodle, quantity: '100', unit: 'g' },
      { ingredient_id: egg, quantity: '2', unit: 'piece' },
      { ingredient_id: oil, quantity: '10', unit: 'ml' },
    ],
  });
  assert.equal(recipe.status, 201);
  const stock = async () =>
    Object.fromEntries(
      (await api.call(token, '/inventory')).data.map((b) => [b.name, Number(b.quantity)]),
    );
  return { token, stock };
}

test('差一点料也能记下这顿：开始前提示缺什么，结束时改实际用量，用完的收起，撤销后还回', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const page = await openPage(await desktopContext(browser), server.url);
    const api = makeApi(server.url);
    await signUp(page, 'cooked_short', PASSWORD);
    const { stock } = await kitchen(api, 'cooked_short');
    await page.getByRole('button', { name: '刷新库存', exact: true }).click();
    await useTab(page, '我的菜谱');
    await page.getByRole('button', { name: '开始做饭', exact: true }).click();
    const cooking = page.locator('.cooking-mode');
    // Oil is a staple: never entered, never nagged about.
    await cooking.getByText(short('番茄 10 克', '干面条 100 克')).waitFor();
    await cooking.getByRole('button', { name: '加入采购组合' }).waitFor();
    await cooking.getByLabel('做饭人数').fill('2');
    await cooking.getByText(short('番茄 160 克', '干面条 200 克')).waitFor();
    await cooking.getByLabel('做饭人数').fill('1');
    await shot(page, 'cooked-amounts-start.png');
    await cooking.getByRole('button', { name: '开始做', exact: true }).click();
    await cooking.getByRole('button', { name: '做完了', exact: true }).click();
    await cooking.getByText('番茄只剩 140 克，会用完。库存里没有干面条，不扣。').waitFor();
    // Everything stays folded until someone wants to change an amount.
    assert.equal(await cooking.getByLabel('鸡蛋（个）').isVisible(), false);
    await cooking.getByText('改实际用量').click();
    assert.equal(await cooking.getByLabel('番茄（克）').inputValue(), '150');
    await cooking.getByLabel('鸡蛋（个）').fill('3');
    await shot(page, 'cooked-amounts-end.png');
    await cooking.getByRole('button', { name: '确认做饭并扣库存', exact: true }).click();
    await waitText(page, /已记录，库存同步更新/);
    assert.deepEqual(await stock(), { 番茄: 0, 鸡蛋: 3 });

    // What is used up is off the shelf, and can still be put right in the editor.
    await useTab(page, '食材库存');
    await page.locator('.stock-tile', { hasText: '鸡蛋' }).waitFor();
    assert.equal(await page.locator('.stock-tile', { hasText: '番茄' }).count(), 0);
    assert.equal(
      await page.locator('optgroup[label="已用完"] option', { hasText: '番茄' }).count(),
      1,
    );
    await useTab(page, '用餐记录');
    await page.getByRole('button', { name: '撤销并恢复食材' }).click();
    await waitText(page, /已撤销/);
    assert.deepEqual(await stock(), { 番茄: 140, 鸡蛋: 6 });
    await useTab(page, '食材库存');
    await page.locator('.stock-tile', { hasText: '番茄' }).getByText('140 克').waitFor();
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

test('缺的料可以从开始页直接加入采购组合', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const page = await openPage(await desktopContext(browser), server.url);
    const api = makeApi(server.url);
    await signUp(page, 'cooked_shop', PASSWORD);
    await kitchen(api, 'cooked_shop');
    await page.getByRole('button', { name: '刷新库存', exact: true }).click();
    await useTab(page, '我的菜谱');
    await page.getByRole('button', { name: '开始做饭', exact: true }).click();
    const cooking = page.locator('.cooking-mode');
    await cooking.getByLabel('做饭人数').fill('2');
    await cooking.getByRole('button', { name: '加入采购组合' }).click();
    await waitText(page, /已加入采购组合/);
    await cooking.waitFor({ state: 'detached' });
    const basket = page.locator('section', { hasText: '番茄鸡蛋面' }).first();
    await basket.waitFor();
    assert.equal(await page.getByLabel('人数 · 番茄鸡蛋面').inputValue(), '2');
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

test('手机上直接记录做完：看不清的用量先问清楚，断网重试不会扣两次', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const page = await openPage(await mobileContext(browser), server.url);
    const api = makeApi(server.url);
    await signUp(page, 'cooked_phone', PASSWORD);
    const { token, stock } = await kitchen(api, 'cooked_phone');
    await page.getByRole('button', { name: '刷新库存', exact: true }).click();
    await useTab(page, '我的菜谱');
    await clickAction(page.locator('.recipe'), '记录做完这道菜');
    const modal = page.locator('.modal');
    const confirm = modal.getByRole('button', { name: '确认做完', exact: true });
    await modal.getByText('番茄只剩 140 克，会用完。库存里没有干面条，不扣。').waitFor();
    await modal.getByText('改实际用量').tap();
    await modal.getByLabel('番茄（克）').fill('');
    await modal.getByText('「番茄」用了多少？请填数字，没用就填 0。').waitFor();
    assert.equal(await confirm.isDisabled(), true);
    await modal.getByLabel('番茄（克）').fill('100');
    await modal.getByLabel('干面条（克）').fill('0');
    await modal.getByText('会用完').waitFor({ state: 'detached' });
    assert.ok((await horizontalOverflow(page)) <= 1);
    await shot(page, 'cooked-amounts-phone.png');

    const sent = [];
    await page.route('**/api/v1/cooking', async (route) => {
      if (route.request().method() !== 'POST') return route.continue();
      sent.push({
        body: route.request().postDataJSON(),
        key: route.request().headers()['idempotency-key'],
      });
      if (sent.length > 1) return route.continue();
      await route.fetch();
      return route.abort('failed');
    });
    await confirm.tap();
    await modal.getByText(/无法连接服务器/).waitFor();
    // The first request may well have arrived, so the retry must not say anything else.
    assert.equal(await modal.getByLabel('番茄（克）').isDisabled(), true);
    await confirm.tap();
    await waitText(page, /已记录，库存同步更新/);
    assert.equal(sent.length, 2);
    assert.deepEqual(sent[0], sent[1]);
    assert.equal((await api.call(token, '/cooking')).data.length, 1);
    assert.deepEqual(await stock(), { 番茄: 40, 鸡蛋: 4 });
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
