import test from 'node:test';
import assert from 'node:assert/strict';
import {
  clickAction,
  horizontalOverflow,
  launchBrowser,
  makeApi,
  mobileContext,
  openPage,
  reveal,
  shot,
  signUp,
  startFixture,
  useTab,
  visibleButtons,
  waitText,
} from './support.mjs';

const PASSWORD = 'starter-fixture-1';

test('新用户注册就有 60 道家常菜，当场能选一道，删掉的能找回', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await mobileContext(browser);
    const page = await openPage(context, server.url);
    await signUp(page, 'ui_starter_1224', PASSWORD, { starter: true });
    const api = makeApi(server.url),
      token = await api.signIn('ui_starter_1224', PASSWORD);
    const read = async (path) => (await api.call(token, path)).data;

    // Three dishes at once, with nothing set up: the tools are assumed, the stock is not.
    await page.locator('.home-recommendations .recommendation-card').nth(2).waitFor();
    assert.equal((await read('/recipes')).length, 60);
    for (const path of ['/inventory', '/cooking', '/shopping'])
      assert.deepEqual(await read(path), [], path + ' 不应凭空有内容');
    const home = await page.locator('.home-recommendations').innerText();
    assert.match(home, /番茄炒蛋/, '什么都没记时，先给最家常的');
    assert.doesNotMatch(home, /缺[^\n]*(盐|食用油|生抽)/, '常备调料不算缺');
    await page.getByRole('heading', { name: '先记下冰箱里有什么' }).waitFor();
    assert.equal(await page.getByRole('button', { name: '加入常见家常菜' }).count(), 0);

    await useTab(page, '我的菜谱');
    const cards = page.locator('.recipe');
    await cards.nth(59).waitFor();
    assert.equal(await cards.locator('h2').first().innerText(), '番茄炒蛋');
    assert.equal(await horizontalOverflow(page), 0, '菜谱页不应出现横向溢出');
    const small = (await visibleButtons(page)).filter((b) => b.height < 40);
    assert.deepEqual(small, [], '按钮在触摸尺寸下仍要可点：' + JSON.stringify(small));
    await shot(page, 'starter-recipes-mobile.png');

    // A name, an ingredient or a way of cooking narrows the fifty down.
    await page.getByLabel('搜索菜谱').fill('茄子');
    assert.ok((await cards.locator('h2').allInnerTexts()).includes('地三鲜'), '按食材也能搜到');
    await page.getByLabel('搜索菜谱').fill('');
    await page.getByLabel('做法筛选').selectOption({ label: '蒸' });
    const steamed = await cards.locator('.methods').allInnerTexts();
    assert.ok(steamed.length > 0 && steamed.length < 10);
    assert.ok(steamed.every((text) => text.includes('蒸')));
    await page.getByLabel('做法筛选').selectOption('all');
    await page.getByLabel('搜索菜谱').fill('没有这道菜');
    await page.getByRole('heading', { name: '没有找到这样的菜' }).waitFor();
    await page.getByLabel('搜索菜谱').fill('');

    // They are the person's own: a deleted dish stays away until it is asked back.
    await clickAction(cards.filter({ hasText: '蚂蚁上树' }), '删除菜谱');
    await cards.filter({ hasText: '蚂蚁上树' }).waitFor({ state: 'detached' });
    assert.equal((await read('/recipes')).length, 59);
    const back = page.getByRole('button', { name: '加进来', exact: true, includeHidden: true });
    await (await reveal(back)).click();
    await waitText(page, /已加入 1 道家常菜/);
    await cards.filter({ hasText: '蚂蚁上树' }).waitFor();
    await page.getByText('更多自带菜谱').waitFor({ state: 'detached' });
    assert.deepEqual(page.problems, []);
    await context.close();
  } finally {
    await browser?.close();
    await server.stop();
  }
});
