import assert from 'node:assert/strict'
import test from 'node:test'
import { send } from '../chat.js'
import { isClosed, isOpen, scoreOf } from '../model.js'

const QUICK = { settle: 0, tries: 5, pause: 0 }

// Chats as Hermes has them. Only the one on the screen takes a message. One that is being read says
// yes and takes nothing. Its words and its agent come apart, and `openSession` waits for one of them.
function hermes({ seen = null, reading = false, late = 0, profile = 'default', busy = false, silent = false } = {}) {
  const got = [], opened = [], heard = new Set()
  let waits = new Set([true, false])
  const turn = now => { busy = now; for (const each of heard) each(now) }
  const host = {
    state: { profile: { get: () => profile }, gatewayProfile: { get: () => 'default' }, busy: { get: () => busy, listen: each => { heard.add(each); return () => heard.delete(each) } } },
    composer: { submit: (id, text) => {
      if (seen === null || id !== seen || late-- > 0) return false
      if (!reading) { got.push([seen, text]); if (!silent) setTimeout(() => { turn(true); turn(false) }, 0) }
      return true
    } },
    openSession: async (id, options) => {
      if (seen !== id) { seen = id; reading = true; waits = new Set([true, false]) }
      if (opened.at(-1)?.[0] !== id) opened.push([id, options.profile])
      waits.delete(Boolean(options.expectHistory))
      if (!waits.size) reading = false
    },
    newChat: async () => { opened.push(['new']); seen = 'new'; reading = false }
  }
  return { host, got, opened, heard }
}

test('the words go to the chat of the reel, also when another one is on the screen', async () => {
  const { host, got, opened, heard } = hermes({ seen: 'other', late: 3 })
  assert.equal(await send(host, 'own', 'тише', QUICK), 'sent')
  assert.deepEqual([got, opened, heard.size], [[['own', 'тише']], [['own', undefined]], 0])
})

test('a chat on the screen that is still being read is waited for', async () => {
  const { host, got } = hermes({ seen: 'own', reading: true })
  assert.equal(await send(host, 'own', 'тише', QUICK), 'sent')
  assert.deepEqual(got, [['own', 'тише']])
})

test('without a chat an empty one on the screen is taken, else a new one is begun', async () => {
  const beside = hermes({ seen: 'new' }), alone = hermes()
  assert.equal(await send(beside.host, '', 'тише', QUICK), 'sent')
  assert.equal(await send(alone.host, '', 'тише', QUICK), 'sent')
  assert.deepEqual([beside.opened.length, alone.opened.length], [0, 1])
  assert.deepEqual([beside.got, alone.got], [[['new', 'тише']], [['new', 'тише']]])
})

test('behind the page of the Studio an empty chat says yes and takes nothing: one is opened first', async () => {
  const { host, got, opened } = hermes({ seen: 'new', reading: true })
  assert.equal(await send(host, '', 'тише', { ...QUICK, page: true }), 'sent')
  assert.deepEqual([got, opened], [[['new', 'тише']], [['new']]])
})

test('a chat that does not open gets nothing, and nobody else does', async () => {
  const { host, got } = hermes({ seen: 'other' })
  host.openSession = async () => { throw new Error('Timed out loading') }
  assert.equal(await send(host, 'own', 'тише', QUICK), 'failed')
  assert.deepEqual(got, [])
})

test('a yes without an agent at work is not taken for sent, and not repeated', async () => {
  const { host, got } = hermes({ silent: true })
  assert.equal(await send(host, 'own', 'тише', QUICK), 'unsure')
  assert.equal(got.length, 1)
})

test('an agent that is at work already hears it', async () => {
  const { host } = hermes({ busy: true, silent: true })
  assert.equal(await send(host, 'own', 'тише', QUICK), 'sent')
})

test('the chat of another agent is opened at that agent', async () => {
  const { host, opened } = hermes({ profile: 'second' })
  await send(host, 'own', 'тише', QUICK)
  assert.deepEqual(opened, [['own', 'second']])
})

test('a point is closed by code, by the yes of the person, or when it is not needed', () => {
  const looked = { state: 'done', check: 'look' }
  const all = [{ state: 'done', check: 'code' }, looked, { ...looked, agreed: true }, { state: 'skipped', check: 'look' }, ...['todo', 'failed', 'recheck'].map(state => ({ state, check: 'look' }))]
  assert.deepEqual(all.map(isClosed), [true, false, true, true, false, false, false])
  assert.deepEqual(all.map(isOpen), [false, false, false, false, true, true, true])
  assert.deepEqual(scoreOf(all), [3, 6], 'what is not needed is not counted')
})
