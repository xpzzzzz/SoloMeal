import test from 'node:test';
import assert from 'node:assert/strict';
import {
  desktopContext,
  horizontalOverflow,
  launchBrowser,
  makeApi,
  mobileContext,
  openPage,
  reloadSignedIn,
  signIn,
  signUp,
  signOut,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';
const PASSWORD = 'cooking-fixture-2026';

export async function cookingFlow(url, context, username, { clock = true } = {}) {
  const page = await openPage(context, url),
    api = makeApi(url);
  await signUp(page, username, PASSWORD);
  const token = await api.signIn(username, PASSWORD);
  const item = (await api.call(token, '/ingredients', 'POST', { name: '做饭测试米', unit: 'g' }))
    .data.id;
  await api.call(token, '/inventory', 'POST', { ingredient_id: item, quantity: '300', unit: 'g' });
  const recipe = (
    await api.call(token, '/recipes', 'POST', {
      name: 'F3步骤米饭',
      servings: 1,
      minutes: 20,
      equipment: ['煮锅'],
      steps: ['洗米', '加水', '煮熟'],
      source: 'F3测试',
      ingredients: [{ ingredient_id: item, quantity: '80', unit: 'g' }],
    })
  ).data;
  await page.getByRole('button', { name: '刷新库存', exact: true }).click();
  await useTab(page, '我的菜谱');
  await page
    .locator('.recipe')
    .filter({ hasText: 'F3步骤米饭' })
    .getByRole('button', { name: '开始做饭', exact: true })
    .click();
  if (clock) {
    await page.clock.install();
    await page.clock.pauseAt(new Date(Date.now() + 1000));
  }
  await page.getByRole('button', { name: '开始做', exact: true }).click();
  // Amounts read like the inventory list: 80 g, not 80.000 g.
  await page.getByRole('button', { name: '全部用料', exact: true }).click();
  await page
    .locator('.cook-foods li')
    .filter({ hasText: '做饭测试米' })
    .getByText('80 克')
    .waitFor();
  if (clock) await page.clock.runFor(120000);
  await page.getByRole('button', { name: '暂停计时', exact: true }).click();
  if (clock) {
    await page.clock.runFor(300000);
    assert.match(await page.getByLabel('总计时').innerText(), /^02:/);
  }
  await page.getByRole('button', { name: '下一步', exact: true }).click();
  assert.equal((await api.call(token, '/cooking')).data.length, 0);
  assert.equal((await api.call(token, '/inventory')).data[0].quantity, '300.000');
  await reloadSignedIn(page, { waitUntil: 'domcontentloaded' });
  await page.getByRole('button', { name: '继续做', exact: true }).click();
  // Still paused, and still on the step it was left at.
  await page.getByRole('button', { name: '继续计时', exact: true }).waitFor();
  await page.getByRole('img', { name: '已完成 1 / 3 步' }).waitFor();
  await waitText(page, /第 2 \/ 3 步/);
  await page.getByRole('button', { name: '继续计时', exact: true }).click();
  if (clock) await page.clock.runFor(180000);
  await page.getByRole('button', { name: '做完了', exact: true }).click();
  if (clock)
    assert.equal(await page.getByLabel('实际耗时（分钟）', { exact: true }).inputValue(), '5');
  // Simulate a lost success response. The second request must replay the same operation.
  let dropped = false;
  const sent = [];
  await page.route('**/api/v1/cooking', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    sent.push({
      body: route.request().postDataJSON(),
      key: route.request().headers()['idempotency-key'],
    });
    if (!dropped) {
      dropped = true;
      await route.fetch();
      return route.abort('failed');
    }
    return route.continue();
  });
  await page.getByRole('button', { name: '确认做饭并扣库存', exact: true }).click();
  await waitText(page, /无法连接服务器/);
  await page.getByRole('button', { name: '重试同一次确认', exact: true }).click();
  await waitText(page, /修改用时/);
  // The success message stays up after the lists reload.
  await waitText(page, /已记录，库存同步更新/);
  assert.match(
    await page.locator('.history-row').first().innerText(),
    // The page clock runs a few minutes ahead, so a run at midnight may read 昨天.
    /(今天|昨天) \d\d:\d\d · 1 人份 · 已完成/,
    '用餐记录写出是什么时候做的',
  );
  assert.equal(sent.length, 2);
  assert.deepEqual(sent[0], sent[1]);
  let rows = (await api.call(token, '/cooking')).data;
  assert.equal(rows.length, 1);
  assert.equal(rows[0].duration_source, 'timer');
  assert.equal((await api.call(token, '/inventory')).data[0].quantity, '220.000');
  await page.getByRole('button', { name: '修改用时', exact: true }).click();
  await page.getByLabel('实际耗时（分钟，留空清除）').fill('12');
  await page.getByRole('button', { name: '保存用时', exact: true }).click();
  await waitText(page, /用时已保存/);
  rows = (await api.call(token, '/cooking')).data;
  assert.equal(rows[0].actual_minutes, 12);
  assert.equal(rows[0].duration_source, 'manual');
  assert.equal((await api.call(token, '/inventory')).data[0].quantity, '220.000');
  await page.getByRole('button', { name: '撤销并恢复食材' }).click();
  await waitText(page, /已撤销/);
  assert.equal((await api.call(token, '/inventory')).data[0].quantity, '300.000');
  assert.equal(await page.getByRole('button', { name: '修改用时', exact: true }).count(), 0);
  // Logout clears unfinished timer storage, while reload above did not.
  await useTab(page, '我的菜谱');
  await page
    .locator('.recipe')
    .filter({ hasText: 'F3步骤米饭' })
    .getByRole('button', { name: '开始做饭', exact: true })
    .click();
  await page.getByRole('button', { name: '开始做', exact: true }).click();
  assert.ok(
    (
      await page.evaluate(() =>
        Object.keys(localStorage).filter((k) => k.startsWith('solomeal:cooking:')),
      )
    ).length,
  );
  // Cooking fills a phone's screen, so signing out means stepping out of it first.
  await page.getByRole('button', { name: '退出，稍后继续', exact: true }).click();
  await signOut(page);
  assert.equal(
    (
      await page.evaluate(() =>
        Object.keys(localStorage).filter((k) => k.startsWith('solomeal:cooking:')),
      )
    ).length,
    0,
  );
  await signIn(page, username, PASSWORD);
  assert.equal(await page.getByRole('button', { name: '继续做', exact: true }).count(), 0);
  assert.deepEqual(page.problems, []);
  return { page, recipe, token };
}

