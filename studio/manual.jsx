import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Icon, nameOf, said } from './bits.jsx'
import { allWords, clock as clockText, describe, dropClip, find, hasCard, LOUD, marks, moveOver, plan, restoring, shiftClip, shiftMusic, shots, staleBy, stepOver, tenths, textOf, toneOf, trimClip } from './model.js'
import { Player, seekKeys, useClock, useSeekBar, useStill } from './player.jsx'
import { Read } from './tabs.jsx'

const TRACKS = [['clips', 'film'], ['scenes', 'layers'], ['inserts', 'image'], ['text', 'text'], ['voice', 'voice'], ['music', 'music']]

// The loudness of the video in 220 columns, in the order of the new edit.
function useWave(reel, video) {
  const [peaks, setPeaks] = useState(null)
  useEffect(() => {
    if (!video) return
    let live = true
    video.blob.arrayBuffer().then(bytes => new OfflineAudioContext(1, 1, 8000).decodeAudioData(bytes)).then(sound => {
      if (!live) return
      const samples = sound.getChannelData(0), each = sound.sampleRate / 30, out = []
      for (let frame = 0; frame * each < samples.length; frame++) {
        let most = 0
        for (let i = Math.floor(frame * each); i < Math.min(samples.length, (frame + 1) * each); i += 4) most = Math.max(most, Math.abs(samples[i]))
        out.push(most)
      }
      setPeaks({ video, loud: out })
    }, () => live && setPeaks(null)) // a video without sound has no wave to draw
    return () => { live = false }
  }, [video])
  return useMemo(() => {
    if (!video || peaks?.video !== video) return null
    const { loud } = peaks, spans = plan(reel.clips, video.pieces), top = loud.reduce((most, each) => Math.max(most, each), 0.05), out = []
    for (let i = 0; i < 220; i++) {
      const from = (i / 220) * reel.length, to = ((i + 1) / 220) * reel.length
      let most = 0
      for (let frame = Math.floor(from); frame < to; frame++) { const span = spans.find(each => frame >= each.at && frame < each.at + each.n); if (span?.from != null) most = Math.max(most, loud[span.from + frame - span.at] ?? 0) }
      const high = Math.max(0.03, most / top) * 48
      out.push(`M${i + 0.5} ${50 - high}V${50 + high}`)
    }
    return out.join('')
  }, [reel, video, peaks])
}

function Block({ item, id, from, to, length, label, name, selected, changed, editable, onDown, onKey, onPick, back, children }) {
  const box = useRef(null), [tight, setTight] = useState(false)
  useLayoutEffect(() => {
    const look = () => setTight(box.current.firstChild.offsetWidth + 8 > box.current.clientWidth)
    look()
    const watch = new ResizeObserver(look)
    watch.observe(box.current)
    return () => watch.disconnect()
  }, [label])
  const left = `${(from / length) * 100}%`, width = `${((to - from) / length) * 100}%`
  return <button className="blk" ref={box} data-id={id} data-sel={selected ? '' : undefined} data-chg={changed ? '' : undefined} data-tight={tight || undefined} aria-pressed={selected} aria-label={`${name}, ${clockText(from)}`}
    data-left={left} data-width={width} style={{ left, width, ...back }} onPointerDown={event => onDown?.(event, item, id)} onKeyDown={event => onKey?.(event, id)} onClick={event => { if (event.detail === 0) onPick(id) }}>
    <span>{label}</span>{children}{selected && editable && item?.type === 'clip' && <><span className="grip" data-e="0" /><span className="grip" data-e="1" /></>}</button>
}

function ClipBlock({ studio, clip, ...rest }) {
  const url = useStill(studio.net, studio.reel.id, { src: clip.src, frame: clip.first + Math.floor(Math.min(20, clip.n / 2)), shade: clip.shade }) // the one the storyboard has asked for already
  return <Block {...rest} back={url ? { backgroundImage: `url(${url})` } : undefined} />
}

