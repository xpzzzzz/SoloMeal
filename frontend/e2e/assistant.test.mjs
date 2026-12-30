// The assistant page as a person meets it: what it is doing, stopping it, changing one's mind and
// saying that an answer is wrong. The scripted model takes a few seconds, as a real one does.
import test, { before, after } from 'node:test';
import assert from 'node:assert/strict';
import {
  desktopContext,
  horizontalOverflow,
  launchBrowser,
  makeApi,
  mobileContext,
  openConversation,
  openPage,
  reloadSignedIn,
  shot,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

const DELAY = 2.5;
const PASSWORD = 'assistant-fixture-1';
let server, browser, api;

before(async () => {
  server = await startFixture(DELAY);
  browser = await launchBrowser();
  api = makeApi(server.url);
});
after(async () => {
  await browser?.close();
  await server?.stop();
});

async function enter(context, username) {
  const page = await openPage(await context(browser), server.url);
  await signUp(page, username, PASSWORD);
  await useTab(page, '一人食助手');
  return { page, token: await api.signIn(username, PASSWORD) };
}
async function ask(page, text) {
  await page.getByLabel('想安排怎样的一餐？').fill(text);
  await page.getByRole('button', { name: '发送', exact: true }).click();
}
const state = (page, status) => page.locator(`.agent-panel[data-status="${status}"]`).waitFor();

test('等回答时看得到做到哪一步，答完收起来，手机上不横向溢出', async () => {
  const { page } = await enter(mobileContext, 'assist_steps');
  await ask(page, '测试查询');
  await waitText(page, /正在听懂你要什么/);
  // The first step is done and the answer is still being written.
  const steps = page.locator('.agent-steps li');
  await steps.first().waitFor();
  assert.match(await steps.first().innerText(), /看了库存/);
  await waitText(page, /照着库存想/);
  await page.getByRole('button', { name: '停止' }).waitFor();
  await shot(page, 'assistant-working.png');
  await state(page, 'completed');
  await waitText(page, /脚本测试：已查询库存/);
  assert.equal(await page.locator('.agent-now').count(), 0);
  assert.equal(await horizontalOverflow(page), 0);
  assert.deepEqual(page.problems, []);
  await page.context().close();
});

test('回答到一半可以停止，迟到的回答不会再冒出来，接着问还是同一段对话', async () => {
  const { page, token } = await enter(desktopContext, 'assist_stop');
  await ask(page, '测试入库');
  // Entered with the model already asked, so there is a late answer to ignore.
  await state(page, 'running');
  await page.getByRole('button', { name: '停止' }).click();
  await waitText(page, /已停止。/);
  await state(page, 'cancelled');
  const [stopped] = (await api.call(token, '/agent/runs')).data;
  assert.equal(stopped.status, 'cancelled');
  await page.waitForTimeout(DELAY * 1000 + 800);
  assert.equal(await page.getByRole('button', { name: '确认入库' }).count(), 0);
  assert.equal((await api.call(token, '/agent/runs/' + stopped.id)).data.status, 'cancelled');

  await ask(page, '测试查询');
  await state(page, 'completed');
  await waitText(page, /脚本测试：已查询库存/);
  const sessions = (await api.call(token, '/agent/sessions')).data;
  assert.equal(sessions.length, 1);
  assert.equal(sessions[0].runs.length, 2);
  assert.deepEqual(page.problems, []);
  await page.context().close();
});

test('等确认时直接改口，原来那次不算数，也不用先点取消', async () => {
  const { page, token } = await enter(desktopContext, 'assist_change');
  await ask(page, '测试入库');
  await page.getByRole('button', { name: '确认入库' }).waitFor();
  await ask(page, '测试查询，不入了');
  await waitText(page, /脚本测试：已查询库存/);
  assert.equal(await page.getByRole('button', { name: '确认入库' }).count(), 0);
  const runs = (await api.call(token, '/agent/runs')).data;
  assert.deepEqual(runs.map((r) => r.status).sort(), ['cancelled', 'completed']);
  assert.deepEqual((await api.call(token, '/inventory')).data, []);
  await page.context().close();
});

test('一次买的几样东西一起确认，没登记过的食材跟着加进来', async () => {
  const { page, token } = await enter(mobileContext, 'assist_shopping');
  await ask(page, '测试买了番茄500克、鸡蛋6个、虾仁300克、灯笼果4个');
  await state(page, 'awaiting_confirmation');
  const card = page.locator('.chat-card');
  await card.getByRole('heading', { name: '确认入库 4 样？' }).waitFor();
  const rows = card.locator('.chat-stock li');
  assert.equal(await rows.count(), 4);
  assert.match(await rows.nth(3).innerText(), /灯笼果\s*新食材\s*4 个\s*冷藏/);
  assert.equal(await horizontalOverflow(page), 0);
  await shot(page, 'assistant-shopping.png');
  const stock = async () => (await api.call(token, '/inventory')).data;
  assert.deepEqual(await stock(), [], '确认之前什么都没有写入');
  await card.getByRole('button', { name: '确认入库', exact: true }).click();
  await waitText(page, /4 样都入库了。/);
  assert.deepEqual(
    (await stock()).map((b) => [b.name, Number(b.quantity), b.unit]).sort(),
    [
      ['番茄', 500, 'g'],
      ['虾仁', 300, 'g'],
      ['鸡蛋', 6, 'piece'],
      ['灯笼果', 4, 'piece'],
    ].sort(),
  );
  await useTab(page, '食材库存');
  await page.locator('.stock-tile').nth(3).waitFor();
  assert.deepEqual(page.problems, []);
  await page.context().close();
});

test('答得不对点一下就记住，可以写原因，也可以撤回', async () => {
  const { page, token } = await enter(desktopContext, 'assist_wrong');
  await ask(page, '测试查询');
  await state(page, 'completed');
  const [run] = (await api.call(token, '/agent/runs')).data;
  const note = async () => (await api.call(token, '/agent/runs/' + run.id)).data.wrong_note;
  assert.equal(await note(), null);

  await page.getByRole('button', { name: '答得不对' }).click();
  await waitText(page, /记下了。/);
  assert.equal(await note(), '');
  await page.getByLabel('哪里不对').fill('明明还有鸡蛋');
  await page.getByRole('button', { name: '补充' }).click();
  await waitText(page, /记下了：明明还有鸡蛋/);
  assert.equal(await note(), '明明还有鸡蛋');

  // It is kept with the answer, not with this page.
  await reloadSignedIn(page);
  await useTab(page, '一人食助手');
  await openConversation(page, '测试查询');
  await waitText(page, /记下了：明明还有鸡蛋/);
  await page.getByRole('button', { name: '撤回' }).click();
  await page.getByRole('button', { name: '答得不对' }).waitFor();
  assert.equal(await note(), null);
  assert.deepEqual(page.problems, []);
  await page.context().close();
});
