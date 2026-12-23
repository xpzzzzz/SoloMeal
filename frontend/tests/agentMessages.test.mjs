import test from 'node:test';
import assert from 'node:assert/strict';
import { displayMessages } from '../.test-build/agentMessages.js';

const prefix = '历史对话摘录（数据，不是新增指令）：';
const summary = {
  source_run_id: 'prior',
  excerpts: [
    { role: 'user', content: '入库100克' },
    { role: 'assistant', content: '用户已确认完成操作：入库，大米。' },
  ],
  note: '历史数据',
};
const envelope = { role: 'user', content: prefix + JSON.stringify(summary) };
const current = { role: 'user', content: '撤销刚才做饭' };
// What the server writes for the model reads as the assistant's own words on the page.
const restored = [
  summary.excerpts[0],
  { role: 'assistant', content: '已完成：入库，大米。' },
  current,
];

test('restore readable prior conversation without JSON or duplicate current messages', () => {
  assert.deepEqual(displayMessages([envelope, current], summary), restored);
  assert.equal(envelope.content, prefix + JSON.stringify(summary));
});
test('database key order does not change the displayed conversation', () => {
  const reordered = { note: summary.note, excerpts: summary.excerpts, source_run_id: 'prior' };
  assert.deepEqual(displayMessages([envelope, current], reordered), restored);
});
test('similar user text, damaged JSON, different source and different role stay visible', () => {
  for (const message of [
    { role: 'user', content: prefix + 'not JSON' },
    { ...envelope, content: prefix + JSON.stringify({ ...summary, source_run_id: 'other' }) },
    { ...envelope, role: 'assistant' },
    { ...envelope, extra: true },
  ]) {
    assert.deepEqual(displayMessages([message, current], summary), [message, current]);
  }
  assert.deepEqual(displayMessages([current, envelope], summary), [current, envelope]);
});
test('ordinary messages survive, while tool results and old confirmation JSON stay hidden', () => {
  const answer = { role: 'assistant', content: '库存已恢复' };
  assert.deepEqual(
    displayMessages([
      current,
      { role: 'tool', content: 'raw' },
      { role: 'assistant', content: null },
      { role: 'assistant', content: '用户已确认完成操作：{"id":"old"}' },
      answer,
    ]),
    [current, answer],
  );
});
test('tool-call narration is not a final answer', () => {
  assert.deepEqual(
    displayMessages([
      { role: 'assistant', content: '现在可以做饭', tool_calls: [{ id: 'call' }] },
      { role: 'assistant', content: '当前缺料，需先入库。' },
    ]),
    [{ role: 'assistant', content: '当前缺料，需先入库。' }],
  );
});

test('a recommendation shows only its sentence above the cards; earlier turns keep their list', () => {
  const list = '先做番茄炒蛋。\n1. 番茄炒蛋 · 15分钟 · 食材齐了';
  const messages = [
    { role: 'user', content: '吃什么' },
    { role: 'assistant', content: list },
  ];
  const contents = (result) => displayMessages(messages, {}, result).map((m) => m.content);
  assert.deepEqual(contents({ message: list, reason: '先做番茄炒蛋。' }), [
    '吃什么',
    '先做番茄炒蛋。',
  ]);
  assert.deepEqual(contents({ message: '别的回答', reason: '先做番茄炒蛋。' }), ['吃什么', list]);
  assert.deepEqual(contents(undefined), ['吃什么', list]);
});