export function Manual({ studio, note, selected, select, zoom, setZoom, edit, mark, goText, dirty }) {
  const { t, reel, clock, editable, video, lang, phase } = studio
  const open = useRef(editable), lanes = useRef(null), scroll = useRef(null), head = useRef(null), focus = useRef(null)
  const [hint, setHint] = useState('')
  open.current = editable
  const wave = useWave(reel, video), length = Math.max(1, reel.length), item = find(reel, selected)
  const changed = useMemo(() => new Set((dirty ? reel.last?.changes ?? [] : []).map(each => each.op === 'set' ? 'music' in (each.fields ?? {}) && 'music' : each.clip ?? each.insert ?? each.scene)), [reel, dirty])
  const seek = useSeekBar(clock, length), second = useClock(clock, now => Math.floor(now.frame / 30))
  const card = hasCard(reel) && find(reel, reel.scenes.find(scene => scene.fixed === 'end')?.id)

  useEffect(() => {
    // While it plays, a cursor that leaves the part in view takes the tracks along. Scrolled away by
    // hand it is let go, and so it is while a block is in the hand: the block would slip from it.
    let was = clock.frame, playing = false, jumps = clock.jumps
    const place = () => {
      if (!head.current) return
      head.current.style.left = `${(clock.frame / length) * 100}%`
      const box = scroll.current, at = frame => (frame / length) * box.scrollWidth - box.scrollLeft, seen = x => x >= 0 && x < box.clientWidth
      if (clock.playing && box.scrollWidth > box.clientWidth && !seen(at(clock.frame)) && (!playing || jumps !== clock.jumps || seen(at(was))) && !lanes.current.querySelector('[data-drag]')) box.scrollLeft += at(clock.frame) - box.clientWidth * 0.1
      was = clock.frame
      playing = clock.playing
      jumps = clock.jumps
    }
    place()
    return clock.hear(place)
  }, [clock, length])
  useLayoutEffect(() => { const box = scroll.current; if (box) box.scrollLeft = (clock.frame / length) * box.scrollWidth - box.clientWidth / 2 }, [zoom])
  // a clip that was in the hand may be gone from the reel, and its mark with it
  useEffect(() => { setHint(''); const drop = lanes.current?.querySelector('.drop'); if (drop) drop.style.display = 'none' }, [reel.rev])
  // after a move by the keys the same block keeps the focus, wherever it is now
  useEffect(() => { if (focus.current) { lanes.current?.querySelector(`.blk[data-id="${focus.current}"]`)?.focus({ preventScroll: true }); focus.current = null } }, [reel.rev])

  const pick = id => { select(id); const found = find(reel, id); if (found) { clock.play(false); clock.seek(found.start) } }
  const saidIn = id => { const clip = reel.clips.find(each => each.clip === id); return textOf(clip.words.slice(0, 3)) || nameOf(t, find(reel, id)) }
  const nudge = (id, step) => { const what = find(reel, id); return !what || what.fixed ? null : what.type === 'clip' ? shiftClip(reel, id, step) : what.type === 'music' ? shiftMusic(reel, step * 15).edit : stepOver(reel, what, step) }

  const down = (event, what, id) => {
    if (event.button) return
    const box = event.currentTarget, grip = event.target.closest('.grip'), start = event.clientX, perPixel = length / lanes.current.getBoundingClientRect().width
    const movable = editable && what && !what.fixed
    let moved = false, plan = null
    box.setPointerCapture(event.pointerId)
    const drop = lanes.current.querySelector('.drop')
    const move = each => {
      const by = each.clientX - start
      if (!moved && Math.abs(by) < 4) return
      if (!movable) return
      moved = true
      box.dataset.drag = ''
      if (grip) {
        const edge = +grip.dataset.e
        plan = trimClip(find(reel, id), edge, Math.round(by * perPixel))
        box.style.width = `${(plan.n / length) * 100}%`
        if (!edge) box.style.left = `${((what.start + plan.by) / length) * 100}%`
        setHint(t('hintLength', nameOf(t, what), tenths(plan.n, lang)))
        return
      }
      box.style.transform = `translateX(${by}px)`
      const at = what.start + by * perPixel
      if (what.type === 'clip') {
        plan = dropClip(reel, id, at + (what.end - what.start) / 2)
        drop.style.left = `${(plan.at / length) * 100}%`
        drop.style.display = 'block'
        setHint(plan.after === 'start' ? t('hintFirst', nameOf(t, what)) : t('hintAfter', nameOf(t, what), saidIn(plan.after)))
      } else if (what.type === 'music') {
        plan = shiftMusic(reel, by * perPixel) // its end is the end of the reel: only the beginning moves
        box.style.transform = ''
        box.style.left = `${(plan.at / length) * 100}%`
        box.style.width = `${((length - plan.at) / length) * 100}%`
        setHint(t('hintTime', nameOf(t, what), clockText(plan.at)))
      } else {
        plan = moveOver(reel, what, at)
        setHint(plan.said ? t('hintWord', nameOf(t, what), plan.said) : t('hintTime', nameOf(t, what), clockText(plan.start)))
      }
    }
    const end = async each => {
      for (const [name, act] of [['pointermove', move], ['pointerup', end], ['pointercancel', end]]) box.removeEventListener(name, act)
      drop.style.display = 'none'
      if (!moved) return pick(id)
      select(id)
      setHint('')
      // The block waits where it was dropped until the project has answered; then it stands where
      // the project says, which after a refusal is its old place or somewhere new.
      // the agent may have begun its work while the block was in the hand
      if (each.type === 'pointerup' && plan?.edit && open.current) await edit(plan.edit)
      delete box.dataset.drag
      box.style.transform = ''
      box.style.left = box.dataset.left
      box.style.width = box.dataset.width
    }
    box.addEventListener('pointermove', move)
    box.addEventListener('pointerup', end)
    box.addEventListener('pointercancel', end)
  }
  const key = (event, id) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]
    if (!step) return
    event.preventDefault()
    select(id)
    const change = editable && nudge(id, step)
    if (change) { focus.current = id; edit(change) }
  }
  const block = (what, label, more) => ({ item: what, id: what.id, from: what.start, to: what.end, length, label, name: nameOf(t, what), selected: selected === what.id, changed: changed.has(what.id), editable, onDown: down, onKey: key, onPick: pick, ...more })

  const spots = useMemo(() => { const by = new Map(); for (const cut of reel.cuts) by.set(cut.at, [...(by.get(cut.at) ?? []), cut]); return [...by] }, [reel])
  const lane = {
    clips: <>{reel.clips.map(clip => <ClipBlock studio={studio} clip={clip} key={clip.clip} {...block(find(reel, clip.clip), '')} />)}{card && <Block {...block(card, '')} back={{ background: reel.stage?.brand?.primary ?? '#16181d' }} />}
      {spots.map(([at, list]) => <button className="snip" key={at} data-id={list[0].id} data-sel={list.some(cut => cut.id === selected) ? '' : undefined} style={{ left: `${(at / length) * 100}%` }} onClick={() => pick(list[0].id)} aria-label={`${t('cutPiece', tenths(list.reduce((sum, cut) => sum + cut.n, 0), lang))}, ${clockText(at)}`} />)}<i className="drop" /></>,
    scenes: reel.scenes.map(scene => { const what = find(reel, scene.id); return <Block key={scene.id} {...block(what, nameOf(t, what))} /> }),
    inserts: reel.inserts.map(insert => { const what = find(reel, insert.id); return <Block key={insert.id} {...block(what, nameOf(t, what))} /> }),
    text: reel.clips.filter(clip => textOf(clip.words)).map(clip => <button className="blk" key={clip.clip} data-doubt={clip.words.some(word => word.doubt) || undefined} style={{ left: `${(clip.at / length) * 100}%`, width: `${(clip.n / length) * 100}%` }} onClick={() => goText(clip)} aria-label={`${t('tabText')}, ${clockText(clip.at)}`}><span>{textOf(clip.words)}</span></button>),
    voice: wave && <svg className="voice" viewBox="0 0 220 100" preserveAspectRatio="none" aria-hidden="true"><path d={wave} stroke="currentColor" strokeWidth=".55" fill="none" /></svg>,
    music: reel.music && <Block {...block(find(reel, 'music'), t('music'))} />
  }
  return <div className={`man ${editable ? '' : 'lock'}`}>{note}
    <div className="man-top"><div className="man-pl"><Player {...studio} big /></div>
      <Inspector studio={studio} item={item} select={select} edit={edit} nudge={nudge} mark={mark} />
      <div className="man-side"><Read studio={studio} side edit={edit} onCut={pick} /></div></div>
    <div className="trans"><Transport studio={studio} /><span className="sp" />
      <button className="play" onClick={() => setZoom(Math.max(1, zoom / 2))} disabled={zoom <= 1} aria-label={t('smaller')}><Icon name="minus" /></button><button className="play" onClick={() => setZoom(Math.min(8, zoom * 2))} disabled={zoom >= 8} aria-label={t('larger')}><Icon name="plus" /></button></div>
    <div className="tl"><div className="ic"><i style={{ height: 18 }} />{TRACKS.map(([name, icon]) => <span data-l={name} key={name} title={t(`tracks.${name}`)}><Icon name={icon} /><em>{t(`tracks.${name}`)}</em></span>)}</div>
      <div className="scroll" ref={scroll}><div className="lanes" ref={lanes} style={{ width: `${zoom * 100}%` }}><div className="ruler" role="slider" tabIndex={0} aria-label={t('position')} aria-valuemin={0} aria-valuemax={Math.floor(length / 30)} aria-valuenow={second} aria-valuetext={clockText(second * 30)} onPointerDown={seek} onKeyDown={seekKeys(clock, length)}>{marks(length, 5 * zoom).map(at => <i key={at} style={{ left: `${(at / length) * 100}%` }}>{clockText(at)}</i>)}</div>
        {TRACKS.map(([name]) => <div className="lane" data-l={name} key={name}>{lane[name]}</div>)}<div className="head" ref={head} /></div></div></div>
    <p className="hint" data-hint="" role="status">{hint || (studio.saving ? t('saving') : staleBy(reel) === 'edits' && reel.last ? `${describe(t, reel.last.changes)}.` : '')}</p></div>
}

