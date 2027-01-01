import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'
import { connect, Refused, serverBroke } from '../net.js'

const CHUNK = 1 << 20

// The other side: a font in pieces of a megabyte. The first `breaks` answers are lost on their way.
const far = (file, breaks = 0) => {
  const asked = []
  const rest = async path => {
    asked.push(path)
    const at = +/at=(\d+)$/.exec(path)[1]
    if (at && breaks-- > 0) throw new Error('504 the line broke')
    return { data: file.subarray(at, at + CHUNK).toString('base64'), size: file.length }
  }
  return { asked, net: connect({ rest }) }
}
const font = size => Buffer.from(Uint8Array.from({ length: size }, (_, i) => (i * 7 + (i >> 11)) & 255))

test('a large font comes whole, in its order, once, and also over a line that breaks', async () => {
  const file = font(3 * CHUNK + 12345), { asked, net } = far(file, 1), loaded = []
  const load = async (name, pieces) => { loaded.push(name); return Buffer.concat(pieces) }
  const both = await Promise.all([net.font('r-1', 'noto-sans-sc-1', load), net.font('r-1', 'noto-sans-sc-1', load)])
  assert.ok(both[0].equals(file) && both[1] === both[0])
  assert.deepEqual(loaded, ['noto-sans-sc-1'])
  assert.equal(asked.length, 5, 'four pieces and one of them again')
})

test('a small font is one question, and a refused one is asked for again later', async () => {
  const file = font(1000), { asked, net } = far(file)
  assert.ok((await net.font('r-1', 'Inter', async (_, pieces) => Buffer.concat(pieces))).equals(file))
  assert.equal(asked.length, 1)
  let gone = true
  const shy = connect({ rest: async () => gone ? { refused: { code: 'gone', text: '' } } : { data: '', size: 0 } })
  await assert.rejects(shy.font('r-1', 'x', async () => 1))
  gone = false
  assert.equal(await shy.font('r-1', 'x', async () => 1), 1)
})

test('a video whose line broke goes on from where it was, and another one begins anew', () => hurried(async () => {
  const file = font(9 * CHUNK + 77), asked = [], said = []
  let down = false
  const net = connect({ rest: async path => {
    const at = +/at=(\d+)$/.exec(path)[1]
    if (at >= 6 * CHUNK && down) throw new Error('504: the line broke')
    asked.push(path)
    return { data: file.subarray(at, at + CHUNK).toString('base64') }
  } })
  const video = number => net.video('r-1', 'base', { file: number, size: file.length }, percent => said.push(percent))
  down = true
  await assert.rejects(video(3))
  assert.equal(asked.length, 6)
  down = false
  said.length = 0
  assert.ok(Buffer.from(await (await video(3)).arrayBuffer()).equals(file), 'whole and in its order')
  assert.equal(asked.length, 10, 'only what had not come is asked for')
  assert.ok(said[0] >= 60, `the count goes on from ${said[0]} %`)
  down = true
  await assert.rejects(video(3))
  down = false
  asked.length = 0
  assert.equal((await video(4)).size, file.length)
  assert.equal(asked.length, 10, 'no piece of another video is taken')
}))

// The agent's side, as the upload of a file sees it: `answer(path, body)` may throw.
const sending = (size, answer) => {
  const said = [], asked = []
  const net = connect({ rest: async (path, { body }) => { asked.push(path); return answer(path, body, asked) } })
  const file = new File([new Uint8Array(size)], 'море.mp4')
  return { said, asked, go: () => net.upload('r-1', file, { state: 'go' }, facts => said.push(facts.state)) }
}
const hurried = async act => { // the waits between the tries are not worth waiting for here
  const real = globalThis.setTimeout
  globalThis.setTimeout = done => setImmediate(done)
  try { return await act() } finally { globalThis.setTimeout = real }
}

