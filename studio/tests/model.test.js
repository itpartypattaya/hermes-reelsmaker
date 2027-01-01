import assert from 'node:assert/strict'
import test from 'node:test'
import { describe, dropClip, heard, marks, moveOver, pictureAt, placesOf, plan, sameColour, shiftClip, shiftMusic, short, shots, staleBy, standing, stepOver, textOf, toneOf, trimClip, withCard, written } from '../model.js'
import { STRINGS } from '../strings.js'

// c1: words w1..w4 of s1; c2: a silent shot; c3: words w9..w11 of s1. 10 frames a word.
const word = (n, start) => ({ id: `w${n}`, to: `w${n}`, text: `слово${n}`, start, end: start + 8 })
const reel = (more = {}) => ({
  length: 130,
  footage: 130,
  clips: [
    { clip: 'c1', src: 's1', at: 0, n: 40, first: 0, trim: [0, 0], limit: 300, kind: 'video', words: [1, 2, 3, 4].map((n, i) => word(n, i * 10)) },
    { clip: 'c2', src: 's2', at: 40, n: 60, first: 20, trim: [0, 0], limit: 90, kind: 'video', words: [] },
    { clip: 'c3', src: 's1', at: 100, n: 30, first: 80, trim: [0, 0], limit: 300, kind: 'video', words: [9, 10, 11].map((n, i) => word(n, 100 + i * 10)) }
  ],
  cuts: [], scenes: [], inserts: [], ...more
})
const insert = { type: 'insert', id: 'i1', src: 's3', in: 5, start: 10, end: 28, at: [{ clip: 'c1', from: 'w2', to: 'w3' }] }

test('a clip dropped behind the middle of the next one goes after it', () => {
  assert.deepEqual(dropClip(reel(), 'c1', 71).edit, { op: 'move', clip: 'c1', after: 'c2' })
  assert.deepEqual(dropClip(reel(), 'c3', 5).edit, { op: 'move', clip: 'c3', after: 'start' })
  assert.deepEqual(dropClip(reel(), 'c1', 900).edit, { op: 'move', clip: 'c1', after: 'c3' }, 'past the end is the end')
})

test('a clip dropped where it stood makes no revision', () => {
  assert.equal(dropClip(reel(), 'c2', 69).edit, null)
  assert.equal(dropClip(reel(), 'c1', 3).edit, null)
})

test('the keys move a clip one place and stop at the ends', () => {
  assert.deepEqual(shiftClip(reel(), 'c1', 1), { op: 'move', clip: 'c1', after: 'c2' })
  assert.deepEqual(shiftClip(reel(), 'c2', -1), { op: 'move', clip: 'c2', after: 'start' })
  assert.equal(shiftClip(reel(), 'c1', -1), null)
  assert.equal(shiftClip(reel(), 'c3', 1), null)
})

test('a trim adds to the shift made before and never goes past the source or eats the clip', () => {
  const clip = { ...reel().clips[1], trim: [2, -4] }
  assert.deepEqual(trimClip(clip, 0, 6), { by: 6, n: 54, edit: { op: 'trim', clip: 'c2', trim: [8, -4] } })
  assert.equal(trimClip(clip, 0, -50).by, -20, 'the source begins 20 frames earlier')
  assert.equal(trimClip(clip, 1, 50).by, 10, 'the source has 90 frames')
  assert.equal(trimClip(clip, 1, -500).n, 15)
})

test('a clip of one short word is never made longer by a button that shortens', () => {
  const short = { ...reel().clips[0], first: 30, n: 9 }
  assert.equal(trimClip(short, 0, 6).edit, null)
  assert.equal(trimClip(short, 1, -6).edit, null)
  assert.equal(trimClip(short, 1, 6).n, 15)
})

test('a photo can stay longer, but has no beginning to cut from', () => {
  const photo = { ...reel().clips[1], kind: 'photo', first: 0, limit: null }
  assert.equal(trimClip(photo, 1, 900).n, 960)
  assert.equal(trimClip(photo, 0, 10).edit, null)
})

test('an insert goes to the nearest word and keeps its length in words', () => {
  const moved = moveOver(reel(), insert, 113)
  assert.deepEqual(moved.edit, { op: 'change_insert', insert: 'i1', at: { clip: 'c3', from: 'w10', to: 'w11' } })
  assert.equal(moved.said, 'слово10')
  assert.deepEqual(moveOver(reel(), insert, 122).edit.at, { clip: 'c3', from: 'w10', to: 'w11' }, 'it stops where both words still fit')
})

