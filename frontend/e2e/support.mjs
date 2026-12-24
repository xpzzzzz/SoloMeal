import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { access, mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises';
import net from 'node:net';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { chromium } from 'playwright';

const here = path.dirname(fileURLToPath(import.meta.url));
export const FRONTEND = path.resolve(here, '..');
export const ROOT = path.resolve(FRONTEND, '..');
export const SHOTS = path.join(FRONTEND, '.tmp-e2e');
const venvPython = path.join(
  ROOT,
  'backend',
  '.venv',
  ...(process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python']),
);
const PYTHON = process.env.SOLOMEAL_PYTHON || (existsSync(venvPython) ? venvPython : 'python');
const FIXTURE = path.join(ROOT, 'backend', 'scripts', 'browser_fixture.py');

// The kitchen's day, as the server counts it: China's, not this machine's.
export function testDate(days = 0) {
  return new Date(Date.now() + 8 * 3600_000 + days * 86400_000).toISOString().slice(0, 10);
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const port = server.address().port;
      server.close(() => resolve(port));
    });
  });
}

// The scripted fixture is the only service these tests talk to: temporary SQLite, never a real model.
export async function startFixture(
  modelDelay,
  {
    receiptParser = false,
    recipeDiscovery = false,
    proactivityDemo = false,
    noModel = false,
    noon = false,
  } = {},
) {
  await assert.doesNotReject(
    access(path.join(FRONTEND, 'dist', 'index.html')),
    'frontend/dist is missing; run npm run build first',
  );
  const port = await freePort();
  const url = `http://127.0.0.1:${port}`;
  await mkdir(SHOTS, { recursive: true });
  const dataDir = await mkdtemp(path.join(SHOTS, 'db-'));
  const child = spawn(
    PYTHON,
    [
      FIXTURE,
      '--port',
      String(port),
      '--model-delay',
      String(modelDelay),
      '--data-dir',
      dataDir,
      ...(receiptParser ? ['--receipt-parser'] : []),
      ...(recipeDiscovery ? ['--recipe-discovery'] : []),
      ...(proactivityDemo ? ['--proactivity-demo'] : []),
      ...(noModel ? ['--no-model'] : []),
      ...(noon ? ['--noon'] : []),
    ],
    { cwd: path.join(ROOT, 'backend'), stdio: ['ignore', 'pipe', 'pipe'], windowsHide: true },
  );
  let log = '',
    spawnError,
    closed = false;
  const done = new Promise((resolve) =>
    child.once('close', () => {
      closed = true;
      resolve();
    }),
  );
  child.on('error', (error) => {
    spawnError = error;
  });
  const append = (chunk) => {
    log = (log + chunk).slice(-32_000);
  };
  child.stdout.on('data', append);
  child.stderr.on('data', append);
  const stop = async () => {
    if (!closed) {
      child.kill();
      const force = setTimeout(() => child.kill('SIGKILL'), 5000);
      try {
        await done;
      } finally {
        clearTimeout(force);
      }
    }
    // Only remove the unique directory this runner created inside its artifact directory.
    assert.equal(path.dirname(path.resolve(dataDir)), path.resolve(SHOTS));
    await rm(dataDir, { recursive: true, force: true, maxRetries: 3 });
  };
  try {
    const deadline = Date.now() + 120_000;
    for (;;) {
      if (spawnError) throw new Error(`无法启动测试 Python (${PYTHON}): ${spawnError.message}`);
      if (closed || child.exitCode !== null)
        assert.fail(`夹具服务提前退出 (${child.exitCode}):\n${log}`);
      try {
        if ((await fetch(url + '/health/live', { signal: AbortSignal.timeout(2000) })).ok) break;
      } catch {
        /* still starting */
      }
      assert.ok(Date.now() < deadline, `夹具服务 120 秒内没有就绪:\n${log}`);
      await new Promise((r) => setTimeout(r, 250));
    }
    return { url, port, dataDir, log: () => log, stop };
  } catch (error) {
    await stop();
    throw error;
  }
}

