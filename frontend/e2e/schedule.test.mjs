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
  signIn,
  signUp,
  startFixture,
  testDate,
  useTab,
  waitText,
} from './support.mjs';

const PASSWORD = 'schedule-fixture-1';

test('跟助手说一句就排好几天的饭，确认后在今天页做、改、买', async () => {
  // Three dinners start with today's only while there is still time to cook it.
  const server = await startFixture(0, { noon: true });
  let browser;
  try {
    browser = await launchBrowser();
    const context = await mobileContext(browser);
    const page = await openPage(context, server.url);
    await signUp(page, 'ui_schedule_1224', PASSWORD, { starter: true });
    const api = makeApi(server.url),
      token = await api.signIn('ui_schedule_1224', PASSWORD);
    const read = async (path) => (await api.call(token, path)).data;
    const foods = Object.fromEntries((await read('/ingredients')).map((i) => [i.name, i]));
    for (const [name, quantity] of [
      ['番茄', '400'],
      ['鸡蛋', '6'],
    ])
      await api.call(token, '/inventory', 'POST', {
        ingredient_id: foods[name].id,
        quantity,
        unit: foods[name].unit,
        expires_on: testDate(2),
        expiry_source: 'user',
      });

    // Nothing is arranged yet, so the home page only offers to do it.
    const panel = page.locator('.home-schedule');
    await panel.getByRole('button', { name: '说说想怎么吃，让助手排' }).click();
    const ask = async (text) => {
      await page.getByLabel('想安排怎样的一餐？').fill(text);
      await page.getByRole('button', { name: '发送', exact: true }).click();
    };
    await ask('测试安排接下来三天的晚饭');
    const draft = page.locator('.schedule-draft');
    const rows = draft.locator('.arranged-meals > li');
    await rows.nth(2).waitFor();
    assert.equal(await rows.count(), 3);
    await waitText(page, /排好了3顿/);
    assert.doesNotMatch(await page.locator('.chat-conversation').innerText(), /还没有保存，点/);
    assert.equal((await read('/schedule')).version, 0, '点确认之前什么都没有保存');
    assert.equal(await horizontalOverflow(page), 0);
    await draft.scrollIntoViewIfNeeded();
    await shot(page, 'schedule-draft-mobile.png');

    await draft.getByRole('button', { name: '就这么安排', exact: true }).click();
    await waitText(page, /安排好了。/);
    await draft.getByRole('button', { name: '去「今天」看' }).click();
    const meals = panel.locator('.arranged-meals > li');
    await meals.nth(2).waitFor();
    assert.equal(
      await panel.getByRole('button', { name: '开始做饭' }).count(),
      1,
      '只有今天的能开始做',
    );
    assert.equal(await horizontalOverflow(page), 0);
    await shot(page, 'schedule-home-mobile.png');

    // Another dish, once more, and then agreed to; the other two meals stay.
    const before = (await read('/schedule')).meals.map((m) => m.dishes[0].name);
    const tomorrow = meals.nth(1);
    await tomorrow.locator('.more-actions > summary').click();
    await tomorrow.getByRole('button', { name: '换一道', exact: true }).click();
    await panel.getByRole('heading', { name: '改成这样？' }).waitFor();
    const second = () => panel.locator('.arranged-meals > li').nth(1).locator('b').innerText();
    const first = await second();
    assert.notEqual(first, before[1]);
    await panel.getByRole('button', { name: '再换一道', exact: true }).click();
    await page.waitForFunction(
      (old) =>
        document.querySelectorAll('.home-schedule .arranged-meals > li b')[1]?.textContent !== old,
      first,
    );
    const chosen = await second();
    assert.ok(![first, before[1]].includes(chosen), '换过的不再出现');
    await shot(page, 'schedule-swap-mobile.png');
    await panel.getByRole('button', { name: '就这么安排', exact: true }).click();
    await panel.getByRole('heading', { name: '这几天吃什么' }).waitFor();
    const after = await read('/schedule');
    assert.deepEqual(
      after.meals.map((m) => m.dishes[0].name),
      [before[0], chosen, before[2]],
    );
    assert.equal(after.version, 2);

    // A meal that is off, then changing one's mind about the change.
    await clickAction(meals.nth(2), '这顿不做了');
    await panel.getByText('不做了：后天晚饭').waitFor();
    await panel.getByRole('button', { name: '算了', exact: true }).click();
    assert.equal(await meals.count(), 3);
    await clickAction(meals.nth(2), '这顿不做了');
    await panel.getByRole('button', { name: '就这么安排', exact: true }).click();
    await panel.getByRole('heading', { name: '这几天吃什么' }).waitFor();
    await meals.nth(2).waitFor({ state: 'detached' });

    // One list for everything that is missing, made once.
    await panel.getByRole('button', { name: '生成采购清单' }).click();
    await page.locator('.purchase-editor').waitFor();
    await waitText(page, /这几天的饭/);
    assert.equal((await read('/shopping')).length, 1);
    await page.getByRole('navigation', { name: '主导航' }).getByRole('button').first().click();
    await panel.getByRole('button', { name: '看采购清单' }).waitFor();

    // The conversation goes on from what is saved now, not from an old draft.
    await panel.getByRole('button', { name: '跟助手改' }).click();
    await ask('测试安排换明天那顿');
    await draft.locator('li[data-change="changed"]').waitFor();
    await waitText(page, /改好了：明天晚饭换成/);
    assert.equal(await draft.locator('li[data-change="kept"]').count(), 1);
    assert.deepEqual(page.problems, []);
    await context.close();

    // What the page asks when a meal was missed; the server's side of it is covered by pytest.
    const desktop = await desktopContext(browser);
    const wide = await openPage(desktop, server.url);
    await wide.route('**/api/v1/schedule', async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const response = await route.fetch(),
        body = await response.json();
      const [meal] = body.meals;
      body.meals.unshift({
        ...meal,
        date: testDate(-1),
        dishes: [{ ...meal.dishes[0], name: '红烧肉', state: 'missed' }],
      });
      await route.fulfill({ response, json: body });
    });
    await signIn(wide, 'ui_schedule_1224', PASSWORD);
    const board = wide.locator('.home-schedule');
    await board.getByText('昨天晚饭的红烧肉没做').waitFor();
    await board.getByRole('button', { name: '往后顺延' }).waitFor();
    await shot(wide, 'schedule-missed-desktop.png');
    const saved = wide.waitForRequest(
      (r) => r.method() === 'POST' && r.url().endsWith('/api/v1/schedule'),
    );
    await board.getByRole('button', { name: '不做了', exact: true }).click();
    const sent = (await saved).postDataJSON();
    assert.equal(sent.clear_missed, true);
    assert.equal(sent.meals.length, 2);
    await board.getByText('昨天晚饭的红烧肉没做').waitFor({ state: 'detached' });
    assert.deepEqual(wide.problems, []);
    await desktop.close();
  } finally {
    await browser?.close();
    await server.stop();
  }
});

