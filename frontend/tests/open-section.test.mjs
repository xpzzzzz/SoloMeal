import assert from 'node:assert/strict';
import test from 'node:test';
import { openSection } from '../.test-build/openSection.js';

function fakeDetails() {
  const calls = [];
  return {
    calls,
    tagName: 'DETAILS',
    open: false,
    scrollIntoView: () => calls.push('scroll'),
    querySelector: () => ({ focus: () => calls.push('focus') }),
  };
}

function frames() {
  const queue = [];
  return {
    next: (callback) => queue.push(callback),
    run(count) {
      for (let i = 0; i < count && queue.length; i += 1) queue.shift()();
    },
    get pending() {
      return queue.length;
    },
  };
}

test('a section on a page that renders a few frames later still opens', () => {
  // The caller switches tabs and asks for the section in the same tick; React may not have
  // rendered the page by the first animation frame.
  const element = fakeDetails();
  const clock = frames();
  let rendered = false;
  openSection('recipe-recommendations', {
    nextFrame: clock.next,
    find: (id) => (rendered && id === 'recipe-recommendations' ? element : null),
  });
  clock.run(2);
  assert.equal(element.open, false);
  rendered = true;
  clock.run(1);
  assert.equal(element.open, true);
  assert.deepEqual(element.calls, ['scroll', 'focus']);
  assert.equal(clock.pending, 0);
});

test('a section that never appears stops being looked for', () => {
  const clock = frames();
  openSection('missing', { nextFrame: clock.next, find: () => null, frames: 5 });
  clock.run(100);
  assert.equal(clock.pending, 0);
});

test('a section that is not a details element is only scrolled to', () => {
  const element = { ...fakeDetails(), tagName: 'SECTION' };
  const clock = frames();
  openSection('plain', { nextFrame: clock.next, find: () => element });
  clock.run(1);
  assert.equal(element.open, false);
  assert.deepEqual(element.calls, ['scroll', 'focus']);
});
