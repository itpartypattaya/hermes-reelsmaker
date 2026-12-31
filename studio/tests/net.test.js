import assert from 'node:assert/strict'
import test from 'node:test'
import { connect } from '../net.js'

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