export async function launchBrowser() {
  try {
    return await chromium.launch({ headless: true, channel: 'chromium' });
  } catch {
    return await chromium.launch({ headless: true });
  }
}

export function desktopContext(browser) {
  return browser.newContext({ viewport: { width: 1280, height: 900 }, locale: 'zh-CN' });
}

// Real touch and viewport metrics, so narrow-screen CSS loads the way a phone renders it.
export function mobileContext(browser) {
  return browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 3,
    userAgent:
      'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1',
    locale: 'zh-CN',
  });
}

export async function openPage(context, url) {
  const page = await context.newPage();
  page.problems = [];
  page.on('pageerror', (error) => page.problems.push(error.message));
  page.on('dialog', (dialog) => dialog.accept().catch(() => {}));
  const firstLoad = recordFirstLoad(page);
  try {
    await page.goto(url, { waitUntil: 'domcontentloaded' });
    await page.waitForSelector('nav, .login-card');
  } catch (error) {
    await saveFirstLoad(page, firstLoad, error);
    throw error;
  } finally {
    firstLoad.stop();
  }
  return page;
}

// The rare 30-second first-load stall has no root cause yet (docs/validation/e2e-stress-0918.md).
// Keep a cheap timeline of the first load and write it out only when that load fails, instead of
// recording full traces for every test or relaxing the timeout.
function recordFirstLoad(page) {
  const started = Date.now();
  const events = [];
  const note = (kind, detail) => events.push({ ms: Date.now() - started, kind, ...detail });
  const handlers = {
    request: (request) => note('request', { url: request.url() }),
    response: (response) => note('response', { url: response.url(), status: response.status() }),
    requestfinished: (request) => note('finished', { url: request.url() }),
    requestfailed: (request) =>
      note('failed', { url: request.url(), error: request.failure()?.errorText }),
    console: (message) => note('console', { type: message.type(), text: message.text() }),
    domcontentloaded: () => note('domcontentloaded', {}),
    load: () => note('load', {}),
  };
  for (const [name, handler] of Object.entries(handlers)) page.on(name, handler);
  return {
    started,
    events,
    stop: () => {
      for (const [name, handler] of Object.entries(handlers)) page.off(name, handler);
    },
  };
}

async function saveFirstLoad(page, firstLoad, error) {
  const within = (promise) =>
    Promise.race([promise, new Promise((resolve) => setTimeout(() => resolve('timed out'), 5000))]);
  await mkdir(SHOTS, { recursive: true });
  const name = `first-load-${new Date().toISOString().replace(/[:.]/g, '-')}`;
  const pageState = await within(
    page
      .evaluate(() => ({
        readyState: document.readyState,
        rootChildren: document.getElementById('root')?.childElementCount ?? null,
        timing: performance.getEntriesByType('navigation').map((entry) => entry.toJSON()),
        resources: performance.getEntriesByType('resource').map((entry) => entry.toJSON()),
      }))
      .catch((reason) => String(reason)),
  );
  const screenshot = await within(
    page
      .screenshot({ path: path.join(SHOTS, name + '.png') })
      .then(() => 'saved')
      .catch((reason) => String(reason)),
  );
  await writeFile(
    path.join(SHOTS, name + '.json'),
    JSON.stringify(
      {
        url: page.url(),
        elapsedMs: Date.now() - firstLoad.started,
        error: String(error),
        problems: page.problems,
        events: firstLoad.events,
        pageState,
        screenshot,
      },
      null,
      2,
    ),
  );
}

// A person who signs up on the page gets the built-in dishes. Most scenarios bring recipes of
// their own and count them, so their kitchen starts empty, as it does for accounts from before.
export async function startEmpty(page) {
  await page.route(
    '**/api/v1/auth/register',
    (route) =>
      route.continue({
        postData: JSON.stringify({ ...route.request().postDataJSON(), starter_recipes: false }),
      }),
    { times: 1 },
  );
}

