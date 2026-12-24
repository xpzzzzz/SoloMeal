import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  ingredientLine,
  isOwnVoice,
  LAST_STEP_LINE,
  mandarinVoice,
  PHRASES,
  SHOWN_PHRASES,
  speakable,
  stepLine,
} from '../.test-build/voice/commands.js';

test('every phrase is spelled in tokens the recognizer knows', () => {
  const known = new Set(
    readFileSync(new URL('../src/voice/model/tokens.txt', import.meta.url), 'utf8')
      .split('\n')
      .map((line) => line.split(' ')[0]),
  );
  for (const phrase of PHRASES)
    for (const spelling of phrase.tokens)
      for (const token of spelling.split(' '))
        assert.ok(known.has(token), `${phrase.text}: ${token}`);
  for (const text of SHOWN_PHRASES) assert.ok(PHRASES.some((p) => p.text === text));
});

test('a command inside the text being read is the app itself, not the cook', () => {
  assert.ok(isOwnVoice('ingredients', '第1步。把用料拌匀'));
  assert.ok(isOwnVoice('next', '第2步。下一锅再放剩下的一半'));
  assert.ok(!isOwnVoice('next', '第1步。把用料拌匀'));
  assert.ok(!isOwnVoice('next', ''));
});

test("the app's own lines contain no command", () => {
  const own = [
    LAST_STEP_LINE,
    stepLine(['洗米'], 0),
    ingredientLine([{ name: '番茄', amount: '200 克' }]),
  ];
  for (const line of own) for (const p of PHRASES) assert.ok(!isOwnVoice(p.command, line), line);
});

test('steps are written the way they are said', () => {
  assert.equal(speakable('煮5-8分钟'), '煮5到8分钟');
  assert.equal(speakable('煮 3 ~ 5 分钟'), '煮 3到5 分钟');
  assert.equal(speakable('烤箱180℃，盐2g，水300ml'), '烤箱180度，盐2克，水300毫升');
  assert.equal(speakable('加 1.5kg 肉'), '加 1.5千克 肉');
  assert.equal(speakable('番茄切块'), '番茄切块');
  assert.equal(stepLine(['洗米', '加水'], 1), '第2步。加水');
});

test('a voice on the device is chosen before one that needs a server', () => {
  const google = { lang: 'zh-CN', name: 'Google 普通话（中国大陆）', localService: false };
  const online = { lang: 'zh-CN', name: 'Microsoft Xiaoxiao Online', localService: false };
  const local = { lang: 'zh_CN', name: 'Microsoft Huihui', localService: true };
  const others = [
    { lang: 'en-US', name: 'David', localService: true },
    { lang: 'zh-HK', name: 'Tracy', localService: true },
  ];
  assert.equal(mandarinVoice([...others, google, online, local]), local);
  assert.equal(mandarinVoice([...others, google, online]), online);
  assert.equal(mandarinVoice([google]), google);
  assert.equal(mandarinVoice(others), undefined);
});
