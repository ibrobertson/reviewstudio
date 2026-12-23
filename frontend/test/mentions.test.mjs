import assert from 'node:assert/strict'
import test from 'node:test'
import { addressedReply, insertMention, matchingUsers, mentionAt, mentionPattern } from '../src/mentions.ts'

test('reply addresses one person while preserving the draft and other mentions', () => {
  assert.equal(addressedReply('', 'bob', 30), '@bob ')
  assert.equal(addressedReply('Hi @alice!', 'bob', 30), '@bob Hi @alice!')
  assert.equal(addressedReply('Thanks @BoB.', 'bob', 30), 'Thanks @BoB.')
  assert.equal(addressedReply('Hello @bobby', 'bob', 30), '@bob Hello @bobby')
  assert.equal(addressedReply('full', 'bob', 4), null)
})

test('open only on a mention at the caret, including after punctuation or a line break', () => {
  for (const s of ['email@river', 'tést@river', '@@all', '.@river', '@_other', '@name ', '@' + 'x'.repeat(33)]) {
    assert.equal(mentionAt(s, s.length), null)
  }
  assert.equal(mentionAt('See\n@', 5).query, '')
  assert.equal(mentionAt('(@River.art-2_', 14).query, 'river.art-2_')
  assert.deepEqual(Array.from('x@a.io @two, @r.a-y_4'.matchAll(mentionPattern), m => m[1]), ['two', 'r.a-y_4'])
})

test('insert at the caret without removing surrounding text, punctuation or other mentions', () => {
  const draft = 'Hi @alice and @bad. Looks great!'
  const token = mentionAt(draft, draft.indexOf('@bad') + 2)
  assert.deepEqual(insertMention(draft, token, 'bob', 100), {text:'Hi @alice and @bob. Looks great!', caret:18})
  assert.deepEqual(insertMention('@b thanks', mentionAt('@b thanks', 2), 'bob', 100), {text:'@bob thanks', caret:5})
  assert.deepEqual(insertMention('@', mentionAt('@', 1), 'bob', 100), {text:'@bob ', caret:5})
  assert.deepEqual(insertMention('@jo-', mentionAt('@jo-', 4), 'jo-ann', 100), {text:'@jo-ann ', caret:8})
})

test('rank username prefixes above display name and substring matches', () => {
  const users = [
    {username:'guestartist', display_name:'Guest Artist'},
    {username:'sam', display_name:'Stella'},
    {username:'studio', display_name:'Studio'},
  ]
  assert.deepEqual(matchingUsers(users, 'st', 32).map(u => u.username), ['studio', 'sam', 'guestartist'])
  assert.deepEqual(matchingUsers(users, 'st', 3).map(u => u.username), ['sam'])
})

test('completion never overruns the field limit', () => {
  const token = mentionAt('@', 1)
  assert.deepEqual(insertMention('@', token, 'bob', 4), {text:'@bob', caret:4})
  assert.equal(insertMention('@', token, 'bob', 3), null)
})