// c1: w1..w6, c2: w7..w12, no pause between them; then a silent shot of 60 frames; c4: w13..w20.
const speech = () => {
  const said = (clip, first, count, at) => ({ clip, src: 's1', at, n: count * 10, first: first * 10, words: Array.from({ length: count }, (_, i) => word(first + i, at + i * 10)) })
  return { length: 260, footage: 260, cuts: [], inserts: [], scenes: [], clips: [said('c1', 1, 6, 0), said('c2', 7, 6, 60), { clip: 'c3', src: 's2', at: 120, n: 60, first: 20, words: [] }, said('c4', 13, 8, 180)] }
}
// Where the project puts an address, as Reel.frames of the core counts it.
const put = (item, edit) => {
  const all = speech(), at = [edit.at].flat(), edge = (part, end) => {
    const clip = all.clips.find(each => each.clip === part.clip)
    if ('frame' in part) return clip.at + (end ? part.to_frame : part.frame) - clip.first
    const found = clip.words.find(each => each.id === (end ? part.to : part.from))
    return end ? found.end : found.start
  }
  for (const [i, part] of at.entries()) if (i) { // the next part begins with its clip, the one before ends with its own
    const before = at[i - 1], clip = all.clips.findIndex(each => each.clip === part.clip)
    assert.equal(all.clips[clip - 1].clip, before.clip)
    assert.equal(edge(part, false), all.clips[clip].at)
    assert.ok('to' in before ? before.to === all.clips[clip - 1].words.at(-1).to : before.to_frame === all.clips[clip - 1].first + all.clips[clip - 1].n)
  }
  return { ...item, start: edge(at[0], false), end: edge(at.at(-1), true), at }
}
const title = put({ type: 'scene', scene: 'hook', id: 'g1' }, { at: { clip: 'c1', from: 'w1', to: 'w5' } })
const wordsIn = item => speech().clips.flatMap(clip => clip.words).filter(each => each.start >= item.start && each.start < item.end).length

test('a title taken to the end of its clip goes on into the next one and keeps its words', () => {
  const moved = put(title, moveOver(speech(), title, 41).edit)
  assert.deepEqual(moved.at, [{ clip: 'c1', from: 'w5', to: 'w6' }, { clip: 'c2', from: 'w7', to: 'w9' }])
  assert.equal(moveOver(speech(), moved, 42).edit, null, 'put back on its own word it makes no revision')
  assert.deepEqual(moveOver(speech(), moved, 0).edit.at, { clip: 'c1', from: 'w1', to: 'w5' })
})

test('at the end of the speech a title stops where all its words fit', () => {
  assert.deepEqual(moveOver(speech(), title, 112).edit.at, { clip: 'c2', from: 'w8', to: 'w12' }, 'a silent shot comes next')
  assert.deepEqual(moveOver(speech(), title, 9999).edit.at, { clip: 'c4', from: 'w16', to: 'w20' }, 'the reel ends')
})

test('the keys take a title through the whole reel and back, and it stays as long', () => {
  let item = title
  const seen = new Set()
  for (const step of [1, -1]) {
    for (let i = 0; i < 99; i++) {
      const edit = stepOver(speech(), item, step)
      if (!edit) break
      const next = put(item, edit)
      assert.ok((next.start - item.start) * step > 0, `${item.start} -> ${next.start}`)
      item = next
      seen.add([edit.at].flat()[0].clip)
      if (item.at.every(part => part.from)) assert.equal(wordsIn(item), 5, JSON.stringify(item.at))
      assert.ok(Math.abs(item.end - item.start - 48) <= 5, JSON.stringify(item.at))
    }
    assert.equal(item.start, step > 0 ? 210 : 0)
  }
  assert.deepEqual([...seen].sort(), ['c1', 'c2', 'c3', 'c4'])
  assert.deepEqual(item.at, title.at)
})

