// The nutrition assistant stays out of sight until it is turned on; then a meal logged from the
// reference library shows up against the day's targets, and the home page gets its block.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  clickAction,
  desktopContext,
  horizontalOverflow,
  launchBrowser,
  makeApi,
  openPage,
  openPreferences,
  reveal,
  signIn,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

test('打开营养助手后记一餐，营养页和首页显示关注项', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await desktopContext(browser);
    const page = await openPage(context, server.url);
    await signUp(page, 'ui_nutrition_1210', 'nutrition-fixture-1');
    const primary = page.getByRole('navigation', { name: '主导航' });
    // Off by default, but still findable: the page explains it and turns it on in one press.
    assert.equal(await page.locator('.home-nutrition').count(), 0, '关着时首页没有营养块');
    await useTab(page, '营养');
    assert.match(page.url(), /#\/nutrition$/);
    const intro = page.locator('.nutrition-intro');
    await intro.getByRole('heading', { name: '营养助手还没打开' }).waitFor();
    await intro.getByRole('button', { name: '打开营养助手' }).click();
    await waitText(page, /这一天还没有记录/);
    // An empty day lists the targets as not started, not as short of data.
    const untouched = page.locator('.nutrition-targets').first();
    assert.match(await untouched.innerText(), /还没记录/);
    assert.doesNotMatch(await untouched.innerText(), /数据不足|已吃/);
    // On a phone the fifth page still fits on the one row of tabs.
    await page.setViewportSize({ width: 390, height: 844 });
    const tops = await primary
      .getByRole('button')
      .evaluateAll((buttons) => buttons.map((b) => Math.round(b.getBoundingClientRect().top)));
    assert.equal(tops.length, 5);
    assert.equal(new Set(tops).size, 1, `手机上主导航应在同一行：${tops.join(',')}`);
    assert.equal(await horizontalOverflow(page), 0, '五个入口不应撑出横向滚动');
    await page.setViewportSize({ width: 1280, height: 900 });

    const form = page.locator('.meal-log-form');
    await form.getByRole('tab', { name: '参考食物' }).click();
    await form.getByLabel('餐次').selectOption('lunch');
    await form.getByLabel('搜索参考食物').fill('鸡胸');
    await form.getByLabel('选择食物').selectOption('chicken-breast');
    await form.getByLabel('吃了多少克（可食部分）').fill('200');
    await form.getByRole('button', { name: '记下这一餐' }).click();
    await waitText(page, /鸡胸肉/);
    const protein = page.locator('.nutrition-targets li', { hasText: '蛋白质' }).first();
    // 200 g x 22.5 g per 100 g of a 60 g minimum
    await protein.getByText('已吃 约 45 克，还差 约 15 克').waitFor();
    assert.equal(await protein.locator('.tag').textContent(), '接近');

    await primary.getByRole('button', { name: '今天', exact: true }).click();
    // One line per target on the home page: what is still short, not the arithmetic behind it.
    const block = page.locator('.home-nutrition');
    const short = block.locator('.nutrition-brief li', { hasText: '蛋白质' });
    await short.getByText('还差 约 15 克', { exact: true }).waitFor();
    assert.doesNotMatch(await block.innerText(), /数据覆盖|已吃/);

    // Turned off again in the settings, the page goes back to its introduction.
    await openPreferences(page);
    const settings = page.locator('.nutrition-settings');
    assert.equal(await settings.getByLabel('打开营养助手').isChecked(), true);
    await settings.getByText('打开营养助手').click();
    await settings.getByRole('button', { name: '保存营养目标' }).click();
    await waitText(page, /营养目标已保存/);
    await useTab(page, '营养');
    await intro.getByRole('heading', { name: '营养助手还没打开' }).waitFor();
    assert.equal(page.problems.length, 0, `页面不应出现未捕获异常：${page.problems.join('; ')}`);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

// P2: the 补营养 scene scores dishes by what this meal still needs, "再加一样" offers something
// at home that needs no cooking, and the assistant can only log a meal once the user confirms it.
test('补营养推荐、再加一样和助手记一餐', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    const api = makeApi(server.url);
    const user = 'ui_nutrition_p2_1210';
    const password = 'nutrition-fixture-2';
    const token = await api.signIn(user, password);
    const call = async (path, method, body) => {
      const response = await api.call(token, path, method, body);
      assert.ok(
        response.status < 300,
        `${method || 'GET'} ${path}: ${JSON.stringify(response.data)}`,
      );
      return response.data;
    };
    // Dairy keeps the scene independent of the hour: a dish of chicken never fills it.
    await call('/nutrition/profile', 'PUT', {
      enabled: true,
      template: 'custom',
      focus: ['protein_g', 'dairy_g'],
      targets: { protein_g: { kind: 'min', value: '60' }, dairy_g: { kind: 'min', value: '300' } },
      expected_version: 0,
    });
    await call('/me/preferences', 'PUT', {
      equipment: ['锅'],
      excluded_ingredients: [],
      default_servings: 1,
      max_minutes: 45,
    });
    const ids = {};
    for (const [name, unit, quantity] of [
      ['鸡胸肉', 'g', '500'],
      ['牛奶', 'ml', '1000'],
      ['神秘零食', 'g', '200'],
    ]) {
      ids[name] = (await call('/ingredients', 'POST', { name, unit })).id;
      await call('/inventory', 'POST', { ingredient_id: ids[name], quantity, unit });
    }
    for (const [name, item] of [
      ['神秘小菜', '神秘零食'],
      ['白灼鸡胸', '鸡胸肉'],
    ])
      await call('/recipes', 'POST', {
        name,
        servings: 1,
        minutes: 10,
        equipment: ['锅'],
        steps: ['仅用于界面测试'],
        source: 'P2 fixture',
        ingredients: [{ ingredient_id: ids[item], quantity: '100', unit: 'g' }],
      });

    browser = await launchBrowser();
    const context = await desktopContext(browser);
    const page = await openPage(context, server.url);
    await signIn(page, user, password);
    await useTab(page, '我的菜谱');
    const panel = page.locator('.recommendation-panel');
    await page.getByLabel('推荐场景').selectOption('nutrition');
    await panel.getByText(/按今天还差的关注项给菜加分/).waitFor();
    const response = page.waitForResponse(
      (r) => r.url().endsWith('/recommendations') && r.request().method() === 'POST',
    );
    await panel.getByRole('button', { name: '生成本餐推荐', exact: true }).click();
    const data = await (await response).json();
    assert.equal(data.nutrition.status, 'ok');
    assert.deepEqual(
      data.candidates.map((c) => [c.recipe.name, c.score_components.nutrition_fit > 0]),
      [
        ['白灼鸡胸', true],
        ['神秘小菜', false],
      ],
    );
    const cards = panel.locator('.recommendation-card');
    const chicken = cards.filter({ hasText: '白灼鸡胸' });
    await chicken.locator('.card-tags .tag', { hasText: /^补蛋白质$/ }).waitFor();
    await reveal(chicken.locator('.card-why'));
    await chicken.getByText(/^吃 1 份：蛋白质约 \d+ 克，补上这顿该补的 \d+%/).waitFor();
    // "Not enough data" is no reason to cook a dish: it is explained, not shown as a tag.
    const snack = cards.filter({ hasText: '神秘小菜' });
    assert.equal(await snack.locator('.card-tags').count(), 0);
    await reveal(snack.locator('.card-why'));
    await snack.getByText('这道菜的营养数据不足，没有参与营养评分。', { exact: true }).waitFor();

    await clickAction(chicken, '再加一样');
    const addons = panel.locator('.nutrition-addons');
    const milk = addons.locator('li', { hasText: '牛奶 250 毫升' });
    await milk.locator('.tag', { hasText: /^补奶类 \d+%$/ }).waitFor();
    // Chicken is not eaten raw, and the snack has no data: neither is offered.
    assert.equal(await addons.locator('li').count(), 1);
    await milk.getByRole('button', { name: '吃了' }).click();
    await addons.getByText('已记下吃了 250 毫升牛奶，库存已扣减。').waitFor();
    const stock = await call('/inventory');
    assert.equal(Number(stock.find((b) => b.ingredient_id === ids['牛奶']).quantity), 750);
    // The cards keep their order; the panel says the scores predate this meal.
    await panel.getByText(/^刚记了一餐/).waitFor();

    // Cooking the recommended dish offers to log the serving, so the next gap knows about it.
    await chicken.getByRole('button', { name: '开始做饭', exact: true }).click();
    await page.getByRole('button', { name: '开始步骤与计时', exact: true }).click();
    await page.getByRole('button', { name: '结束并确认做饭', exact: true }).click();
    await page.getByLabel('实际耗时（分钟）', { exact: true }).fill('10');
    await page.getByRole('button', { name: '确认做饭并扣库存', exact: true }).click();
    const prompt = page.getByRole('region', { name: '记下这一餐' });
    await prompt.getByText(/吃了这次做的「白灼鸡胸」吗/).waitFor();
    await prompt.getByRole('button', { name: '吃了 1 份' }).click();
    await waitText(page, /已记下吃了 1 份「白灼鸡胸」/);
    assert.equal(await prompt.count(), 0);

    await useTab(page, '营养');
    await page.locator('.meal-slot', { hasText: '牛奶' }).waitFor();
    await page.locator('.meal-slot', { hasText: '白灼鸡胸' }).waitFor();
    await page.getByRole('heading', { name: '加一样', exact: true }).waitFor();

    await useTab(page, '一人食助手');
    await page.getByLabel('想安排怎样的一餐？').fill('测试记一餐');
    await page.getByRole('button', { name: '发送' }).click();
    await waitText(page, /确认记一餐？/);
    await page.getByText('午餐 · 吃 200 克', { exact: true }).waitFor();
    await page.getByText(/^能量约 240 千卡 · 蛋白质约 45 克 · 数据覆盖 100%$/).waitFor();
    await page.getByRole('button', { name: '确认记一餐' }).click();
    await waitText(page, /已记一餐/);
    await useTab(page, '营养');
    await page.locator('.meal-slot', { hasText: '鸡胸肉' }).waitFor();
    assert.equal(page.problems.length, 0, `页面不应出现未捕获异常：${page.problems.join('; ')}`);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

// The afternoon reminder is opt-in; it names what is short and opens the 补营养 scene.
test('下午提醒今天还差多少营养，点开就是补营养推荐', async () => {
  const server = await startFixture(0, { proactivityDemo: true });
  let browser;
  try {
    const api = makeApi(server.url);
    const user = 'ui_nutrition_gap_1210';
    const password = 'nutrition-fixture-3';
    const token = await api.signIn(user, password);
    const call = async (path, method, body) => {
      const response = await api.call(token, path, method, body);
      assert.ok(
        response.status < 300,
        `${method || 'GET'} ${path}: ${JSON.stringify(response.data)}`,
      );
      return response.data;
    };
    await call('/nutrition/profile', 'PUT', {
      enabled: true,
      template: 'custom',
      focus: ['protein_g', 'dairy_g'],
      targets: { protein_g: { kind: 'min', value: '60' }, dairy_g: { kind: 'min', value: '300' } },
      remind_gap: true,
      expected_version: 0,
    });
    await call('/me/preferences', 'PUT', {
      equipment: ['锅'],
      excluded_ingredients: [],
      default_servings: 1,
      max_minutes: 45,
    });
    const chicken = (await call('/ingredients', 'POST', { name: '鸡胸肉', unit: 'g' })).id;
    await call('/inventory', 'POST', { ingredient_id: chicken, quantity: '500', unit: 'g' });
    await call('/recipes', 'POST', {
      name: '白灼鸡胸',
      servings: 1,
      minutes: 10,
      equipment: ['锅'],
      steps: ['仅用于界面测试'],
      source: 'P2 fixture',
      ingredients: [{ ingredient_id: chicken, quantity: '100', unit: 'g' }],
    });
    // The fixture's reminder clock is 17:00 Shanghai time on today's UTC date.
    await call('/meals', 'POST', {
      eaten_on: new Date().toISOString().slice(0, 10),
      meal_slot: 'lunch',
      source: { type: 'food', reference_id: 'chicken-breast', grams: '50' },
    });
    const me = await call('/me');
    const tick = await fetch(server.url + '/internal/tick', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Internal-Token': 'fixture-proactivity-token',
      },
      body: JSON.stringify({ user_id: me.id }),
    });
    assert.equal((await tick.json()).created, 1);

    browser = await launchBrowser();
    const context = await desktopContext(browser);
    const page = await openPage(context, server.url);
    await signIn(page, user, password);
    const card = page.locator('.proactive-card');
    await card
      .getByRole('heading', { name: '今天奶类还差约 300 克，蛋白质还差约 49 克' })
      .waitFor();
    await card.getByText('为什么是现在').click();
    await card.getByText('按 17:00 的记录 · 奶类只到目标的 0%').waitFor();
    await card.getByRole('button', { name: '看看吃什么' }).click();
    await page.waitForURL(/#\/recipes$/);
    assert.equal(await page.getByLabel('推荐场景').inputValue(), 'nutrition');
    await page
      .locator('.recommendation-card', { hasText: '白灼鸡胸' })
      .locator('.card-tags .tag', { hasText: /^补蛋白质$/ })
      .waitFor();
    await useTab(page, '今天');
    await page.locator('.proactive-card').waitFor({ state: 'detached' });

    await openPreferences(page);
    assert.equal(await page.getByLabel('下午提醒我今天还差多少').isChecked(), true);
    assert.equal(page.problems.length, 0, `页面不应出现未捕获异常：${page.problems.join('; ')}`);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
