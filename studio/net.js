// Everything that goes to the machine of the agent and back.

// The agent's side has understood the question and said no. A lost connection is any other error.
export class Refused extends Error {
  constructor({ code, text, rev }) {
    super(text)
    this.code = code
    this.rev = rev
  }
}

export const wait = ms => new Promise(done => setTimeout(done, ms))
// The answer will be the same however often it is asked: 408 and 429 pass, the other 4xx do not.
// Hermes says it as "500: what happened", sometimes behind words of its own.
const statusOf = error => (error instanceof Refused ? 0 : Number(/(?:^|: )([45]\d\d): /.exec(String(error?.message))?.[1] ?? 0))
const forGood = error => statusOf(error) >= 400 && statusOf(error) < 500 && ![408, 429].includes(statusOf(error))
export const notThere = error => [404, 409].includes(statusOf(error))
// The agent's side has heard the question and broke over it. 502-504 and 52x are said by those on
// the way to it: the line is broken, or the agent is starting anew.
export const serverBroke = error => statusOf(error) >= 500 && ![502, 503, 504].includes(statusOf(error)) && !(statusOf(error) >= 520 && statusOf(error) < 530)
const STUMBLES = 5 // times in a row that the agent's side may break over a piece of a file

const bytesOf = base64 => {
  const text = atob(base64), out = new Uint8Array(text.length)
  for (let i = 0; i < text.length; i++) out[i] = text.charCodeAt(i)
  return out
}
const base64Of = bytes => {
  let text = ''
  for (let at = 0; at < bytes.length; at += 32768) text += String.fromCharCode(...bytes.subarray(at, at + 32768))
  return btoa(text)
}
const CHUNK = 1 << 20 // as in dashboard/plugin_api.py