test('a title that is longer than the speech left goes on over the silent shot', () => {
  const edit = speech()
  edit.clips = [edit.clips[2], edit.clips[0]].map((clip, i) => ({ ...clip, at: i * 60, words: clip.words.slice(0, 3).map(each => ({ ...each, start: each.start + 60, end: each.end + 60 })) }))
  edit.length = edit.footage = 120
  const long = { ...title, start: 5, end: 60, at: [{ clip: 'c3', frame: 25, to_frame: 80 }] }
  const { at } = moveOver(edit, long, 110).edit
  assert.deepEqual(at, [{ clip: 'c3', frame: 53, to_frame: 80 }, { clip: 'c1', from: 'w1', to: 'w3' }])
})

test('an insert whose film is shorter than its phrase still keeps the phrase', () => {
  const held = { ...put(insert, { at: { clip: 'c1', from: 'w1', to: 'w5' } }), end: 20, held: 48 }
  assert.deepEqual(moveOver(speech(), held, 62).edit.at, { clip: 'c2', from: 'w7', to: 'w11' })
})

test('an insert put back on its own word makes no revision', () => {
  assert.equal(moveOver(reel(), insert, 12).edit, null)
})

test('over a silent shot an insert holds on to frames of the source', () => {
  assert.deepEqual(moveOver(reel(), insert, 50).edit.at, { clip: 'c2', frame: 30, to_frame: 48 })
  const short = { ...insert, start: 50, end: 68, at: [{ clip: 'c2', frame: 30 }] }
  assert.equal(moveOver(reel(), short, 50).edit, null, 'the agent has named no end, and the place is the same')
})

test('the keys take an insert word by word', () => {
  assert.deepEqual(stepOver(reel(), insert, 1).at, { clip: 'c1', from: 'w3', to: 'w4' })
  assert.deepEqual(stepOver(reel(), insert, -1).at, { clip: 'c1', from: 'w1', to: 'w2' })
  assert.equal(stepOver(reel(), { ...insert, start: 0, end: 18 }, -1), null)
})

test('the keys lead through a silent shot and out of it on the other side', () => {
  let item = { ...insert, start: 30, end: 38, at: [{ clip: 'c1', from: 'w4', to: 'w4' }] }
  const seen = []
  for (let i = 0; i < 12; i++) {
    const edit = stepOver(reel(), item, 1)
    if (!edit) break
    seen.push(edit.at.clip)
    const start = edit.at.from ? reel().clips.flatMap(clip => clip.words).find(each => each.id === edit.at.from).start : 40 + edit.at.frame - 20
    item = { ...item, start, end: start + 8, at: [edit.at] }
  }
  assert.deepEqual([...new Set(seen)], ['c2', 'c3'])
})

test('a word that a trim has taken away holds nothing', () => {
  const edit = reel()
  edit.clips[2].words[2].end = edit.clips[2].words[2].start
  assert.deepEqual(moveOver(edit, insert, 125).edit.at, { clip: 'c3', from: 'w9', to: 'w10' })
})

test('a clip whose words are all trimmed away is stepped over', () => {
  const clip = (name, at, n, words) => ({ clip: name, at, n, first: 0, words })
  const edit = { length: 138, footage: 138, scenes: [], inserts: [], cuts: [], clips: [clip('c1', 0, 61, []), clip('c2', 61, 58, [{ id: 'w1', to: 'w1', text: 'да', start: 119, end: 119 }]), clip('c3', 119, 19, [])] }
  const item = { type: 'insert', id: 'i1', start: 0, end: 20, at: [{ clip: 'c1', frame: 0, to_frame: 20 }] }
  assert.deepEqual(moveOver(edit, item, 130).edit.at, { clip: 'c1', frame: 41, to_frame: 61 })
  assert.ok(stepOver(edit, item, 1))
})

test('a fix of two words is left whole by a move', () => {
  const edit = reel()
  edit.clips[2].words = [{ ...word(9, 100), to: 'w10' }, word(11, 120)]
  assert.deepEqual(moveOver(edit, { ...insert, end: 18 }, 101).edit.at, { clip: 'c3', from: 'w9', to: 'w10' })
})

// --- the old video in the new order

const old = [{ clip: 'c1', src: 's1', at: 0, n: 40, first: 0 }, { clip: 'c2', src: 's2', at: 40, n: 60, first: 20 }, { clip: 'c3', src: 's1', at: 100, n: 30, first: 80 }]
const placed = list => { let at = 0; return list.map(piece => { const out = { ...piece, at }; at += piece.n; return out }) }

test('an edit that did not touch the clips plays the video as it is', () => {
  assert.deepEqual(plan(old, old).map(({ at, n, from }) => [at, n, from]), [[0, 130, 0]])
})