export function Transport({ studio }) {
  const { t, reel, clock } = studio, playing = useClock(clock, now => now.playing), time = useClock(clock, now => clockText(now.frame))
  return <><button className="play" onClick={() => clock.play(!playing)} disabled={!reel.clips.length} aria-label={t(playing ? 'pause' : 'play')}><Icon name={playing ? 'pause' : 'play'} /></button><span className="mono"><b>{time}</b> / {clockText(reel.length)}</span></>
}

export function Strip({ studio }) {
  const { t, reel, clock } = studio, seek = useSeekBar(clock, reel.length), second = useClock(clock, now => Math.floor(now.frame / 30)), head = useRef(null)
  useEffect(() => { const place = () => { if (head.current) head.current.style.left = `${(clock.frame / Math.max(1, reel.length)) * 100}%` }; place(); return clock.hear(place) }, [clock, reel.length])
  return <div className="strip" role="slider" tabIndex={0} aria-label={t('position')} aria-valuemin={0} aria-valuemax={Math.floor(reel.length / 30)} aria-valuenow={second} onPointerDown={seek} onKeyDown={seekKeys(clock, reel.length)}>
    {shots(reel).map(shot => <span className="s" key={`${shot.id}-${shot.start}`} data-k={shot.card ? 'scene' : reel.inserts.some(insert => insert.id === shot.id) ? 'insert' : ''} style={{ left: `calc(${(shot.start / reel.length) * 100}% + 1px)`, width: `calc(${((shot.end - shot.start) / reel.length) * 100}% - 2px)` }} />)}<div className="head" ref={head} /></div>
}

