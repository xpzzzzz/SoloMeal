// Takes the pictures shown in the README again: node e2e/readme-shots.mjs (after npm run build).
// It fills a throwaway kitchen with made-up data; no real account and no model is involved.
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import {
  launchBrowser,
  makeApi,
  openPage,
  ROOT,
  signUp,
  startFixture,
  testDate,
} from './support.mjs';

const OUT = path.join(ROOT, 'docs', 'images');
const USER = 'demo',
  PASSWORD = 'demo-password-1';

// name, amount, unit, days until it expires, where it is kept
const STOCK = [
  ['番茄', '450', 'g', 2, '冷藏'],
  ['鸡蛋', '8', 'piece', 12, '冷藏'],
  ['青椒', '200', 'g', 3, '冷藏'],
  ['猪里脊', '300', 'g', 1, '冷藏'],
  ['西兰花', '300', 'g', 4, '冷藏'],
  ['土豆', '600', 'g', null, '常温'],
  ['虾仁', '250', 'g', 40, '冷冻'],
  ['鸡翅', '500', 'g', 25, '冷冻'],
  ['大米', '2000', 'g', null, '常温'],
  ['葱', '60', 'g', 5, '冷藏'],
  ['干面条', '500', 'g', 90, '常温'],
];

// today, tomorrow and the day after, and for how many people; each dish is one serving
const DINNERS = [
  [['青椒肉丝'], 1],
  [['西兰花炒虾仁', '番茄炒蛋'], 2],
  [['可乐鸡翅'], 1],
];

async function shelve(call) {
  const foods = Object.fromEntries((await call('/ingredients')).map((f) => [f.name, f.id]));
  for (const [name, quantity, unit, days, location] of STOCK) {
    assert.ok(foods[name], `${name} 不在自带菜谱的食材里`);
    await call('/inventory', 'POST', {
      ingredient_id: foods[name],
      quantity,
      unit,
      location,
      expires_on: days === null ? null : testDate(days),
      expiry_source: days === null ? 'unknown' : 'user',
    });
  }
  return foods;
}

async function fill(call) {
  const foods = await shelve(call);
  const profile = await call('/nutrition/profile');
  await call('/nutrition/profile', 'PUT', {
    enabled: true,
    template: 'nrv',
    focus: profile.focus,
    hide_energy: false,
    remind_gap: false,
    expected_version: profile.version,
  });
  const eat = (meal_slot, source) =>
    call('/meals', 'POST', { eaten_on: testDate(), meal_slot, source });
  await eat('breakfast', { type: 'food', reference_id: 'bread-white', grams: '80' });
  const recipes = await call('/recipes');
  const noodles = recipes.find((r) => r.name === '番茄鸡蛋面');
  const cooked = await call('/cooking', 'POST', {
    recipe_id: noodles.id,
    servings: 1,
    already_cooked: true,
  });
  await eat('lunch', { type: 'cooking', cooking_id: cooked.id, portion: '1' });
  for (const [name, package_quantity, package_price] of [
    ['西兰花', '500', '6.5'],
    ['可乐', '500', '3'],
  ])
    await call('/quotes', 'POST', {
      ingredient_id: foods[name],
      package_quantity,
      package_price,
      source: '超市',
      observed_on: testDate(),
      expected_version: 0,
    });
  // The dinners of the next days, kept the way 就这么安排 keeps them.
  await call('/schedule', 'POST', {
    expected_version: 0,
    budget: '40',
    budget_from_now: true,
    meals: DINNERS.map(([names, servings], days) => ({
      date: testDate(days),
      slot: 'dinner',
      servings,
      portion: 1,
      recipe_ids: names.map((name) => recipes.find((r) => r.name === name).id),
    })),
  });
}

// Straight to the page: the helper the tests use also opens the folds on it.
const goTo = (page, name) =>
  page
    .getByRole('navigation', { name: '主导航' })
    .getByRole('button', { name, exact: true })
    .click();

// Noon, so that tonight's dinner is still ahead whenever the pictures are taken.
const server = await startFixture(0, { noon: true });
let browser;
try {
  await mkdir(OUT, { recursive: true });
  browser = await launchBrowser();
  const open = async (options) => {
    const context = await browser.newContext({ locale: 'zh-CN', deviceScaleFactor: 2, ...options });
    // The bar that marks the test server is not part of the app.
    await context.addInitScript(() =>
      addEventListener('DOMContentLoaded', () => document.body.firstElementChild.remove()),
    );
    return openPage(context, server.url);
  };
  const save = async (page, name, top = 0) => {
    await page.evaluate((y) => scrollTo(0, y), top);
    await page.waitForTimeout(400);
    await page.screenshot({ path: path.join(OUT, name + '.png') });
  };

  const desktop = await open({ viewport: { width: 1280, height: 860 } });
  await signUp(desktop, USER, PASSWORD, { starter: true });
  const api = makeApi(server.url);
  const as = async (user) => {
    const token = await api.signIn(user, PASSWORD);
    return async (pathname, method, body) => {
      const { status, data } = await api.call(token, pathname, method, body);
      assert.ok(status < 300, `${method || 'GET'} ${pathname} ${status} ${JSON.stringify(data)}`);
      return data;
    };
  };
  await fill(await as(USER));
  await desktop.reload();
  await desktop.locator('.home-recommendations .recommendation-card').nth(2).waitFor();
  await desktop.locator('.arranged-meals > li').nth(2).waitFor();
  await save(desktop, 'home');
  await goTo(desktop, '我的菜谱');
  await desktop.locator('.recipe').nth(59).waitFor();
  await save(desktop, 'recipes');

  const phone = await open({
    viewport: { width: 390, height: 844 },
    storageState: await desktop.context().storageState(),
    isMobile: true,
    hasTouch: true,
  });
  await phone.locator('.home-recommendations .recommendation-card').first().waitFor();
  await phone.locator('.arranged-meals > li').nth(2).waitFor();
  await save(phone, 'phone-home');
  await goTo(phone, '食材库存');
  await phone.locator('.stock-tile').first().waitFor();
  await save(phone, 'phone-stock');
  await goTo(phone, '营养');
  await phone.getByText('番茄鸡蛋面').first().waitFor();
  await save(phone, 'phone-nutrition');
  await goTo(phone, '我的菜谱');
  await phone.locator('.recipe').nth(59).waitFor();
  await save(phone, 'phone-recipes');
  await phone
    .locator('.recipe')
    .filter({ hasText: '番茄炒蛋' })
    .getByRole('button', { name: '开始做饭', exact: true })
    .click();
  await phone.getByRole('button', { name: '开始做', exact: true }).click();
  await phone.getByRole('button', { name: '下一步', exact: true }).click();
  await save(phone, 'phone-cooking');

  // The assistant, in a kitchen with nothing arranged yet. Its words come from a script; the
  // dishes, the stock and the list to buy are worked out by the app as always.
  const talk = await open({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
  });
  await signUp(talk, USER + '2', PASSWORD, { starter: true });
  await shelve(await as(USER + '2'));
  await talk.getByRole('button', { name: '说说想怎么吃，让助手排' }).click();
  await talk.getByLabel('想安排怎样的一餐？').fill('安排两个人今晚的晚饭和明天的早饭');
  await talk.getByRole('button', { name: '发送', exact: true }).click();
  await talk.locator('.schedule-draft .arranged-meals > li').nth(1).waitFor();
  await save(talk, 'phone-assistant', 9999);
} finally {
  await browser?.close();
  await server.stop();
}