test('moved clips play from their old places', () => {
  const now = placed([old[2], old[0], old[1]])
  assert.deepEqual(plan(now, old).map(({ at, n, from }) => [at, n, from]), [[0, 30, 100], [30, 100, 0]])
})

test('what the old video never had is a gap, not a wrong picture', () => {
  const now = placed([{ ...old[0], n: 60 }, old[2]])
  assert.deepEqual(plan(now, old).map(({ at, n, from }) => [at, n, from]), [[0, 40, 0], [40, 20, null], [60, 30, 100]])
})

test('a phrase that stands in the reel twice plays from its own clip', () => {
  const twice = placed([{ clip: 'c5', src: 's1', n: 20, first: 0 }, { clip: 'c1', src: 's1', n: 40, first: 0 }])
  assert.deepEqual(plan(twice, twice).map(({ at, n, from }) => [at, n, from]), [[0, 60, 0]])
})

test('a clip made longer goes back to its own picture as soon as it has one', () => {
  // another clip shows the same frames of the source with its own camera and inserts
  const before = placed([{ clip: 'c7', src: 's1', n: 100, first: 0 }, { clip: 'c8', src: 's1', n: 40, first: 40 }])
  const now = placed([{ clip: 'c8', src: 's1', n: 60, first: 20 }])
  assert.deepEqual(plan(now, before).map(({ at, n, from }) => [at, n, from]), [[0, 20, 20], [20, 40, 100]])
})

test('every frame of the reel is in exactly one span', () => {
  const now = placed([{ ...old[2], first: 70, n: 50 }, { ...old[0], first: 10, n: 45 }, old[1]])
  const spans = plan(now, old)
  let at = 0
  for (const span of spans) { assert.equal(span.at, at); at += span.n }
  assert.equal(at, 155)
})

// --- pictures

test('the storyboard shows an insert as a picture of its own between two of the speaker', () => {
  const list = shots(reel({ inserts: [insert], cuts: [{ id: 'c9', at: 40, n: 5 }] }))
  assert.deepEqual(list.map(({ id, start, end, src, frame }) => [id, start, end, src, frame]), [
    ['c1', 0, 10, 's1', 0], ['i1', 10, 28, 's3', 5], ['c1', 28, 40, 's1', 28], ['c2', 40, 100, 's2', 20], ['c3', 100, 130, 's1', 80]])
  assert.equal(list[2].cut, true)
  assert.equal(list[1].said, 'слово2 слово3')
})

test('an insert is over the speaker, the final card is over nothing', () => {
  const edit = reel({ inserts: [{ ...insert, aim: [0.2, 0.5] }] })
  assert.deepEqual(pictureAt(edit, 12), { src: 's3', frame: 7, fit: undefined, aim: [0.2, 0.5] })
  assert.deepEqual(pictureAt(edit, 101), { src: 's1', frame: 81, fit: undefined, aim: undefined })
  assert.equal(pictureAt(edit, 130), null)
})

test('the music is moved by its beginning, and a second of it always stays', () => {
  const edit = { length: 300, music: { level: -22, at: 30 } }
  assert.deepEqual(shiftMusic(edit, 45.4), { at: 75, edit: { op: 'set', music: { at: 75 } } })
  assert.deepEqual(shiftMusic(edit, -90), { at: 0, edit: { op: 'set', music: { at: 0 } } })
  assert.equal(shiftMusic(edit, 9999).at, 270)
  assert.equal(shiftMusic(edit, 0.2).edit, null)
  assert.equal(shiftMusic({ length: 300, music: { level: -22 } }, -5).edit, null)
})

test('the card has the sound that the old video had there', () => {
  const spans = [{ at: 0, n: 100, from: 0 }], video = { length: 190, footage: 130 }
  assert.deepEqual(withCard(spans, { length: 160, footage: 100 }, video).at(-1), { at: 100, n: 60, from: 130 })
  assert.equal(withCard(spans, { length: 160, footage: 100 }, { length: 130, footage: 130 }).at(-1).from, null)
  assert.equal(withCard(spans, { length: 100, footage: 100 }, video).length, 1)
})