test('两个人的晚饭是两道菜配米饭，早饭像早饭，开始做时按每道菜的份数', async () => {
  const server = await startFixture(0, { noon: true });
  let browser;
  try {
    browser = await launchBrowser();
    const page = await openPage(await mobileContext(browser), server.url);
    await signUp(page, 'ui_schedule_two', PASSWORD, { starter: true });
    const api = makeApi(server.url),
      token = await api.signIn('ui_schedule_two', PASSWORD);
    const read = async (path) => (await api.call(token, path)).data;
    const foods = Object.fromEntries((await read('/ingredients')).map((i) => [i.name, i]));
    // Enough for the dishes; of the rice there are 100 g, and two people eat 150 g.
    for (const [name, quantity] of [
      ['番茄', '900'],
      ['鸡蛋', '10'],
      ['西兰花', '600'],
      ['猪里脊', '300'],
      ['青椒', '300'],
      ['大米', '100'],
    ])
      await api.call(token, '/inventory', 'POST', {
        ingredient_id: foods[name].id,
        quantity,
        unit: foods[name].unit,
        expires_on: testDate(5),
        expiry_source: 'user',
      });
    const panel = page.locator('.home-schedule');
    await panel.getByRole('button', { name: '说说想怎么吃，让助手排' }).click();
    await page.getByLabel('想安排怎样的一餐？').fill('测试安排两个人今晚和明早');
    await page.getByRole('button', { name: '发送', exact: true }).click();
    const draft = page.locator('.schedule-draft');
    const rows = draft.locator('.arranged-meals > li');
    await rows.nth(1).waitFor();
    const [dinner, breakfast] = [rows.nth(0), rows.nth(1)];
    assert.equal(await dinner.locator('.arranged-dish').count(), 2);
    assert.equal(await dinner.locator('.arranged-rice').innerText(), '配米饭，大米不够');
    assert.match(
      await breakfast.locator('b').first().innerText(),
      /粥|面|饼|吐司|三明治|疙瘩|蛋|玉米|红薯/,
    );
    assert.equal(await breakfast.locator('.arranged-rice').count(), 0);
    await waitText(page, /配米饭/);
    assert.equal(await horizontalOverflow(page), 0);
    await draft.scrollIntoViewIfNeeded();
    await shot(page, 'schedule-two-mobile.png');

    await draft.getByRole('button', { name: '就这么安排', exact: true }).click();
    await draft.getByRole('button', { name: '去「今天」看' }).click();
    await panel.locator('.arranged-meals > li').nth(1).waitFor();
    assert.equal(await panel.locator('.arranged-rice').innerText(), '配米饭，大米不够');
    await shot(page, 'schedule-two-home-mobile.png');
    const [tonight] = (await read('/schedule')).meals;
    assert.deepEqual([tonight.servings, tonight.portion, tonight.dishes.length], [2, 1, 2]);

    // Two dishes for two people: each of them is cooked as one serving.
    await panel.getByRole('button', { name: '开始做饭' }).first().click();
    const portions = page.locator('.cook-servings input');
    await portions.waitFor();
    assert.equal(await portions.inputValue(), '1');
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

test('没有助手时，今天页不提安排几天的饭', async () => {
  const server = await startFixture(0, { noModel: true });
  let browser;
  try {
    browser = await launchBrowser();
    const page = await openPage(await mobileContext(browser), server.url);
    await signUp(page, 'ui_schedule_off', PASSWORD, { starter: true });
    await page.locator('.home-recommendations .recommendation-card').first().waitFor();
    assert.equal(await page.locator('.home-schedule').count(), 0);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
