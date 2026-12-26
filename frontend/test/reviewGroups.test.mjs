// Run from frontend with node --experimental-strip-types --test test/reviewGroups.test.mjs on Node builds with TypeScript support.
import test from 'node:test'
import assert from 'node:assert/strict'
import { groupReviews, historyByOrder, orderRoute } from '../src/components/reviewGroups.ts'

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

test('production history spans discussions but excludes other games, orders and unlinked rows', () => {
  const history = historyByOrder([...rows, review(0, 'wo_2', 'older')], 'river')
  assert.deepEqual([...history.keys()], ['WO-002', 'WO-001'])
  assert.deepEqual(ids(history.get('WO-002')), [7, 6, 1, 0])
})

test('filters pick the matching round and preserve the full visible WO history', () => {
  const {orders, individual} = groupReviews(rows, r => r.id === 6)
  assert.equal(orders.length, 1)
  assert.equal(orders[0].lead.id, 6)
  assert.deepEqual(ids(orders[0].rounds), [7, 6, 1])
  assert.deepEqual(ids(orders[0].matches), [6])
  assert.deepEqual(ids(individual[0].rounds), [6])
})

test('work order links preserve project scope and reject ambiguous references', () => {
  assert.deepEqual(orderRoute('first', 'wo_09'), { id: 'WO-009', href: '/?project=first&view=production&wo=WO-009' })
  assert.equal(orderRoute('second', 'WO-009').href, '/?project=second&view=production&wo=WO-009')
  assert.equal(orderRoute('first', 'WO-1042').id, 'WO-1042')
  for (const project of ['all', '']) assert.equal(orderRoute(project, 'WO-003'), null)
  for (const id of ['ART-011', 'Review', 'see WO-009', '', 'WO-100?project=other']) {
    assert.equal(orderRoute('first', id), null)
  }
})

test('the library and next-review navigation share the filtered children of each parent', () => {
  const { orders, individual, unlinked } = groupReviews(rows, r => r.id !== 6)
  assert.deepEqual(orders.map(g => ids(g.matches)), [[7, 1], [5], [4]])
  assert.deepEqual(orders.flatMap(g => ids(g.matches)), [7, 1, 5, 4])
  assert.deepEqual(unlinked.flatMap(g => ids(g.matches)), [3, 2])
  assert.deepEqual(individual.flatMap(g => ids(g.matches)), [7, 5, 4, 3, 2, 1])
})