test('a small picture stands in the window of the frame and shows the part that the film shows', () => {
  const stage = { frame: { window: [27, 480, 540, 960] } }
  assert.deepEqual(standing({ aim: [0.25, 0.5] }, stage), { left: '2.5%', top: '25%', width: '50%', height: '50%', objectFit: 'cover', objectPosition: '25% 50%' })
  assert.equal(standing({ fit: 'contain' }, {}).height, '100%')
})

test('a photo has one picture, whatever the frame', () => {
  const edit = { inserts: [], pieces: [{ src: 's3', at: 0, n: 45, first: 0, kind: 'photo' }] }
  assert.equal(pictureAt(edit, 30).frame, 0)
})

test('the ruler has few marks and always the end', () => {
  assert.deepEqual(marks(38 * 30, 6), [0, 300, 600, 900, 1140])
  assert.ok(marks(600 * 30, 6).length <= 8)
})

test('words stand with spaces between them unless the core says otherwise', () => {
  const said = reel()
  assert.equal(textOf(said.clips[2].words), 'слово9 слово10 слово11')
  said.clips[2].words = ['三', '个', 'iPhone'].map((text, i) => ({ ...word(9 + i, 100 + i * 10), text, ...(i === 1 && { glue: true }) }))
  assert.equal(textOf(said.clips[2].words), '三个 iPhone')
  assert.match(shots(said).at(-1).said, /三个 iPhone/)
})

// The phrases as Hermes gives them: a missing one comes back as its own name.
const speak = lang => (key, ...given) => {
  const found = key.split('.').reduce((at, part) => at?.[part], STRINGS[lang])
  return typeof found === 'function' ? found(...given) : found ?? key
}

test('captions that were hidden or given back are called so, not by empty quotes', () => {
  for (const [lang, hidden, heard, fixed] of [['ru', 'Субтитры убраны', 'Субтитры снова как услышаны', 'Субтитры: «Кофе»'], ['en', 'Captions hidden', 'Captions as they were heard again', 'Captions: “Кофе”']]) {
    const say = change => describe(speak(lang), [{ op: 'caption', clip: 'c1', ...change }])
    assert.equal(say({ said: '' }), hidden)
    assert.equal(say({ said: ' ' }), hidden)
    assert.equal(say({}), heard)
    assert.equal(say({ said: 'Кофе' }), fixed)
  }
})

test('one answer about a name says how many places it is for, and is named in the versions', () => {
  const maybe = (n, name) => ({ ...word(n, n * 10), maybe: name })
  const clips = [{ words: [maybe(1, 'Zoom'), word(2, 20), maybe(3, 'Zoom'), maybe(4, 'Canva')] }, { words: [maybe(5, 'Zoom'), maybe(6, 'App Store'), maybe(7, 'App Store')] }]
  assert.deepEqual(['Zoom', 'Canva', 'App Store', 'Figma'].map(name => placesOf({ clips }, name)), [3, 1, 1, 0])
  const say = meant => describe(speak('ru'), [{ op: 'set', fields: { meant } }])
  assert.equal(say({ Zoom: true }), 'Решено: это название Zoom')
  assert.equal(say({ Zoom: false }), 'Решено: обычное слово, а не Zoom')
  assert.equal(say(null), 'Слова, похожие на названия, снова под вопросом')
})

test('a long name of a file keeps its end, where takes differ', () => {
  const name = number => `${'мельница_крупно_'.repeat(9)}${number}.mov`
  assert.notEqual(short(name('0007')), short(name('0008')))
  assert.ok(short(name('0007')).endsWith('_0007.mov') && short(name('0007')).length < 60)
  assert.equal(short('кухня.mp4'), 'кухня.mp4')
})

test('hidden captions leave no blanks where the words are quoted', () => {
  const words = [{ text: '' }, { text: 'Кофе' }, { text: '' }, { text: 'горчит' }, { text: '.', glue: true }]
  assert.equal(textOf(words), 'Кофе горчит.')
  assert.equal(textOf([{ text: '' }, { text: ' ' }]), '')
})

test('hidden captions are one place to give back, with all their words', () => {
  const words = [
    { id: 'w1', text: 'Кофе' }, { id: 'w2', text: '', words: ['w2', 'w3'], heard: 'дома горчит' },
    { id: 'w4', text: '', words: ['w4'], heard: 'всегда' }, { id: 'w5', text: 'утром' }, { id: 'w6', text: '', words: ['w6'], heard: 'и' }
  ]
  assert.deepEqual(written(words).map(each => each.hidden ?? each.id), ['w1', ['w2', 'w3', 'w4'], 'w5', ['w6']])
  assert.deepEqual(written(words.slice(1, 3)).map(each => each.hidden), [['w2', 'w3', 'w4']])
})