export async function signUp(page, username, password, { starter = false } = {}) {
  if (!starter) await startEmpty(page);
  await page.getByRole('button', { name: '第一次使用？创建账号' }).click();
  await page.getByLabel('用户名').fill(username);
  await page.getByLabel('密码').fill(password);
  await page.getByRole('button', { name: '创建账号', exact: true }).click();
  await page.waitForSelector('nav[aria-label="主导航"]');
}

export async function signIn(page, username, password) {
  await page.getByLabel('用户名').fill(username);
  await page.getByLabel('密码').fill(password);
  await page.getByRole('button', { name: '登录', exact: true }).click();
  await page.waitForSelector('nav[aria-label="主导航"]');
}

// A reload keeps the login: the page restores it from the HttpOnly session cookie.
export async function reloadSignedIn(page, options) {
  await page.reload(options);
  await page.waitForSelector('nav[aria-label="主导航"], .login-card');
  assert.equal(await page.locator('.login-card').count(), 0, '刷新后应保持登录');
}

export async function signOut(page) {
  await page.getByRole('button', { name: '退出登录' }).click();
  await page.waitForSelector('.login-card');
}

export async function useTab(page, name) {
  const primary = page.getByRole('navigation', { name: '主导航' });
  if (name === '发现菜谱') {
    await primary.getByRole('button', { name: '我的菜谱', exact: true }).click();
    await page
      .getByRole('navigation', { name: '菜谱功能' })
      .getByRole('button', { name, exact: true })
      .click();
  } else if (name === '小票录入') {
    await primary.getByRole('button', { name: '食材库存', exact: true }).click();
    await page
      .getByRole('navigation', { name: '库存功能' })
      .getByRole('button', { name, exact: true })
      .click();
  } else if (['厨房偏好', '用餐记录'].includes(name)) {
    await page
      .getByRole('navigation', { name: '厨房工具' })
      .getByRole('button', { name, exact: true })
      .click();
  } else if (name === '一人食助手') {
    await page.getByRole('button', { name, exact: true }).click();
  } else await primary.getByRole('button', { name, exact: true }).click();
  // Existing operation tests deliberately reveal the forms they exercise. The comfort
  // flow test uses the navigation directly to verify the actual collapsed defaults.
  const selectors = {
    食材库存: '#inventory-entry',
    我的菜谱: '#recipe-recommendations',
    报价与采购: '#quote-settings',
    发现菜谱: '.condition-details',
  };
  const detail = page.locator(selectors[name] || 'details[data-unused]');
  if ((await detail.count()) && !(await detail.first().evaluate((el) => el.open)))
    await detail.first().locator('summary').first().click();
  if (name === '我的菜谱') {
    // Inside 调整条件, which folds away once there are cards.
    const options = page.locator('.recommendation-options');
    if (await options.count()) await reveal(options);
    const plans = page.locator('#saved-plans');
    if ((await plans.locator('.history-row').count()) && !(await plans.evaluate((el) => el.open)))
      await plans.locator('summary').first().click();
  }
}

export async function clickAction(scope, name) {
  const action = scope
    .getByRole('button', { name, exact: typeof name === 'string', includeHidden: true })
    .first();
  await action.waitFor({ state: 'attached' });
  // Expand outer disclosures before inner menus, by clicking the same summaries a user sees.
  for (const summary of await action.locator('xpath=ancestor::details[not(@open)]/summary').all())
    await summary.click();
  await action.click();
}

// Opens every folded section around a control, by clicking the summaries a user sees, so a
// field behind 调整条件 or a line behind 为什么推荐 can be used or read.
export async function reveal(locator) {
  await locator.first().waitFor({ state: 'attached' });
  // Opening the outer fold changes which folds are still closed, so look again each time.
  const closed = locator.first().locator('xpath=ancestor-or-self::details[not(@open)]/summary');
  while (await closed.count()) await closed.first().click();
  return locator;
}

// Goes back to an earlier conversation with the assistant; the list comes from the server and is folded.
export async function openConversation(page, title) {
  const row = page
    .locator('.conversation-history')
    .getByRole('button', { name: title, exact: true, includeHidden: true })
    .first();
  await (await reveal(row)).click();
}