function Inspector({ studio, item, select, edit, nudge, mark }) {
  const { t, reel, editable, lang, offline, agentBusy, phase } = studio, [open, setOpen] = useState(false)
  const colour = <Colour studio={studio} item={item} edit={edit} open={open} setOpen={setOpen} whole={() => select(null)} />
  if (!item) return <div className="insp">{reel.clips.length > 0 && colour}<h3>{t(editable ? 'move' : 'lookOnly')}</h3><p className="long">{t(editable ? 'moveText' : offline ? 'lockedOffline' : !reel.clips.length ? 'lockedEmpty' : agentBusy && phase !== 'work' && phase !== 'render' ? 'busyAgent' : 'lockedWork')}</p></div>
  const name = nameOf(t, item), long = tenths(item.end - item.start, lang), span = `${clockText(item.start)}–${clockText(item.end)}, ${t('seconds', long)}`
  const write = <button className="link" onClick={() => mark(item.start, item.type === 'cut' ? `${t('cutPiece', tenths(item.n, lang))}${item.text ? ` «${item.text}»` : ''}: ` : `${name}: `, true)}>{t('write')}</button>
  const step = (by, label, icon) => { const change = nudge(item.id, by); return <button className="btn sm sq" disabled={!editable || !change} onClick={() => edit(change)} aria-label={t(label)}><Icon name={icon} /></button> }
  if (item.type === 'clip') {
    const edge = (side, label, less, more) => {
      const now = item.trim[side] * (side ? -1 : 1), cut = trimClip(item, side, side ? -6 : 6), back = trimClip(item, side, side ? 6 : -6)
      return <div className="stepper"><span>{t(label)}<b>{now > 0 ? '−' : now < 0 ? '+' : ''}{t('seconds', tenths(Math.abs(now), lang))}</b></span>
        <button className="btn sm sq" data-e={side} disabled={!editable || !cut.edit} onClick={() => edit(cut.edit)} aria-label={t(less)}><Icon name="minus" /></button><button className="btn sm sq" data-e={side} disabled={!editable || !back.edit} onClick={() => edit(back.edit)} aria-label={t(more)}><Icon name="plus" /></button></div>
    }
    const only = reel.clips.length < 2
    return <div className="insp"><h3>{name}</h3><span className="mono">{span}</span>{item.kind !== 'photo' && edge(0, 'begin', 'startLater', 'startEarlier')}{edge(1, 'end', 'endEarlier', 'endLater')}
      <div className="row">{step(-1, 'earlier', 'left')}{step(1, 'later', 'right')}<button className="btn sm" data-act="cut" disabled={!editable || only} title={only ? t('lastOne') : undefined} onClick={() => edit({ op: 'cut', clip: item.id })}>{t('cut')}</button></div>{colour}{write}</div>
  }
  if (item.type === 'cut') return <div className="insp">{reel.cuts.filter(cut => cut.at === item.at).map(cut => <div className="piece" key={cut.id}><h3>{t(cut.clip ? 'pausePiece' : 'cutPiece', tenths(cut.n, lang))}</h3>{cut.why && <span className="mono">{said(t, 'why', cut.why)}</span>}{cut.text && <p>«{cut.text}»</p>}
    <div><button className="btn sm" data-act="restore" disabled={!editable} onClick={() => edit(restoring(cut))}>{t('restore')}</button></div></div>)}{write}</div>
  if (item.type === 'music') return <div className="insp"><h3>{name}</h3><span className="mono">{[item.number && t('fileNumber', item.number), t('comesIn', clockText(item.start))].filter(Boolean).join(' · ')}</span><Level t={t} level={item.level} editable={editable} edit={edit} />
    <div className="row">{step(-1, 'startEarlier', 'left')}{step(1, 'startLater', 'right')}<button className="btn sm" data-act="mute" disabled={!editable} onClick={() => edit({ op: 'set', music: null })}>{t('noMusic')}</button></div>{write}</div>
  if (item.fixed) return <div className="insp"><h3>{name}</h3><span className="mono">{t('seconds', long)} {item.fixed === 'end' ? t('afterReel') : ''}</span>{item.text && <p>«{item.text.replace(/\n/g, ' ')}»</p>}{write}</div>
  const words = textOf(allWords(reel).filter(word => word.start >= item.start - 1 && word.start < item.end))
  return <div className="insp"><h3>{name}</h3><span className="mono">{span}</span>{item.text && <p>«{item.text.replace(/\n/g, ' ')}»</p>}<p>{words ? t('holds', words) : t('holdsFrames')}</p><div className="row">{step(-1, 'earlier', 'left')}{step(1, 'later', 'right')}</div>{item.type === 'insert' && colour}{write}</div>
}