export function connect(ctx) {
  const ask = async (path, options) => {
    const answer = await ctx.rest(path, options)
    if (answer.refused) throw new Refused(answer.refused)
    return answer
  }
  const post = (path, body, timeoutMs) => ask(path, { method: 'POST', body: body ?? {}, ...(timeoutMs ? { timeoutMs } : {}) })
  // A file from byte `from` on, four pieces at a time: a far machine answers in 0.2 s, and one by one
  // that adds up. `address` ends where the number of the first byte goes. `parts` are those that have
  // come before the line broke.
  const pieces = async (address, from, size, say, signal, parts = []) => {
    let next = from, got = parts.reduce((sum, part) => sum + part.length, 0), over = false
    if (got) say?.(Math.round((100 * got) / size))
    await Promise.all([0, 1, 2, 3].map(async () => {
      while (next < size && !over) {
        const at = next
        next += CHUNK
        if (parts[(at - from) / CHUNK]) continue
        for (let tries = 0; ; tries++) {
          if (signal?.aborted) throw signal.reason
          if (over) return
          try {
            const piece = bytesOf((await ask(address + at, { timeoutMs: 120000 })).data)
            parts[(at - from) / CHUNK] = piece
            got += piece.length
            break
          } catch (error) {
            if (error instanceof Refused || tries >= 4) { over = true; throw error }
            await wait(700 * (tries + 1))
          }
        }
        if (!over && !signal?.aborted) say?.(Math.round((100 * got) / size))
      }
    }))
    return parts
  }
  const pictures = new Map(), wanted = []
  const fonts = new Map()
  let half = { name: '', parts: [] } // the video that is on its way: one at a time is enough
  let drawing = false

  // Pictures are asked for together: on the other side each question starts a process, half a second
  // by itself, and a picture takes a third of one. Eight at a time come in some two seconds. The last
  // asked go first, they are what the person looks at.
  const draw = async () => {
    if (drawing || !wanted.length) return
    drawing = true
    await wait(30)
    const { reel } = wanted[wanted.length - 1], batch = []
    for (let i = wanted.length - 1; i >= 0 && batch.length < 8; i--) if (wanted[i].reel === reel) batch.push(...wanted.splice(i, 1))
    try {
      const answer = await ask(`/reel/${reel}/stills?want=${batch.map(each => each.name).join()}`, { timeoutMs: 150000 })
      for (const each of batch) {
        const data = answer.pictures[each.name]
        if (data) each.done(`data:image/jpeg;base64,${data}`)
        else each.fail(Object.assign(new Error('no picture'), { later: Boolean(answer.late?.includes(each.name)) }))
      }
    } catch (error) {
      error.later = !(error instanceof Refused) && !forGood(error)
      for (const each of batch) each.fail(error)
    }
    drawing = false
    draw()
  }

  return {
    reels: () => ask('/reels').then(answer => answer.reels),
    create: () => post('/reels').then(answer => answer.id),
    look: (reel, have) => ask(`/reel/${reel}${have ? `?have=${have}` : ''}`),
    edit: (reel, rev, edit) => post(`/reel/${reel}/edit`, { base_rev: rev, edits: [edit] }),
    make: (reel, what, rev) => post(`/reel/${reel}/make`, { what, rev }),
    // `launch` is the work on the screen: another one may have begun since.
    stop: (reel, launch) => post(`/reel/${reel}/stop`, { launch: launch ?? '' }),
    // '' when there is none, and from an older plugin at a remote agent, which has no such question
    chat: reel => ask(`/reel/${reel}/chat`).then(answer => answer.chat, error => { if (statusOf(error) === 404) return ''; throw error }),
    forgetLost: (reel, lost) => post(`/reel/${reel}/lost/${lost}/forget`),
    // A font has a name of its own content, so what was loaded once serves every reel.
    font(reel, name, load) {
      const bring = async () => {
        const address = `/reel/${reel}/font/${name}?at=`, first = await ask(`${address}0`, { timeoutMs: 120000 })
        return load(name, [bytesOf(first.data), ...await pieces(address, CHUNK, first.size)])
      }
      if (!fonts.has(name)) fonts.set(name, bring().catch(error => { fonts.delete(name); throw error }))
      return fonts.get(name)
    },
    cover: reel => ask(`/reel/${reel}/cover`, { timeoutMs: 60000 }).then(answer => `data:image/jpeg;base64,${answer.data}`),

    // A picture of a source. The address is kept as long as the Studio lives: sources never change.
    // An error that is `later` says that nothing is wrong with the film and it is worth asking again.
    // Neither does what a `shade`, the numbers of a colour, makes of them.
    still(reel, source, frame, shade = '') {
      const name = `${source}:${Math.max(0, Math.round(frame))}${shade && `:${shade}`}`, key = `${reel}/${name}`
      if (!pictures.has(key)) {
        const asked = new Promise((done, fail) => wanted.push({ reel, name, done, fail }))
        asked.catch(() => pictures.delete(key))
        draw()
        pictures.set(key, asked)
        if (pictures.size > 400) pictures.delete(pictures.keys().next().value)
      }
      return pictures.get(key)
    },

    // The whole file into memory. A stream shows its first frame sooner, but gets stuck when it is wound.
    async video(reel, kind, { file, size }, say, signal) {
      const address = `/reel/${reel}/video/${kind}/${file}?at=`, name = address + size
      if (half.name !== name) half = { name, parts: [] }
      const { parts } = half
      try { await pieces(address, 0, size, say, signal, parts) } catch (error) {
        // Refused or closed, it is not wanted any more; after a broken line it goes on from here.
        if (half.parts === parts && (error instanceof Refused || signal?.aborted)) half = { name: '', parts: [] }
        throw error
      }
      if (half.parts === parts) half = { name: '', parts: [] }
      return new Blob(parts, { type: 'video/mp4' })
    },

    // `control.state` is changed from outside: 'go', 'pause', 'drop', and 'leave' when the Studio is
    // closed. The same file offered again goes on from where it stopped, also after that: it is
    // known by the hash of the hashes of its pieces, see `_mark` in dashboard/plugin_api.py.
    async upload(reel, file, control, say) {
      // a file may be moved or changed on the disk while it is on its way
      const read = at => file.slice(at, at + CHUNK).arrayBuffer().catch(() => { throw new Refused({ code: 'unreadable', text: '' }) })
      const digest = async bytes => new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), hashes = []
      for (let at = 0; at < file.size; at += CHUNK) {
        if (control.state === 'leave' || control.state === 'drop') return null
        hashes.push(await digest(await read(at)))
        if (at % (CHUNK * 32) === 0) say({ state: 'read', read: at })
      }
      const mark = [...(await digest(await new Blob(hashes).arrayBuffer()))].map(byte => byte.toString(16).padStart(2, '0')).join('')
      // What is asked again after a break is the same choice: music that the person has taken out
      // meanwhile stays out. The same file chosen once more is another one.
      const choice = crypto.randomUUID()
      let upload = '', have = 0, started = null
      const begin = async () => {
        ({ upload, have } = await post(`/reel/${reel}/upload`, { name: file.name, size: file.size, mark }))
        started ??= { at: performance.now(), have }
      }
      const speed = () => (have - started.have) / Math.max(1, performance.now() - started.at)
      let fails = 0, stumbles = 0, trouble = ''
      for (;;) {
        if (control.state === 'leave') return null
        if (control.state === 'drop') { if (upload) await post(`/reel/${reel}/upload/${upload}/forget`).catch(() => {}); return null }
        if (control.state === 'pause') { say({ state: 'paused', have }); await wait(300); continue }
        try {
          if (!upload) await begin()
          if (have < file.size) {
            say({ state: trouble || 'go', have, left: speed() > 0 ? (file.size - have) / speed() / 60000 : null })
            const piece = new Uint8Array(await read(have))
            have = (await post(`/reel/${reel}/upload/${upload}`, { at: have, data: base64Of(piece) }, 120000)).have
          } else {
            say({ state: 'check', have })
            const answer = await post(`/reel/${reel}/upload/${upload}/end`, { choice }, 1860000) // longer than TAKE_LIMIT in dashboard/engine.py
            if (answer.source) return answer
            have = answer.have
          }
          fails = stumbles = 0
          trouble = ''
        } catch (error) {
          const code = error instanceof Refused ? error.code : ''
          if (code === 'no_libraries') { say({ state: 'libraries', have: 0 }); await wait(3000); continue }
          if (code === 'taking') { say({ state: 'check', have: file.size }); await wait(2000); continue }
          if (code === 'gone' && upload) { upload = ''; continue } // another window has cancelled the same file
          if (code || forGood(error)) throw error
          if (serverBroke(error) && ++stumbles >= STUMBLES) throw Object.assign(error, { code: 'server' })
          fails++
          trouble = serverBroke(error) ? 'stumbled' : 'broken'
          say({ state: trouble, have })
          for (let i = Math.min(50, 4 * fails); i > 0 && control.state === 'go'; i--) await wait(300)
          if (control.state === 'go') upload = '' // it is asked anew where to go on from
        }
      }
    }
  }
}
