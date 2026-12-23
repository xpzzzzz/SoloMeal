import test from 'node:test';
import assert from 'node:assert/strict';
import {
  desktopContext,
  launchBrowser,
  openPage,
  reloadSignedIn,
  shot,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

test('没有配置模型时不出现助手入口，旧链接打开也只说明怎么开通', async () => {
  const server = await startFixture(0, { noModel: true });
  let browser;
  try {
    browser = await launchBrowser();
    const page = await openPage(await desktopContext(browser), server.url);
    const known = page.waitForResponse((r) => r.url().endsWith('/agent/capabilities'));
    await signUp(page, 'no_model', 'no-model-fixture-1');
    assert.deepEqual(await (await known).json(), { model_enabled: false });
    await useTab(page, '食材库存');
    const launch = page.getByRole('button', { name: '一人食助手', exact: true });
    assert.equal(await launch.count(), 0);

    await page.evaluate(() => (window.location.hash = '#agent'));
    await waitText(page, /助手还没开通/);
    assert.equal(await page.getByRole('button', { name: '发送' }).count(), 0);
    await reloadSignedIn(page);
    await waitText(page, /助手还没开通/);
    assert.equal(await launch.count(), 0);
    await shot(page, 'no-model-assistant.png');
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
