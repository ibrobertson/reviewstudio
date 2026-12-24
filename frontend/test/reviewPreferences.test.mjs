import test from 'node:test'
import assert from 'node:assert/strict'
import { defaults, loadPreferences, savePreferences, recordReview, recentReviews } from '../src/components/reviewPreferences.ts'

const storage = new Map()
Object.defineProperty(globalThis, 'localStorage', {
  value: {
    getItem: key => storage.get(key) ?? null,
    setItem: (key, value) => storage.set(key, value),
  },
})

test('library preferences are scoped and tolerate broken or obsolete values', () => {
  savePreferences('library.1.river', { ...defaults, statusFilter: 'answered', libraryLayout: 'list' })
  assert.equal(loadPreferences('library.1.river').statusFilter, 'answered')
  assert.equal(loadPreferences('library.1.river').libraryLayout, 'list')
  assert.deepEqual(loadPreferences('library.2.river'), defaults)
  assert.deepEqual(loadPreferences('library.1.cloud'), defaults)
  storage.set('bad', '{')
  assert.deepEqual(loadPreferences('bad'), defaults)
  storage.set('old', '{"reviewMode":"no","holderFilter":"bad","libraryLayout":false,"savedReviews":"true"}')
  assert.deepEqual(loadPreferences('old'), defaults)
})

test('recent reviews are unique, account specific and restricted to visible summaries', () => {
  const visible = [{id:'one'}, {id:'two'}]
  for (const id of ['one','two','one','removed']) recordReview(9, id)
  assert.deepEqual(recentReviews(9, visible), visible)
  assert.deepEqual(recentReviews(10, visible), [])
  recordReview(null, 'two')
  assert(!storage.has('reviewstudio.recent.null'))
  const many = Array.from({length:45}, (_,i)=>({id:String(i)}))
  for (const r of many) recordReview(9,r.id)
  assert.deepEqual(recentReviews(9,many), many.slice(-5).reverse())
  assert.deepEqual(recentReviews(9,visible), [])
})
