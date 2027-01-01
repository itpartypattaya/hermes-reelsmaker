import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Icon } from './bits.jsx'
import { clamp, contentOf, FPS, pictureAt, plan, sameColour, spanAt, standing, withCard } from './model.js'
import { createStage } from '../stage/stage.ts'

// The place in the reel. It changes 30 times a second, so it lives beside React: only what depends
// on it asks to be told, and only a changed answer draws anything.
export class Clock {
  frame = 0
  playing = false
  jumps = 0
  #heard = new Set()
  hear(listener) { this.#heard.add(listener); return () => this.#heard.delete(listener) }
  #tell() { for (const listener of [...this.#heard]) listener() }
  move(frame) { if (frame !== this.frame) { this.frame = frame; this.#tell() } }
  seek(frame) { this.frame = Math.max(0, Math.round(frame)); this.jumps++; this.#tell() }
  play(on) { if (on !== this.playing) { this.playing = on; this.#tell() } }
}

export function useClock(clock, read) {
  const [value, setValue] = useState(() => read(clock))
  const reader = useRef(read)
  reader.current = read
  useEffect(() => {
    const look = () => setValue(reader.current(clock))
    look()
    return clock.hear(look)
  }, [clock])
  return read(clock) === value ? value : read(clock)
}

// The drawing is made at 1080x1920 and scaled as a whole, so lines break as in the file.
function useScale(box, layer) {
  useLayoutEffect(() => {
    const fit = () => { if (box.current && layer.current) layer.current.style.transform = `scale(${box.current.clientWidth / 1080})` }
    fit()
    const watch = new ResizeObserver(fit)
    watch.observe(box.current)
    return () => watch.disconnect()
  }, [])
}

const LATE = 10 // times that a picture is asked for, over some six minutes: the machine may be busy

export function useStill(net, reel, place, late = 0) {
  const key = place ? `${place.src}/${place.frame}/${place.shade ?? ''}` : ''
  const [found, setFound] = useState({ reel: '', key: '', url: '' })
  useEffect(() => {
    if (!key) return setFound(none => (none.url ? { reel: '', key: '', url: '' } : none)) // it would stand for another moment later
    let live = true, tries = 0, timer = 0
    const [source, frame, shade] = key.split('/')
    const show = url => live && setFound({ reel, key, url })
    const ask = () => net.still(reel, source, +frame, shade).then(show, error => {
      if (live && error.later && ++tries < LATE) timer = setTimeout(ask, Math.min(60000, 2500 * 2 ** tries))
      // Until the libraries are here, however long that takes: the answer costs the machine nothing.
      else if (live && error.code === 'no_libraries') timer = setTimeout(ask, 5000)
      else show('')
    })
    // A hand that winds the reel passes many places: only the one it stops at is asked for.
    timer = setTimeout(ask, late)
    return () => { live = false; clearTimeout(timer) }
  }, [net, reel, key])
  // In the player the picture before stays until the next one comes, if it is of the same film.
  const near = late > 0 && found.key.split('/')[0] === place?.src
  return key && found.reel === reel && (found.key === key || near) ? found.url : ''
}

// One moment of an edit as a still picture: a frame of the source and the graphics over it.
export function Picture({ net, reel, place, stage, drawing, children, className = '' }) {
  const url = useStill(net, reel, place), box = useRef(null), layer = useRef(null)
  useScale(box, layer)
  useLayoutEffect(() => { layer.current.replaceChildren(...(drawing ? [drawing] : [])) }, [drawing])
  return <div className={`pl ${className}`} ref={box}>
    {url && <img alt="" src={url} style={standing(place, stage)} />}
    <div className="gr" ref={layer} aria-hidden="true" />
    {children}
  </div>
}

// Drawings for many small pictures: one stage out of sight goes through the frames, copies stay.
export function useDrawings(props, ready, frames) {
  const host = useRef(null)
  const key = frames.join()
  const [made, setMade] = useState({})
  useEffect(() => {
    if (!props || !ready) { setMade({}); return }
    const stage = createStage(host.current, props)
    const out = {}
    for (const frame of frames) { stage.seek(frame); out[frame] = stage.root.cloneNode(true) }
    host.current.textContent = ''
    setMade(out)
  }, [props, ready, key])
  return [made, <div className="offstage" ref={host} aria-hidden="true" key="offstage" />]
}

export function Player({ net, reel, clock, video, loading, fontReady, t, children, big }) {
  const film = useRef(null), layer = useRef(null), box = useRef(null), stage = useRef(null)
  const content = contentOf(reel)
  const spans = useMemo(() => (video ? withCard(plan(reel.clips, video.pieces), reel, video) : []), [content, video])
  const playing = useClock(clock, now => now.playing)
  const covered = useClock(clock, now => spanAt(spans, now.frame)?.from != null && (now.playing || sameColour(reel, video, now.frame)))
  const stands = useClock(clock, now => spanAt(spans, now.frame)?.from != null)
  const place = useClock(clock, now => { const seen = covered ? null : pictureAt(reel, now.frame); return seen && now.playing ? holdOf(reel, seen, now.frame) : seen && placeKey(seen, seen.frame) })
  const [source, frame, fit, aim, shade] = (place ?? '').split('/')
  const still = useStill(net, reel.id, source ? { src: source, frame: +frame, shade } : null, 90)
  useScale(box, layer)

  useEffect(() => {
    if (!fontReady || !reel.stage) { stage.current = null; layer.current.textContent = ''; return }
    stage.current = createStage(layer.current, reel.stage)
    stage.current.seek(clock.frame)
  }, [content, fontReady])
  useEffect(() => clock.hear(() => stage.current?.seek(clock.frame)), [clock])

  // The video follows the clock when it was moved by hand, and leads it while playing.
  const wind = useCallback(() => {
    const span = spanAt(spans, clock.frame)
    if (film.current && span?.from != null) film.current.currentTime = (span.from + clock.frame - span.at + 0.5) / FPS
  }, [spans, clock])
  useEffect(() => { wind(); let seen = clock.jumps; return clock.hear(() => { if (clock.jumps !== seen) { seen = clock.jumps; wind() } }) }, [wind, video?.url])

  useEffect(() => {
    if (!playing) return
    const element = film.current
    if (clock.frame >= reel.length - 2) clock.seek(0)
    let live = true, timer = 0, now = null, last = performance.now(), jumps = clock.jumps, exact = clock.frame
    const enter = span => {
      now = span
      if (!element) return
      if (span?.from != null) {
        element.currentTime = (span.from + clock.frame - span.at + 0.5) / FPS
        element.play().catch(() => {})
      } else element.pause()
    }
    const step = time => {
      if (!live) return
      const passed = ((time - last) / 1000) * FPS
      last = time
      if (clock.jumps !== jumps) { jumps = clock.jumps; exact = clock.frame; enter(spanAt(spans, clock.frame)) }
      let next = clock.frame
      if (now?.from != null && element && !element.error) {
        // `currentTime` is ahead of an old picture while the video is being wound
        if (!element.seeking) next = Math.max(clock.frame, now.at + Math.floor(element.currentTime * FPS + 0.01) - now.from)
        if (element.ended) next = now.at + now.n
        exact = next
      } else { exact += passed; next = Math.floor(exact) }
      if (next >= reel.length - 1) { clock.move(reel.length - 1); clock.play(false); return }
      if (now && next >= now.at + now.n) { clock.move(now.at + now.n); exact = clock.frame; enter(spanAt(spans, clock.frame)) } else clock.move(next)
      timer = requestAnimationFrame(step)
    }
    enter(spanAt(spans, clock.frame))
    timer = requestAnimationFrame(step)
    return () => { live = false; cancelAnimationFrame(timer); element?.pause() }
  }, [playing, spans, reel.length, video?.url])

  // Another colour has to be drawn first: until then the moment stands as the video has it.
  const shown = covered || (stands && !still)
  return <div className="pl" ref={box} data-live="" data-playing={playing || undefined}>
    {still && !covered && <img alt="" src={still} style={standing({ fit, aim: aim?.split(',').map(Number) }, reel.stage)} />}
    {video && <video ref={film} src={video.url} playsInline preload="auto" style={{ visibility: shown ? 'visible' : 'hidden' }} />}
    <div className="gr" ref={layer} aria-hidden="true" />
    {loading != null && <span className="tag old">{t('videoLoading', loading)}</span>}
    {children}
    {big && <button className="big" onClick={() => clock.play(!playing)} aria-label={t(playing ? 'pause' : 'play')}><span><Icon name={playing ? 'pause' : 'play'} /></span></button>}
  </div>
}

// While playing over a gap one still picture is enough: the first one of its shot.
function holdOf(reel, seen, frame) {
  const clip = reel.clips.find(each => frame >= each.at && frame < each.at + each.n)
  const insert = reel.inserts.findLast(each => frame >= each.start && frame < each.end)
  const first = insert ? insert.in : clip ? clip.first : seen.frame
  return placeKey(seen, first)
}
const placeKey = (seen, frame) => `${seen.src}/${frame}/${seen.fit ?? 'cover'}/${(seen.aim ?? [0.5, 0.5]).join()}/${seen.shade ?? ''}`

export function useSeekBar(clock, length) {
  return event => {
    if (event.button) return
    const bar = event.currentTarget, box = bar.getBoundingClientRect()
    const go = x => clock.seek(clamp((x - box.left) / box.width, 0, 1) * (length - 1))
    go(event.clientX)
    bar.setPointerCapture(event.pointerId)
    const move = each => go(each.clientX)
    const up = () => { bar.removeEventListener('pointermove', move); bar.removeEventListener('pointerup', up); bar.removeEventListener('pointercancel', up) }
    bar.addEventListener('pointermove', move)
    bar.addEventListener('pointerup', up)
    bar.addEventListener('pointercancel', up)
  }
}

export const seekKeys = (clock, length) => event => {
  const step = { ArrowLeft: -30, ArrowRight: 30, PageUp: -150, PageDown: 150, Home: -length, End: length }[event.key]
  if (!step) return
  event.preventDefault()
  event.stopPropagation()
  clock.seek(clamp(clock.frame + step, 0, length - 1))
}