if (!process.env.F3_PREVIEW_IMPORT)
  test('F3 desktop timer recovery, lost response replay, duration edit and undo', async () => {
    const server = await startFixture(0);
    let browser;
    try {
      browser = await launchBrowser();
      const context = await desktopContext(browser);
      await cookingFlow(server.url, context, 'f3_desktop');
    } finally {
      await browser?.close();
      await server.stop();
    }
  });
if (!process.env.F3_PREVIEW_IMPORT)
  test('F3 narrow screen pause and confirmation remain operable', async () => {
    const server = await startFixture(0);
    let browser;
    try {
      browser = await launchBrowser();
      const context = await mobileContext(browser);
      const { page } = await cookingFlow(server.url, context, 'f3_mobile', { clock: false });
      assert.ok((await horizontalOverflow(page)) <= 1);
    } finally {
      await browser?.close();
      await server.stop();
    }
  });
if (!process.env.F3_PREVIEW_IMPORT)
  test('F3 running refresh and recipe-version recovery preserve the draft', async () => {
    const server = await startFixture(0);
    let browser;
    try {
      browser = await launchBrowser();
      const context = await desktopContext(browser),
        page = await openPage(context, server.url),
        api = makeApi(server.url);
      await signUp(page, 'f3_recovery', PASSWORD);
      const token = await api.signIn('f3_recovery', PASSWORD);
      const item = (await api.call(token, '/ingredients', 'POST', { name: '测试面', unit: 'g' }))
        .data.id;
      const body = {
        name: '版本恢复面',
        servings: 1,
        minutes: 10,
        equipment: ['煮锅'],
        steps: ['煮面', '装盘'],
        source: 'F3测试',
        ingredients: [{ ingredient_id: item, quantity: '80', unit: 'g' }],
      };
      const r = (await api.call(token, '/recipes', 'POST', body)).data;
      await page.getByRole('button', { name: '刷新库存', exact: true }).click();
      await useTab(page, '我的菜谱');
      await page.getByRole('button', { name: '开始做饭', exact: true }).click();
      await page.clock.install();
      await page.clock.pauseAt(new Date(Date.now() + 1000));
      await page.getByRole('button', { name: '开始做', exact: true }).click();
      await page.getByRole('button', { name: '下一步', exact: true }).click();
      await page.clock.runFor(60000);
      await reloadSignedIn(page, { waitUntil: 'domcontentloaded' });
      await page.clock.runFor(60000);
      await page.getByRole('button', { name: '继续做', exact: true }).click();
      assert.match(await page.getByLabel('总计时').innerText(), /^02:/);
      await page.getByRole('button', { name: '做完了', exact: true }).click();
      await page.getByRole('button', { name: '不记录用时', exact: true }).click();
      await waitText(page, /库存里没有测试面，不扣。/);
      await api.call(token, '/inventory', 'POST', {
        ingredient_id: item,
        quantity: '300',
        unit: 'g',
      });
      await api.call(token, '/recipes/' + r.id, 'PUT', {
        ...body,
        steps: ['新版煮面', '装盘'],
        expected_version: r.version,
      });
      await page.getByRole('button', { name: '确认做饭并扣库存', exact: true }).click();
      await waitText(page, /记录已变化/);
      assert.equal((await api.call(token, '/cooking')).data.length, 0);
      await page.getByRole('img', { name: '已完成 1 / 2 步' }).waitFor();
      await page.getByRole('button', { name: '读取最新版菜谱供核对' }).click();
      await page
        .getByRole('button', { name: '已核对，使用新版继续（保留计时，重置步骤）' })
        .click();
      assert.match(await page.getByLabel('总计时').innerText(), /^02:/);
      await page.getByRole('button', { name: '确认做饭并扣库存', exact: true }).click();
      await waitText(page, /填写用时/);
      const rows = (await api.call(token, '/cooking')).data;
      assert.equal(rows.length, 1);
      assert.equal(rows[0].recipe.version, 2);
      assert.equal(rows[0].actual_minutes, null);
      assert.equal((await api.call(token, '/inventory')).data[0].quantity, '220.000');
      assert.deepEqual(page.problems, []);
    } finally {
      await browser?.close();
      await server.stop();
    }
  });
