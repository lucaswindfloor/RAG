import test from 'node:test'
import assert from 'node:assert/strict'

import { appendTimestampIfNeeded, sanitizeFileName } from './files.js'

test('sanitizeFileName replaces invalid characters', () => {
  assert.equal(sanitizeFileName('a:b?.md'), 'a_b_.md')
})

test('appendTimestampIfNeeded keeps extension', () => {
  const filename = appendTimestampIfNeeded('demo.txt')
  assert.match(filename, /^demo-\d+\.txt$/)
})
