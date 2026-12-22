// Run from frontend with node --experimental-strip-types --test test/reviewGroups.test.mjs on Node builds with TypeScript support.
import test from 'node:test'
import assert from 'node:assert/strict'
import { groupReviews } from '../src/components/reviewGroups.ts'

const review = (id, work_order, thread_key, project_slug = 'river') =>
  ({ id, work_order, thread_key, project_slug, created_at: String(id) })

const rows = [
  review(7, 'WO-002', 'shared'), review(6, 'WO-002', 'second'), review(5, 'WO-001', 'shared'),
  review(4, 'WO-002', 'shared', 'another'), review(3, '', 'question'),
  review(2, 'ART-011', 'question'), review(1, 'WO-002', 'shared'),
]
const ids = list => list.map(r => r.id)

test('group by game and WO across threads, retaining independent and legacy submissions', () => {
  const {orders, individual, unlinked} = groupReviews(rows, () => true)
  assert.deepEqual(orders.map(g => ids(g.rounds)), [[7, 6, 1], [5], [4]])
  assert.deepEqual(ids(orders[0].related), [5])
  assert.deepEqual(ids(orders[2].related), [])
  assert.deepEqual(individual.map(g => g.lead.id), ids(rows))
  assert.deepEqual(unlinked.map(g => g.lead.id), [3, 2])
})

test('filters pick the matching round and preserve the full visible WO history', () => {
  const {orders, individual} = groupReviews(rows, r => r.id === 6)
  assert.equal(orders.length, 1)
  assert.equal(orders[0].lead.id, 6)
  assert.deepEqual(ids(orders[0].rounds), [7, 6, 1])
  assert.deepEqual(ids(individual[0].rounds), [6])
})