const TONES = ['warmth', 'tint', 'saturation', 'brightness', 'contrast']

// The colour of a clip or an insert; of the whole reel when nothing is chosen. What one of them has
// of its own stands above the reel's, so its knobs begin where the reel's stand.
function Colour({ studio, item, edit, open, setOpen, whole }) {
  const { t, reel, editable } = studio, own = (item ?? reel).color ?? {}, under = item ? reel.color ?? {} : {}, now = { ...under, ...own }
  const box = useRef(null)
  // the knobs of a clip would open below the edge of the panel, where nobody looks for them
  useEffect(() => { if (open) box.current.parentElement.scrollTop = box.current.offsetTop - box.current.parentElement.offsetTop }, [open, item?.id])
  const send = color => edit(!item ? { op: 'set', color } : item.type === 'clip' ? { op: 'look', clip: item.id, color } : { op: 'change_insert', insert: item.id, color })
  return <details className="colour" data-of={item?.id ?? 'reel'} ref={box} open={open} onToggle={event => setOpen(event.currentTarget.open)}><summary>{t(item ? 'colour' : 'colourAll')}{Object.keys(own).length > 0 && <i />}</summary>
    <label className="tick"><input type="checkbox" checked={Boolean(now.auto)} disabled={!editable} onChange={event => send({ auto: toneOf(event.target.checked, under.auto) })} />{t('tones.auto')}</label>
    {TONES.map(name => <Knob key={`${item?.id}/${name}`} name={t(`tones.${name}`)} said={value => (value > 0 ? `+${value}` : value < 0 ? `−${-value}` : '0')} min={-100} max={100} value={now[name] ?? 0} editable={editable} send={value => send({ [name]: toneOf(value, under[name]) })} />)}
    <button className="btn sm" data-act="plain" disabled={!editable || !Object.keys(own).length} onClick={() => send(null)}>{t(item && Object.keys(under).length ? 'colourAsReel' : 'colourAsFilmed')}</button>
    {item && <button className="link" data-act="whole" onClick={whole}>{t('colourAll')}</button>}</details>
}