// The panel re-reads preferences on every mount and the field is controlled, so a
// response that lands after the caller typed silently reverts what was typed.
export async function openPreferences(page) {
  const loaded = page.waitForResponse(
    (r) => r.url().endsWith('/me/preferences') && r.request().method() === 'GET',
    { timeout: 30_000 },
  );
  await useTab(page, '厨房偏好');
  await loaded;
}

const UNIT_TEXT = { g: '克', kg: '千克', ml: '毫升', l: '升', piece: '个' };

// The inventory form is a real <select>, so a new option is attached long before it is visible.
export async function addKind(page, { name, unit = 'piece' }) {
  await useTab(page, '食材库存');
  await page.locator('input[name="name"]').fill(name);
  await page.locator('select[name="unit"]').selectOption(unit);
  await page.getByRole('button', { name: '添加种类' }).click();
  const label = `${name}（${UNIT_TEXT[unit]}）`;
  await page
    .locator('select[name="ingredient"] option', { hasText: label })
    .first()
    .waitFor({ state: 'attached' });
  return label;
}

export async function addKindAndBatch(page, { name, unit = 'piece', quantity, location }) {
  const label = await addKind(page, { name, unit });
  await page.locator('select[name="ingredient"]').selectOption({ label });
  await page.locator('input[name="quantity"]').fill(quantity);
  await page.locator('select[name="location"]').selectOption(location);
  await page.getByRole('button', { name: '确认入库' }).click();
  await page.locator('.stock-tile', { hasText: name }).first().waitFor();
}

export async function waitText(page, pattern, timeout = 30_000) {
  const { source, flags } = pattern;
  try {
    await page.waitForFunction(
      ({ source, flags }) => new RegExp(source, flags).test(document.body.innerText),
      { source, flags: flags.replace('g', '') },
      { timeout },
    );
  } catch {
    const seen = await page.evaluate(() => document.body.innerText);
    assert.fail(
      `等待文本 /${source}/ 超时（${timeout}ms）。页面当前内容：\n${seen.slice(0, 2000)}`,
    );
  }
}

export async function bodyText(page) {
  return page.evaluate(() => document.body.innerText);
}

export async function horizontalOverflow(page) {
  return page.evaluate(
    () =>
      Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - window.innerWidth,
  );
}

export async function visibleButtons(page) {
  return page.evaluate(() =>
    [...document.querySelectorAll('button')]
      .filter((b) => b.offsetParent !== null && b.getBoundingClientRect().height > 0)
      .map((b) => ({
        text: b.innerText.trim().slice(0, 12),
        height: Math.round(b.getBoundingClientRect().height),
      })),
  );
}

// Cross-check what the page shows against what the service actually stored.
export function makeApi(url) {
  return {
    async signIn(username, password) {
      await fetch(url + '/api/v1/auth/register', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      const response = await fetch(url + '/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, password }),
      });
      assert.equal(response.status, 200, '验证用 API 登录应当成功');
      return (await response.json()).access_token;
    },
    // The page reuses one key per logical retry; here the caller decides. Omit key and each call gets a fresh one.
    async call(token, pathname, method = 'GET', body, key, timeoutMs = 25_000) {
      const response = await fetch(url + '/api/v1' + pathname, {
        method,
        signal: AbortSignal.timeout(timeoutMs),
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: 'Bearer ' + token } : {}),
          ...(method === 'GET' ? {} : { 'Idempotency-Key': key ?? crypto.randomUUID() }),
        },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      return {
        status: response.status,
        data: response.status === 204 ? null : await response.json(),
      };
    },
  };
}

// A row list that already has one entry is not a signal that the second one arrived.
export async function waitForRows(page, count, timeout = 20_000) {
  await page.waitForFunction((n) => document.querySelectorAll('.stock-tile').length >= n, count, {
    timeout,
  });
}

export async function shot(page, name) {
  await page.screenshot({ path: path.join(SHOTS, name), fullPage: true });
}
