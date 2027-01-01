import assert from 'node:assert/strict'
import test from 'node:test'
import { send } from '../chat.js'
import { isClosed, isOpen, scoreOf } from '../model.js'

// Chats as Hermes has them: only the one on the screen takes a message, and one that was just
// opened takes it a little later.
function hermes({ seen = null, known = [], late = 0, profile = 'default' } = {}) {
  const got = [], opened = []
  let ready = 0
  const show = id => { seen = id; ready = late }
  const host = {
    state: { profile: { get: () => profile }, gatewayProfile: { get: () => 'default' } },
    composer: { submit: (id, text) => { if (seen === null || (id ?? seen) !== seen || ready-- > 0) return false; got.push([seen, text]); return true } },
    openSession: async (id, options) => { opened.push([id, options.profile]); if (!known.includes(id)) throw new Error('gone'); show(id) },
    newChat: async () => { opened.push(['new']); show('new') }
  }
  return { host, got, opened }
}

test('the words go to the chat of the reel, also when another one is on the screen', async () => {
  const { host, got, opened } = hermes({ seen: 'other', known: ['own'], late: 3 })
  assert.equal(await send(host, 'own', 'тише', 25, 0), true)
  assert.deepEqual(got, [['own', 'тише']])
  assert.deepEqual(opened, [['own', undefined]])
})

test('a chat that is on the screen is not opened again', async () => {
  const { host, got, opened } = hermes({ seen: 'own' })
  assert.equal(await send(host, 'own', 'тише', 25, 0), true)
  assert.deepEqual([got.length, opened.length], [1, 0])
})

test('a reel without a chat takes the one on the screen, and a new one when there is none', async () => {
  const beside = hermes({ seen: 'other' }), alone = hermes({ late: 2 })
  assert.equal(await send(beside.host, '', 'тише', 25, 0), true)
  assert.equal(await send(alone.host, '', 'тише', 25, 0), true)
  assert.deepEqual([beside.got, alone.got], [[['other', 'тише']], [['new', 'тише']]])
})

test('when the chat of the reel was deleted, a new one is begun', async () => {
  const { host, got } = hermes({ seen: 'other' })
  assert.equal(await send(host, 'gone', 'тише', 25, 0), true)
  assert.deepEqual(got, [['new', 'тише']])
})

test('the chat of another agent is opened at that agent', async () => {
  const { host, opened } = hermes({ known: ['own'], profile: 'second' })
  await send(host, 'own', 'тише', 25, 0)
  assert.deepEqual(opened, [['own', 'second']])
})

test('what no chat has taken is told apart, and is never sent twice', async () => {
  const never = hermes({ known: ['own'], late: 1000 })
  assert.equal(await send(never.host, 'own', 'тише', 5, 0), false)
  assert.equal(never.got.length, 0)
  const broken = hermes()
  broken.host.newChat = async () => { throw new Error('no connection') }
  assert.equal(await send(broken.host, '', 'тише', 5, 0), false)
})

test('a point is closed by code, by the yes of the person, or when it is not needed', () => {
  const looked = { state: 'done', check: 'look' }
  const all = [{ state: 'done', check: 'code' }, looked, { ...looked, agreed: true }, { state: 'skipped', check: 'look' }, ...['todo', 'failed', 'recheck'].map(state => ({ state, check: 'look' }))]
  assert.deepEqual(all.map(isClosed), [true, false, true, true, false, false, false])
  assert.deepEqual(all.map(isOpen), [false, false, false, false, true, true, true])
  assert.deepEqual(scoreOf(all), [3, 6], 'what is not needed is not counted')
})
