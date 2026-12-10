// Each page lives at its own URL hash, so a reload or the browser's back button keeps the user
// where they were instead of dropping them on the today page.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  desktopContext,
  launchBrowser,
  openPage,
  reloadSignedIn,
  signOut,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

test('刷新和后退停留在当前页面，退出登录回到今天', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await desktopContext(browser);
    const page = await openPage(context, server.url);
    await signUp(page, 'ui_navigation_1210', 'navigation-fixture-1');
    const current = () =>
      page
        .getByRole('navigation', { name: '主导航' })
        .locator('[aria-current="page"]')
        .getAttribute('aria-label');

    await useTab(page, '食材库存');
    assert.match(page.url(), /#\/inventory$/);
    await reloadSignedIn(page);
    await waitText(page, /冰箱与储物架/);
    assert.equal(await current(), '食材库存');

    await useTab(page, '我的菜谱');
    assert.match(page.url(), /#\/recipes$/);
    await page.goBack();
    await waitText(page, /冰箱与储物架/);
    assert.equal(await current(), '食材库存');

    await page.goto(server.url + '/#/not-a-page');
    await page.waitForSelector('nav[aria-label="主导航"]');
    assert.equal(await current(), '今天');

    await useTab(page, '报价与采购');
    await signOut(page);
    assert.doesNotMatch(page.url(), /#\/shopping$/);
    assert.equal(page.problems.length, 0, `页面不应出现未捕获异常：${page.problems.join('; ')}`);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
