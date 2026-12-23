import assert from 'node:assert/strict'
import test from 'node:test'
import { previousFeedback } from '../src/previousFeedback.ts'

test('previous round shows the latest official decision even after a guest comments', () => {
  const discussion = { advisory: false, decision: 'pow_wow' }
  const approval = { advisory: false, decision: 'approved' }
  const guest = { advisory: true }
  assert.equal(previousFeedback([guest, discussion, approval]), discussion)
  assert.equal(previousFeedback([approval, guest, discussion]), approval)
  assert.equal(previousFeedback([guest, { advisory: true }]), guest)
  assert.equal(previousFeedback([]), undefined)
})