test('an error of the server is tried a few times, called by its name and then given up', () => hurried(async () => {
  let broken = true
  const { said, asked, go } = sending(1000, async path => {
    if (path.endsWith('/upload')) return { upload: 'u-1', have: 0 }
    if (broken && asked.length < 100) throw new Error("Error invoking remote method 'hermes:api': Error: 500: Internal Server Error")
    return { have: 1000, source: 's1' }
  })
  await assert.rejects(go(), error => error.code === 'server')
  assert.ok(asked.length < 20, `asked ${asked.length} times`)
  assert.ok(!said.includes('broken') && said.includes('stumbled'), 'nobody says that the connection broke')
  broken = false
  assert.equal((await go()).source, 's1')
}))

test('an upload outlives a connection that is away for long', () => hurried(async () => {
  const lost = ['fetch failed', '502: Bad Gateway', '504: <html>', 'net::ERR_INTERNET_DISCONNECTED', '503: no agent']
  let left = 40
  const { said, go } = sending(1000, async path => {
    if (left-- > 0) throw new Error(lost[left % lost.length])
    return path.endsWith('/upload') ? { upload: 'u-1', have: 0 } : { have: 1000, source: 's1' }
  })
  assert.equal((await go()).source, 's1')
  assert.ok(said.includes('broken') && !said.includes('stumbled'))
}))

test('what is asked again after a break is one choice, and a file chosen once more is another', () => hurried(async () => {
  const choices = []
  let lost = 2
  const { go } = sending(1000, async (path, { choice }) => {
    if (path.endsWith('/upload')) return { upload: 'u-1', have: 1000 }
    choices.push(choice)
    if (lost-- > 0) throw new Error('fetch failed')
    return { have: 1000, source: 's1' }
  })
  await go()
  await go()
  assert.equal(choices.length, 4)
  assert.ok(choices[0] && choices[0].length <= 40)
  assert.deepEqual(choices.map(each => each === choices[0]), [true, true, true, false])
}))

test('a picture that did not come says whether it is worth asking again', async () => {
  let answer
  const net = connect({ rest: async () => { if (answer instanceof Error) throw answer; return answer } })
  const why = given => { answer = given; return net.still('r-1', 's1', 5).then(() => 'came', error => Boolean(error.later)) }
  assert.equal(await why({ pictures: {}, late: ['s1:5'] }), true, 'the machine was busy')
  assert.equal(await why(new Error('504: ')), true, 'the line broke')
  assert.equal(await why({ pictures: {} }), false, 'the film is damaged')
  assert.equal(await why({ refused: { code: 'no_libraries', text: '' } }), false)
  assert.equal(await why({ pictures: { 's1:5': 'AAAA' } }), 'came', 'nothing of it is remembered')
})

test('an error of the server and a broken line are told apart', () => {
  const kind = text => serverBroke(new Error(text))
  assert.deepEqual(['500: Internal Server Error', "Error invoking remote method 'x': Error: 500: at 504"].map(kind), [true, true])
  assert.deepEqual(['502: Bad Gateway', '503: ', '504: 500', '522: ', '404: ', 'fetch failed', 'Timed out connecting to Hermes backend after 500ms', 'Expected JSON from http://127.0.0.1:9119/api/reel/r-1/video/base/500?at=0 but got HTML (status 200)'].map(kind), Array(8).fill(false))
  assert.equal(serverBroke(new Refused({ code: 'refused', text: 'only 500 letters' })), false)
})

test('the end of an upload is waited for longer than the agent may work on it', async () => {
  const limit = +/TAKE_LIMIT = (\d+)/.exec(readFileSync(new URL('../../dashboard/engine.py', import.meta.url), 'utf8'))[1]
  const waits = []
  const net = connect({ rest: async (path, { timeoutMs }) => { if (path.endsWith('/end')) waits.push(timeoutMs); return path.endsWith('/upload') ? { upload: 'u-1', have: 9 } : { source: 's1' } } })
  await net.upload('r-1', new File([new Uint8Array(9)], 'a.mp4'), { state: 'go' }, () => {})
  assert.ok(waits[0] > limit * 1000, `${waits[0]} ms, and the agent has ${limit} s: nobody would hear that the time was up`)
})
