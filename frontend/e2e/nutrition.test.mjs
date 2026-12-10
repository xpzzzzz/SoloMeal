// The nutrition assistant stays out of sight until it is turned on; then a meal logged from the
// reference library shows up against the day's targets, and the home page gets its block.
import test from 'node:test';
import assert from 'node:assert/strict';
import {
  desktopContext,
  launchBrowser,
  openPage,
  openPreferences,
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
    assert.equal(await primary.getByRole('button', { name: '营养', exact: true }).count(), 0);

    await openPreferences(page);
    const settings = page.locator('.nutrition-settings');
    await settings.getByText('打开营养助手').click();
    await settings.getByRole('button', { name: '保存营养目标' }).click();
    await waitText(page, /营养目标已保存/);
    await useTab(page, '营养');
    assert.match(page.url(), /#\/nutrition$/);
    await waitText(page, /这一天还没有记录/);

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
    const block = page.locator('.home-nutrition');
    await block.getByText('数据覆盖 100%').waitFor();
    await block.locator('.nutrition-targets li', { hasText: '蛋白质' }).waitFor();
    assert.equal(page.problems.length, 0, `页面不应出现未捕获异常：${page.problems.join('; ')}`);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
