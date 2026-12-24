import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import {
  launchBrowser,
  makeApi,
  mobileContext,
  horizontalOverflow,
  openPage,
  reloadSignedIn,
  signUp,
  startFixture,
  useTab,
  waitText,
} from './support.mjs';

const PASSWORD = 'voice-fixture-2026';
const CLIPS = ['next', 'previous', 'repeat', 'ingredients'];

// The recognizer is the real one. Only the two ends a test machine lacks are replaced: the
// microphone plays recorded phrases when told to, and the loudspeaker writes down its lines.
async function kitchen(browser, { microphone = true } = {}) {
  const context = await mobileContext(browser);
  const clips = {};
  for (const name of CLIPS)
    clips[name] = (
      await readFile(new URL(`./fixtures/voice/${name}.wav`, import.meta.url))
    ).toString('base64');
  await context.addInitScript(
    ({ clips, microphone }) => {
      window.lines = [];
      window.lineLength = 50;
      const synth = {
        getVoices: () => [{ lang: 'zh-CN', name: 'Test', localService: true }],
        cancel: () => {},
        speak: (line) => {
          window.lines.push(line.text);
          setTimeout(() => line.onstart?.(new Event('start')), 10);
          setTimeout(() => line.onend?.(new Event('end')), window.lineLength);
        },
      };
      Object.defineProperty(window, 'speechSynthesis', { value: synth });
      window.SpeechSynthesisUtterance = class {
        constructor(text) {
          this.text = text;
        }
      };
      window.microphones = [];
      navigator.mediaDevices.getUserMedia = async () => {
        if (!microphone) throw new DOMException('denied', 'NotAllowedError');
        const audio = new AudioContext();
        const room = audio.createMediaStreamDestination();
        window.microphones.push(room.stream.getAudioTracks()[0]);
        window.sayAloud = async (name) => {
          const bytes = Uint8Array.from(atob(clips[name]), (c) => c.charCodeAt(0));
          const source = audio.createBufferSource();
          source.buffer = await audio.decodeAudioData(bytes.buffer);
          source.connect(room);
          source.start();
        };
        return room.stream;
      };
    },
    { clips, microphone },
  );
  return context;
}

async function startCooking(page, api, username, steps) {
  await signUp(page, username, PASSWORD);
  const token = await api.signIn(username, PASSWORD);
  const item = (await api.call(token, '/ingredients', 'POST', { name: '番茄', unit: 'g' })).data.id;
  await api.call(token, '/recipes', 'POST', {
    name: '语音番茄',
    servings: 1,
    minutes: 10,
    equipment: ['炒锅'],
    steps,
    source: '语音测试',
    ingredients: [{ ingredient_id: item, quantity: '200', unit: 'g' }],
  });
  await page.getByRole('button', { name: '刷新库存', exact: true }).click();
  await useTab(page, '我的菜谱');
  await page.getByRole('button', { name: '开始做饭', exact: true }).click();
  await page.getByRole('button', { name: '开始做', exact: true }).click();
}

const lines = (page) => page.evaluate(() => window.lines);
const lastLine = async (page, expected) => {
  await page.waitForFunction((text) => window.lines.at(-1) === text, expected);
};
const say = (page, name) => page.evaluate((clip) => window.sayAloud(clip), name);

test('spoken commands move through the steps without touching the screen', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await kitchen(browser);
    const page = await openPage(context, server.url);
    await startCooking(page, makeApi(server.url), 'voice_cook', [
      '番茄切块',
      '中火炒 5-8 分钟',
      '装盘',
    ]);
    // Nothing listens or speaks until the cook asks for it.
    assert.deepEqual(await lines(page), []);
    assert.equal(await page.evaluate(() => window.microphones.length), 0);

    await page.getByRole('button', { name: '开启语音', exact: true }).click();
    await lastLine(page, '第1步。番茄切块');
    await waitText(page, /在听：下一步 · 上一步 · 再说一遍 · 用料/);
    assert.ok((await horizontalOverflow(page)) <= 1);

    await say(page, 'next');
    await waitText(page, /第 2 \/ 3 步/);
    await lastLine(page, '第2步。中火炒 5到8 分钟');
    await page.getByRole('img', { name: '已完成 1 / 3 步' }).waitFor();

    await say(page, 'ingredients');
    await lastLine(page, '要准备：番茄200 克。');
    await say(page, 'repeat');
    await page.waitForFunction(
      () => window.lines.filter((line) => line === '要准备：番茄200 克。').length === 2,
    );
    await say(page, 'previous');
    await waitText(page, /第 1 \/ 3 步/);
    await lastLine(page, '第1步。番茄切块');

    // The buttons read aloud too, and the last step says where to go from there.
    await page.getByRole('button', { name: '下一步', exact: true }).click();
    await page.getByRole('button', { name: '下一步', exact: true }).click();
    await lastLine(page, '第3步。装盘');
    await say(page, 'next');
    await lastLine(page, '步骤都念完了。做好以后，在屏幕上点做完了。');
    await waitText(page, /第 3 \/ 3 步/);

    // Finishing closes the microphone, and the next time cooking starts with voice on.
    await page.getByRole('button', { name: '做完了', exact: true }).click();
    await page.waitForFunction(() => window.microphones.every((t) => t.readyState === 'ended'));
    await reloadSignedIn(page, { waitUntil: 'domcontentloaded' });
    await page.getByRole('button', { name: '继续做', exact: true }).click();
    await page.getByRole('button', { name: '返回步骤', exact: true }).click();
    await waitText(page, /在听：/);
    await page.getByRole('button', { name: '关闭语音', exact: true }).click();
    await page.waitForFunction(() => window.microphones.every((t) => t.readyState === 'ended'));
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

test('the app does not obey its own voice, and a cook can still interrupt it', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await kitchen(browser);
    const page = await openPage(context, server.url);
    await startCooking(page, makeApi(server.url), 'voice_echo', ['把用料拌匀', '下锅']);
    await page.evaluate(() => (window.lineLength = 60_000));
    await page.getByRole('button', { name: '开启语音', exact: true }).click();
    await waitText(page, /在听：/);
    // The microphone picks up "用料" while the app is reading those very words.
    await say(page, 'ingredients');
    await page.waitForTimeout(2500);
    assert.deepEqual(await lines(page), ['第1步。把用料拌匀']);
    await say(page, 'next');
    await lastLine(page, '第2步。下锅');
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});

test('without a microphone the steps are still read aloud', async () => {
  const server = await startFixture(0);
  let browser;
  try {
    browser = await launchBrowser();
    const context = await kitchen(browser, { microphone: false });
    const page = await openPage(context, server.url);
    await startCooking(page, makeApi(server.url), 'voice_nomic', ['番茄切块', '装盘']);
    await page.getByRole('button', { name: '开启语音', exact: true }).click();
    await waitText(page, /没有麦克风权限，只能念步骤/);
    await lastLine(page, '第1步。番茄切块');
    await page.getByRole('button', { name: '下一步', exact: true }).click();
    await lastLine(page, '第2步。装盘');
    assert.deepEqual(page.problems, []);
  } finally {
    await browser?.close();
    await server.stop();
  }
});