const Level = ({ t, level, editable, edit }) => <Knob name={t('level')} said={value => t('db', value)} min={LOUD[0]} max={LOUD[1]} value={level} editable={editable} send={value => edit({ op: 'set', music: { level: value } })} />

function Knob({ name, said, min, max, value, editable, send }) {
  const [now, setNow] = useState(value), timer = useRef(0), sent = useRef(false)
  useEffect(() => setNow(value), [value])
  // Once for every move of the hand. Refused, the slider goes back: left as it was, it would send
  // the same number again as soon as the person presses anything else.
  const save = async () => {
    clearTimeout(timer.current)
    timer.current = 0
    if (now === value || sent.current) return
    if (!editable) return setNow(value) // the agent has begun its work meanwhile
    sent.current = true
    if (!(await send(now))) setNow(value)
    sent.current = false
  }
  // the keys go one step at a time: five presses are one edit, not five
  const last = useRef(save)
  last.current = save
  const later = () => { clearTimeout(timer.current); timer.current = setTimeout(() => last.current(), 600) }
  // Escape right after a key puts the knob away: what was set is saved all the same
  useEffect(() => () => { if (timer.current) last.current() }, [])
  return <label>{name}: {said(now)}<input type="range" min={min} max={max} value={now} disabled={!editable && !sent.current} onChange={event => setNow(+event.target.value)} onPointerUp={save} onPointerCancel={save} onKeyUp={later} onBlur={save} /></label>
}