if (!process.env.F3_PREVIEW_IMPORT)
  test('F3 a small phone keeps the buttons in reach, and its back gesture leaves cooking', async () => {
    const server = await startFixture(0);
    let browser;
    try {
      browser = await launchBrowser();
      const context = await mobileContext(browser),
        page = await openPage(context, server.url),
        api = makeApi(server.url);
      await page.setViewportSize({ width: 320, height: 568 });
      await signUp(page, 'f3_small', PASSWORD);
      const token = await api.signIn('f3_small', PASSWORD);
      const names = [
        '牛腩',
        '番茄',
        '土豆',
        '胡萝卜',
        '洋葱',
        '生抽',
        '料酒',
        '食用油',
        '盐',
        '姜',
      ];
      const ingredients = [];
      for (const name of names)
        ingredients.push({
          ingredient_id: (await api.call(token, '/ingredients', 'POST', { name, unit: 'g' })).data
            .id,
          quantity: '10',
          unit: 'g',
        });
      await api.call(token, '/recipes', 'POST', {
        name: '番茄土豆胡萝卜洋葱炖牛腩',
        servings: 1,
        minutes: 90,
        equipment: ['砂锅'],
        steps: ['牛腩切块，冷水下锅，加姜和料酒，大火煮开后撇去浮沫，'.repeat(6) + '捞出', '装盘'],
        source: 'F3测试',
        ingredients,
      });
      await page.getByRole('button', { name: '刷新库存', exact: true }).click();
      await useTab(page, '我的菜谱');
      await page.getByRole('button', { name: '开始做饭', exact: true }).click();
      const inReach = async (name) => {
        const box = await page.getByRole('button', { name, exact: true }).boundingBox();
        assert.ok(box.y >= 0 && box.y + box.height <= 568, `${name} 在屏幕内`);
      };
      await inReach('先不做');
      await inReach('开始做');
      await page.getByRole('button', { name: '开始做', exact: true }).click();
      const stage = page.locator('.cook-stage');
      for (const listed of [false, true]) {
        if (listed) await page.getByRole('button', { name: '全部用料', exact: true }).click();
        assert.ok(await stage.evaluate((el) => el.scrollHeight > el.clientHeight));
        for (const name of ['退出，稍后继续', '暂停计时', '开启语音', '下一步'])
          await inReach(name);
        // The next view starts at its top, however far this one was scrolled.
        assert.equal(await stage.evaluate((el) => el.scrollTop), 0);
        await stage.evaluate((el) => (el.scrollTop = el.scrollHeight));
      }
      assert.ok((await horizontalOverflow(page)) <= 1);
      await page.goBack();
      await page.getByRole('button', { name: '继续做', exact: true }).click();
      await page.getByRole('button', { name: '做完了', exact: true }).click();
      await inReach('返回步骤');
      await inReach('确认做饭并扣库存');
      assert.deepEqual(page.problems, []);
    } finally {
      await browser?.close();
      await server.stop();
    }
  });
