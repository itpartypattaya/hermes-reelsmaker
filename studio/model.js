// The arithmetic of the screen, without the screen: what is where, what a drag means, which frame
// of the old video shows a place of the new edit. Time is in frames, 30 a second, as in the project.
export const FPS = 30
export const LOUD = [-60, 0] // dB, how loud music may be: as `schema.loudness` has it
export const KEEP = 15 // frames that a trim always leaves of a clip

export const clock = frames => {
  const seconds = Math.max(0, Math.floor(frames / FPS + 1e-6))
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`
}
export const tenths = (frames, lang) => (Math.round(frames / 3) / 10).toLocaleString(lang)
export const clamp = (value, low, high) => Math.min(high, Math.max(low, value))
// What is drawn follows from this alone. The answer about a reel is a new object also when only its
// work has begun or ended, and a player that begins anew each time stutters.
export const contentOf = reel => `${reel.id}/${reel.rev}/${reel.written}`
export const hasCard = reel => reel.length > reel.footage

// A text as it is written: "glue" says where no space stands. A word with hidden captions has none.
export const textOf = words => words.filter(word => word.text.trim()).map((word, i) => (i && !word.glue ? ' ' : '') + word.text).join('')

// The words of a clip as they are read, with hidden captions as one thing for the whole place:
// `hidden` are the words to give back.
export function written(words) {
  const out = []
  for (const word of words) {
    const last = out[out.length - 1]
    if (word.end <= word.start) continue // trimmed away: it is neither said nor shown
    if (word.text.trim()) out.push(word)
    else if (last?.hidden) last.hidden.push(...(word.words ?? [word.id]))
    else out.push({ hidden: [...(word.words ?? [word.id])] })
  }
  return out
}

// A long name of a file without its middle: takes of one scene differ at the end.
export const short = name => { const letters = [...name]; return letters.length > 60 ? `${letters.slice(0, 36).join('')}…${letters.slice(-20).join('')}` : name }

// A shift by hand may have taken a word out of its clip: it has no length then and holds nothing.
export const allWords = reel => reel.clips.flatMap(clip => clip.words.filter(word => word.end > word.start).map(word => ({ ...word, clip: clip.clip })))

// How many times a word is said that may be this name: one answer settles them all.
export const placesOf = (reel, name) => reel.clips.reduce((sum, { words }) => sum + words.filter((word, i) => word.maybe === name && words[i - 1]?.maybe !== name).length, 0)

// The word being said; in a pause the last one said, so that a mark does not blink between words.
export const wordAt = (words, frame) => words.findIndex(word => frame >= word.start && frame < word.end)

export const find = (reel, id) => {
  if (!id) return null
  if (id === 'music') return reel.music && { type: 'music', id, start: reel.music.at ?? 0, end: reel.length, ...reel.music }
  const clip = reel.clips.findIndex(each => each.clip === id)
  if (clip >= 0) return { type: 'clip', number: clip + 1, start: reel.clips[clip].at, end: reel.clips[clip].at + reel.clips[clip].n, ...reel.clips[clip], id }
  const scene = reel.scenes.find(each => each.id === id)
  if (scene) return { ...scene, type: 'scene', scene: scene.type }
  const insert = reel.inserts.find(each => each.id === id)
  if (insert) return { ...insert, type: 'insert', number: reel.inserts.indexOf(insert) + 1 }
  const cut = reel.cuts.find(each => each.id === id)
  return cut ? { ...cut, type: 'cut', start: cut.at, end: cut.at } : null
}

// --- the storyboard: one picture for every change of what is seen ---------------------------------

export function shots(reel) {
  const out = []
  const inserts = [...reel.inserts].sort((a, b) => a.start - b.start)
  for (const clip of reel.clips) {
    const end = clip.at + clip.n
    let at = clip.at
    const own = to => {
      if (to - at >= 6) out.push({ id: clip.clip, clip: clip.clip, start: at, end: to, src: clip.src, frame: clip.first + at - clip.at, fit: clip.fit, aim: clip.aim })
    }
    for (const insert of inserts) {
      const from = Math.max(insert.start, at), to = Math.min(insert.end, end)
      if (from >= to) continue
      own(from)
      out.push({ id: insert.id, clip: clip.clip, start: from, end: to, src: insert.src, frame: insert.in + from - insert.start, fit: insert.fit, aim: insert.aim })
      at = to
    }
    own(end)
    const last = out[out.length - 1]
    if (last && reel.cuts.some(cut => cut.at === end)) last.cut = true
  }
  const words = allWords(reel)
  for (const shot of out) shot.said = textOf(words.filter(word => word.start >= shot.start - 2 && word.start < shot.end - 2))
  const card = reel.scenes.find(scene => scene.fixed === 'end')
  if (card) out.push({ id: card.id, start: card.start, end: card.end, card: true, said: card.text.replace(/\n/g, ' ') })
  return out
}

// What is seen in one frame of an edit: `pieces` and `inserts` of the reel or of its last version.
export function pictureAt(edit, frame) {
  const insert = edit.inserts.findLast(each => frame >= each.start && frame < each.end) // it lies on top
  const shown = (from, at) => ({ src: from.src, frame: from.kind === 'photo' ? 0 : at, fit: from.fit, aim: from.aim, ...(from.shade && { shade: from.shade }) })
  if (insert) return shown(insert, insert.in + frame - insert.start)
  const piece = (edit.pieces ?? edit.clips).find(each => frame >= each.at && frame < each.at + each.n)
  return piece ? shown(piece, piece.first + frame - piece.at) : null
}

// --- the old video in the order of the new edit ---------------------------------------------------

// Spans [at, at + n) of the reel, each with the place `from` in the video that shows the same frames
// of the source, or `from: null` when the video has no such frames.
export function plan(clips, pieces) {
  const out = []
  const add = (at, n, from) => {
    const last = out[out.length - 1]
    if (last && from !== null && last.from !== null && last.from + last.n === from) last.n += n
    else out.push({ at, n, from })
  }
  for (const clip of clips) {
    // the same clip first: a phrase that is said twice in the reel keeps its own picture
    const same = pieces.filter(piece => piece.src === clip.src).sort((a, b) => (b.clip === clip.clip) - (a.clip === clip.clip))
    let done = 0
    while (done < clip.n) {
      const frame = clip.first + done
      const piece = same.find(each => frame >= each.first && frame < each.first + each.n)
      if (piece) {
        // over the picture of another clip only as far as this clip has none of its own
        const own = same.filter(each => each.clip === clip.clip && piece.clip !== clip.clip && each.first > frame).map(each => each.first - frame)
        const n = Math.min(clip.n - done, piece.first + piece.n - frame, ...own)
        add(clip.at + done, n, piece.at + frame - piece.first)
        done += n
      } else {
        const next = Math.min(clip.first + clip.n, ...same.map(each => each.first).filter(first => first > frame))
        add(clip.at + done, next - frame, null)
        done += next - frame
      }
    }
  }
  return out
}

// Whether the old video has the colour of the new edit in this frame. It has the sound too, so it is
// played as it is; while it stands, a still picture in the new colour is shown instead.
export function sameColour(reel, video, frame) {
  const insert = reel.inserts.findLast(each => frame >= each.start && frame < each.end)
  if (insert) return !video.shades || (video.shades[insert.id] ?? '') === (insert.shade ?? '') // none: an older plugin
  const clip = reel.clips.find(each => frame >= each.at && frame < each.at + each.n)
  const source = clip && clip.first + frame - clip.at
  const pieces = clip ? video.pieces.filter(each => each.src === clip.src && source >= each.first && source < each.first + each.n) : []
  const piece = pieces.find(each => each.clip === clip.clip) ?? pieces[0]
  return !piece || piece.shade === clip.shade
}

// What the hand sends for one number of a colour. A zero that takes nothing away is not kept.
export const toneOf = (value, under) => (value || under ? value : null)

// The card after the last clip has a sound of its own, the end of the music: the old video gives it.
export const withCard = (spans, reel, video) => {
  const n = reel.length - reel.footage
  if (!n || !video) return spans
  return [...spans, { at: reel.footage, n, from: video.length - video.footage >= n ? video.footage : null }]
}

// Where a small picture stands in a frame of the reel, and which part of it shows.
export const standing = (place, stage) => {
  const [x, y, w, h] = stage?.frame?.window ?? [0, 0, 1080, 1920], part = (value, whole) => `${(value / whole) * 100}%`
  const [across, down] = place?.aim ?? [0.5, 0.5]
  return { left: part(x, 1080), top: part(y, 1920), width: part(w, 1080), height: part(h, 1920), objectFit: place?.fit ?? 'cover', objectPosition: `${across * 100}% ${down * 100}%` }
}

export const spanAt = (spans, frame) => spans.find(span => frame >= span.at && frame < span.at + span.n) ?? null

// Whether the video has the sound of this word.
export const heard = (spans, word) => spanAt(spans, word.start)?.from != null

// --- what a hand does ------------------------------------------------------------------------------

// The place of a clip dropped with its middle over frame `middle`; null when it stays where it was.
export function dropClip(reel, id, middle) {
  const others = reel.clips.filter(clip => clip.clip !== id)
  let place = others.findIndex(clip => middle < clip.at + clip.n / 2)
  if (place < 0) place = others.length
  const after = place ? others[place - 1].clip : 'start'
  const at = place < others.length ? others[place].at : reel.footage
  return { at, after, edit: place === reel.clips.findIndex(clip => clip.clip === id) ? null : { op: 'move', clip: id, after } }
}

export function shiftClip(reel, id, step) {
  const place = reel.clips.findIndex(clip => clip.clip === id), to = place + step
  if (place < 0 || to < 0 || to >= reel.clips.length) return null
  const others = reel.clips.filter(clip => clip.clip !== id)
  return { op: 'move', clip: id, after: to ? others[to - 1].clip : 'start' }
}

// An edge moved by `by` frames, to the right is plus. The source ends somewhere, and a bit stays.
export function trimClip(clip, edge, by) {
  if (edge === 0) by = clamp(by, -clip.first, Math.max(0, clip.n - KEEP))
  else by = clamp(by, Math.min(0, KEEP - clip.n), clip.limit == null ? Infinity : clip.limit - clip.first - clip.n)
  if (clip.kind === 'photo' && edge === 0) by = 0 // a photo has no beginning to cut from
  const trim = [...clip.trim]
  trim[edge] += by
  return { by, n: clip.n + (edge ? by : -by), edit: by ? { op: 'trim', clip: clip.clip, trim } : null }
}

// The music comes in at a frame of the reel, by itself: it holds on to nothing. A second of it stays.
export function shiftMusic(reel, by) {
  const now = reel.music.at ?? 0, at = clamp(Math.round(now + by), 0, Math.max(0, reel.length - FPS))
  return { at, edit: at === now ? null : { op: 'set', music: { at } } }
}

// Clips in a row that are all spoken or all silent: what a scene or an insert may go along as it is.
function stretches(reel) {
  const out = []
  for (const clip of reel.clips) {
    const spoken = clip.words.length > 0, words = clip.words.filter(word => word.end > word.start), last = out[out.length - 1]
    if (last?.spoken === spoken) { last.words.push(...words); last.end = clip.at + clip.n } else out.push({ spoken, words, at: clip.at, end: clip.at + clip.n })
  }
  for (const each of out) if (each.words.length) each.end = each.words[each.words.length - 1].end
  return out.filter(each => !each.spoken || each.words.length)
}

// Every place where an address that begins at `start` may end, up to about `until`, with its parts.
// A part with another one behind it goes to the end of its clip: only so do they play in one go.
function* reaches(reel, start, until) {
  const parts = []
  for (const clip of reel.clips) {
    if (clip.at + clip.n <= start) continue
    if (parts.length && clip.at >= until) return
    if (clip.words.length) {
      const own = clip.words.filter(word => word.end > word.start && word.start >= start), from = (parts.length ? clip.words : own)[0].id
      for (const word of own) yield { end: word.end, at: [...parts, { clip: clip.clip, from, to: word.to }] }
      parts.push({ clip: clip.clip, from, to: clip.words[clip.words.length - 1].to })
    } else {
      const frame = clip.first + Math.max(0, start - clip.at), end = Math.min(until, clip.at + clip.n)
      yield { end, at: [...parts, { clip: clip.clip, frame, to_frame: clip.first + end - clip.at }] }
      parts.push({ clip: clip.clip, frame, to_frame: clip.first + clip.n })
    }
  }
}

// A scene or an insert holds on to words, so it goes to the nearest word and keeps its length in
// words, over a cut too; on a silent clip it holds on to frames and keeps its length in time. Where
// the speech, the silence or the reel ends it stops while all of it still fits: cut short there, it
// would never grow again. `edit: null`: it is there already.
export function moveOver(reel, item, frame) {
  const field = item.type === 'scene' ? 'scene' : 'insert', all = stretches(reel)
  const till = item.held ?? item.end, long = till - item.start // of an insert only as much is seen as its film lasts
  const near = (list, where) => list.reduce((best, each) => (where(each) < where(best) ? each : best))
  const nearest = words => near(words, word => Math.abs(word.start - frame))
  const place = near(all, each => Math.max(0, each.at - frame, frame - each.end + 1))
  const held = all.filter(each => each.at < till && each.end > item.start)
  const count = held.every(each => each.spoken) && Math.max(1, held.flatMap(each => each.words).filter(word => word.start >= item.start && word.start < till).length)
  let start, end
  if (place.spoken && count && count <= place.words.length) {
    const first = nearest(place.words.slice(0, place.words.length - count + 1))
    start = first.start
    end = place.words[place.words.indexOf(first) + count - 1].end
  } else {
    const most = Math.max(0, all[all.length - 1].end - long), fit = (each, limit) => (each.spoken
      ? nearest([each.words[0], ...each.words.filter(word => word.start <= limit)]).start
      : clamp(Math.round(frame), each.at, Math.max(each.at, limit)))
    start = fit(place, place.end - long)
    if (start > most) { // too little is left there
      const before = all.findLast(each => each.at <= most) ?? all[0]
      start = fit(before, most < before.end ? most : before.end - long) // a clip whose words are all trimmed away may lie between
    }
    end = start + long
  }
  const { at, end: reached } = near([...reaches(reel, start, end)], each => Math.abs(each.end - end))
  const said = 'from' in at[0] ? all.flatMap(each => each.words).find(word => word.start === start).text : ''
  const same = start === item.start && reached === till // the agent may have written its address in another way
  const stays = same || item.at?.length === at.length && at.every((part, i) => Object.keys(part).every(key => item.at[i][key] === part[key]))
  return { start, said, edit: stays ? null : { op: `change_${field}`, [field]: item.id, at: at.length > 1 ? at : at[0] } }
}

// By the keys: from word to word, and over silent clips by a fifth of a second. Where the item has
// no room any more, it goes on behind the end of the speech or of the silence.
export function stepOver(reel, item, step) {
  const words = allWords(reel)
  const stops = reel.clips.flatMap(clip => {
    const own = words.filter(word => word.clip === clip.clip)
    return own.length ? own.map(word => word.start) : Array.from({ length: Math.max(1, Math.ceil((clip.n - KEEP) / 6)) }, (_, i) => clip.at + i * 6)
  })
  let now = 0
  stops.forEach((at, i) => { if (Math.abs(at - item.start) < Math.abs(stops[now] - item.start)) now = i })
  for (let i = now + step; stops[i] !== undefined; i += step) {
    const { start, edit } = moveOver(reel, item, stops[i])
    if (edit && (start - item.start) * step > 0) return edit
  }
  return null
}

export const restoring = cut => (cut.clip ? { op: 'join', clip: cut.clip } : { op: 'restore', piece: cut.id })

// --- the points of the instruction -----------------------------------------------------------------

// Nobody has to come back to these: code has checked it, the person has said yes, or it is not needed.
export const isClosed = task => task.state === 'skipped' || (task.state === 'done' && (task.check === 'code' || Boolean(task.agreed)))
// The agent has something to do about these.
export const isOpen = task => ['todo', 'failed', 'recheck'].includes(task.state)
// [done, of how many]. What the person does not need is neither.
export const scoreOf = tasks => [tasks.filter(task => task.state === 'done').length, tasks.filter(task => task.state !== 'skipped').length]

// Marks for the ruler: round steps, about `most` of them at the largest, and the end.
export function marks(length, most) {
  const step = [1, 2, 4, 5, 10, 15, 30, 60, 120, 300].find(each => length / FPS / each <= most) ?? 600
  const out = []
  for (let at = 0; at < length - step * FPS * 0.6; at += step * FPS) out.push(at)
  return [...out, length]
}

// Why the draft is an old one: 'edits' came after it, or only the 'font' it lacked.
export const staleBy = reel => reel?.phase !== 'stale' ? null : reel.video?.font ? 'font' : 'edits'

// What an edit has changed, in a few words. `t` gives the phrases.
export function describe(t, changes) {
  const lines = changes.map(change => {
    const fields = change.fields ?? {}
    if ('music' in fields) {
      const { src, file, level, at } = fields.music ?? {}
      if (!fields.music || src || file) return t(fields.music ? 'musicAdded' : 'musicGone')
      const parts = [level != null && t('musicLevel', level), at != null && t('musicFrom', clock(at))].filter(Boolean)
      if (parts.length) return parts.join('. ')
    }
    if ('cover' in fields) return t('coverChanged')
    if ('accent' in fields) return t(fields.accent === false ? 'accentOff' : 'accentOn')
    if ('names' in fields) return t(fields.names === 'russian' ? 'namesRussian' : fields.names === 'heard' ? 'namesHeard' : 'namesOwn')
    if ('meant' in fields) { const [name, is] = Object.entries(fields.meant ?? {})[0] ?? []; return t(is == null ? 'namesAsked' : is ? 'nameMeant' : 'nameOrdinary', name) }
    if ('highlight' in fields) return t(fields.highlight === false ? 'markOff' : 'markOn')
    if ('color' in fields) return t(fields.color ? 'colourOfReel' : 'colourGone')
    if (change.color) return t('colourOfOne')
    if ('brand' in fields || 'layout' in fields) return t('brandChanged')
    if (change.op === 'caption' && !change.said?.trim()) return t(change.said == null ? 'captionsHeard' : 'captionsHidden')
    const text = t(`did.${change.op}`, change.op === 'undo' ? change.to : change.said ?? '')
    return text.startsWith('did.') ? change.op : text
  })
  const once = [...new Set(lines)]
  return once.length > 3 ? `${once.slice(0, 3).join('. ')}…` : once.join('. ')
}