test('a draft that waits only for its font is not said to wait for edits', () => {
  assert.equal(staleBy({ phase: 'stale', video: { current: false, font: true } }), 'font')
  assert.equal(staleBy({ phase: 'stale', video: { current: false } }), 'edits')
  assert.equal(staleBy({ phase: 'draft', video: { current: true } }), null)
  assert.equal(staleBy(null), null, 'no reel is open yet')
})

test('a still picture is shown while the video has another colour', () => {
  const clip = { clip: 'c1', src: 's1', first: 10, at: 0, n: 60, shade: '20.0.0.0.0' }
  const reel = { clips: [clip], inserts: [{ id: 'i1', start: 30, end: 40, shade: '' }] }
  const video = { pieces: [{ ...clip, shade: '20.0.0.0.0' }], shades: { i1: '' } }
  assert.ok(sameColour(reel, video, 5))
  assert.ok(sameColour(reel, video, 35))
  const old = { pieces: [{ ...clip, shade: '' }], shades: { i1: '5.0.0.0.0' } }
  assert.ok(!sameColour(reel, old, 5))
  assert.ok(!sameColour(reel, old, 35), 'an insert has a colour of its own')
  assert.ok(sameColour(reel, old, 80), 'the card after the last clip has none')
  assert.equal(pictureAt(reel, 5).shade, '20.0.0.0.0')
})

test('a zero is sent only where it takes away what the reel has', () => {
  assert.equal(toneOf(0, undefined), null)
  assert.equal(toneOf(0, 20), 0)
  assert.equal(toneOf(-15, undefined), -15)
  assert.equal(toneOf(false, true), false)
})

test('of two inserts at one moment the later one is seen, as in the finished reel', () => {
  const edit = reel({ inserts: [{ id: 'i1', src: 's3', in: 0, start: 10, end: 60, kind: 'photo' }, { id: 'i2', src: 's4', in: 0, start: 20, end: 40, kind: 'photo' }] })
  assert.deepEqual([15, 30, 50].map(frame => pictureAt(edit, frame).src), ['s3', 's4', 's3'])
  const colours = { ...edit, inserts: edit.inserts.map((each, i) => ({ ...each, shade: i ? '5.0.0.0.0' : '' })) }
  assert.ok(!sameColour(colours, { pieces: edit.clips, shades: { i1: '', i2: '' } }, 30))
})

test('a new insert with a colour of its own is not taken for one the video has', () => {
  const clip = { clip: 'c1', src: 's1', first: 0, at: 0, n: 60, shade: '' }
  const now = shade => ({ clips: [clip], inserts: [{ id: 'i2', start: 30, end: 40, shade }] })
  const video = { pieces: [clip], shades: {} }
  assert.ok(!sameColour(now('20.0.0.0.0'), video, 35))
  assert.ok(sameColour(now(''), video, 35), 'without a colour it waits for the update, as the note says')
})

test('a word that a trim has taken out is neither said nor shown', () => {
  const words = [word(1, 0), { ...word(2, 10), end: 10 }, word(3, 20)]
  assert.deepEqual(written(words).map(each => each.id), ['w1', 'w3'])
})

test('what is listened to has to be in the video', () => {
  const edit = reel(), all = plan(edit.clips, edit.clips.map(each => ({ ...each })))
  assert.ok(heard(all, edit.clips[0].words[1]))
  const old = plan(edit.clips, edit.clips.filter(each => each.clip !== 'c3').map(each => ({ ...each })))
  assert.ok(!heard(old, edit.clips[2].words[1]), 'the phrase has come back after the draft')
  assert.ok(!heard([], edit.clips[0].words[1]), 'there is no video yet')
})

test('an edit of the colour is told in words', () => {
  const t = key => key
  assert.equal(describe(t, [{ op: 'set', fields: { color: { warmth: 5 } } }]), 'colourOfReel')
  assert.equal(describe(t, [{ op: 'set', fields: { color: null } }]), 'colourGone')
  assert.equal(describe(t, [{ op: 'look', clip: 'c1', color: true }]), 'colourOfOne')
})
