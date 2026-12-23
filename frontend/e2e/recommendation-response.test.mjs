import test from 'node:test';
import assert from 'node:assert/strict';
import {
  startFixture,
  launchBrowser,
  desktopContext,
  openPage,
  signUp,
  reloadSignedIn,
  reveal,
  useTab,
  waitText,
  shot,
  makeApi,
} from './support.mjs';

test('缺料推荐用卡片展示，错误模型建议不显示，重登可恢复', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await desktopContext(browser);
    const page = await openPage(context, server.url);
    const username = 'response_0916',
      password = 'response-fixture-1';
    await signUp(page, username, password);
    await useTab(page, '一人食助手');
    await page.getByLabel('想安排怎样的一餐？').fill('测试推荐三人餐');
    await page.getByRole('button', { name: '发送', exact: true }).click();
    await waitText(page, /测试煮鸡蛋还缺鸡蛋3个。/);
    let text = await page.evaluate(() => document.body.innerText);
    assert.doesNotMatch(text, /错误夹具回答/);
    const card = page.locator('.agent-dishes .recommendation-card');
    assert.equal(await card.count(), 1);
    assert.match(await card.innerText(), /测试煮鸡蛋 · 3 人份[\s\S]*10 分钟[\s\S]*缺鸡蛋/);
    // A dish with something missing leads to buying it, never to cooking it.
    assert.equal(await card.getByRole('button', { name: '开始做饭' }).count(), 0);
    await reveal(card.getByText('鸡蛋缺 3 个，还没有报价'));
    // The numbered list is for later turns; on the page the card already says it.
    assert.doesNotMatch(text, /1\. 测试煮鸡蛋/);
    const api = makeApi(server.url),
      token = await api.signIn(username, password);
    const runs = (await api.call(token, '/agent/runs')).data;
    const run = (await api.call(token, '/agent/runs/' + runs[0].id)).data;
    assert.equal(run.result.next_actions[0].prepare_cooking.enabled, false);
    assert.match(run.result.model_message, /错误夹具回答/);
    assert.deepEqual((await api.call(token, '/inventory')).data, []);
    await reloadSignedIn(page);
    await useTab(page, '一人食助手');
    await page.getByRole('button', { name: '测试推荐三人餐 · 1 次运行', exact: true }).click();
    await waitText(page, /测试煮鸡蛋还缺鸡蛋3个。/);
    text = await page.evaluate(() => document.body.innerText);
    assert.doesNotMatch(text, /错误夹具回答/);
    await shot(page, 'recommendation-response-1222.png');
    await page.getByRole('button', { name: '加入采购组合', exact: true }).click();
    await waitText(page, /测试煮鸡蛋/);
    assert.equal(new URL(page.url()).hash, '#/shopping');
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
