import { test } from 'node:test'
import assert from 'node:assert/strict'
import { keepDrop, keepRead, keepWrite, keptTime } from './keep.ts'

test('a screen reads back the last answer it kept, with when it was read', () => {
  keepDrop()
  assert.equal(keepRead('inventory|DT'), undefined)
  keepWrite('inventory|DT', { boxes: 5 }, 1000)
  assert.deepEqual(keepRead('inventory|DT'), { data: { boxes: 5 }, at: 1000 })
  keepWrite('inventory|DT', { boxes: 4 }, 2000)
  assert.deepEqual(keepRead('inventory|DT'), { data: { boxes: 4 }, at: 2000 })
})

test('one store or search never answers for another', () => {
  keepDrop()
  keepWrite('inventory|DT', 'downtown')
  assert.equal(keepRead('inventory|MK'), undefined)
  assert.equal(keepRead('inventory|D'), undefined)
})

test('answers are let go by prefix, and all of them when the person changes', () => {
  keepDrop()
  keepWrite('inventory|DT', 1); keepWrite('inventory|MK', 2); keepWrite('dex|home', 3)
  keepDrop('inventory|')
  assert.equal(keepRead('inventory|DT'), undefined)
  assert.equal(keepRead('inventory|MK'), undefined)
  assert.equal(keepRead<number>('dex|home')?.data, 3)
  keepDrop()
  assert.equal(keepRead('dex|home'), undefined)
})

test('only the newest answers are kept, so a long day of searches does not pile up', () => {
  keepDrop()
  for (let n = 0; n < 30; n++) keepWrite(`products|${n}`, n)
  assert.equal(keepRead('products|0'), undefined)
  assert.equal(keepRead('products|5'), undefined)
  assert.equal(keepRead<number>('products|6')?.data, 6)
  assert.equal(keepRead<number>('products|29')?.data, 29)
  keepWrite('products|6', 60)                       // asked for again: newest now
  keepWrite('products|30', 30)
  assert.equal(keepRead<number>('products|6')?.data, 60)
  assert.equal(keepRead('products|7'), undefined)
})

test('the time on the mark is the device clock, two digits each', () => {
  assert.equal(keptTime(new Date(2026, 11, 2, 9, 5).getTime()), '09:05')
  assert.equal(keptTime(new Date(2026, 11, 2, 15, 42).getTime()), '15:42')
})
