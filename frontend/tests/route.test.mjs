import test from 'node:test';
import assert from 'node:assert/strict';
import { PAGES, hashFor, pageFromHash } from '../.test-build/route.js';

test('every page round-trips through its hash', () => {
  for (const page of PAGES) assert.equal(pageFromHash(hashFor(page)), page);
});

test('empty, unknown and malformed hashes open today', () => {
  for (const hash of ['', '#', '#/', '#/nope', '#inventory/extra', '#/constructor', '#/__proto__'])
    assert.equal(pageFromHash(hash), 'today', hash);
});

test('a hash without the slash still works', () => {
  assert.equal(pageFromHash('#recipes'), 'recipes');
});
