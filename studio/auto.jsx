import { useEffect, useMemo, useState } from 'react'
import { Bar, findingOf, Icon, nameOf } from './bits.jsx'
import { clock as clockText, contentOf, describe, find, isClosed, isOpen, pictureAt, scoreOf, shots, tenths } from './model.js'
import { Refused } from './net.js'
import { Picture, Player, useClock, useDrawings } from './player.jsx'

const STEPS = 6

// Where the work is, from what is there already: nothing here is remembered by the screen, so after
// a restart it shows the same.
export function stepOf(reel, work, phase) {
  const step = work?.step ?? ''
  if (phase === 'fetch') return 0
  if (phase === 'transcribe') return 1
  if (!reel.clips.length) return reel.sources.some(source => source.kind === 'video' && !source.said && !source.heard) && phase !== 'work' ? 1 : 2
  if (phase !== 'work') return 2
  if (step === 'sound') return 4
  if (step === 'joining') return 5
  return 3
}

function Steps({ t, now }) {
  return <ol className="steps">{Array.from({ length: STEPS }, (_, i) => {
    const state = i < now ? 'ok' : i === now ? 'on' : 'wait'
    return <li data-s={state} key={i}><Icon name={{ ok: 'ok', on: 'spin', wait: 'wait' }[state]} className={state === 'on' ? 'spin' : ''} /><span>{t(`steps.${i}`)}</span></li>
  })}</ol>
}

function readyShots(reel, work, list) {
  const { ready, percent = 0 } = work ?? {}
  return list.filter(shot => shot.card ? false : ready ? ready.includes(shot.clip) : shot.end <= (percent / 90) * reel.footage).length
}

export function Storyboard({ studio, limit, onPick }) {
  const { t, reel, net, clock, fontReady, lang } = studio
  const list = useMemo(() => shots(reel), [contentOf(reel)])
  const busy = limit != null
  const shown = busy ? list.slice(0, limit) : list
  const titles = useMemo(() => (reel.stage && (reel.stage.scenes || reel.stage.frame) ? { ...reel.stage, captions: undefined } : null), [contentOf(reel)])
  const middles = shown.map(shot => Math.floor(Math.min(shot.start + 20, (shot.start + shot.end) / 2)))
  const [drawings, offstage] = useDrawings(titles, fontReady, middles)
  const now = useClock(clock, at => list.findIndex(shot => at.frame >= shot.start && at.frame < shot.end))
  return <>{offstage}<ul className="shots">{list.map((shot, i) => {
    if (i >= shown.length) return <li key={`${shot.id}-${shot.start}`}><div className="ghost" /><span className="mono">&nbsp;</span></li>
    const fresh = busy && i === shown.length - 1
    const place = shot.card ? null : { ...pictureAt(reel, middles[i]) }
    return <li key={`${shot.id}-${shot.start}`} data-cut={shot.cut && !busy ? '' : undefined}>
      <button className="shot" data-new={fresh ? '' : undefined} aria-pressed={!busy && i === now} aria-label={`${clockText(shot.start)}, ${shot.said || nameOf(t, find(reel, shot.id))}`} onClick={() => { clock.play(false); clock.seek(middles[i]); onPick?.(shot) }}>
        <Picture net={net} reel={reel.id} place={place} stage={reel.stage} drawing={drawings[middles[i]]} />
        <span className="mono">{fresh ? t('fresh') : t('seconds', tenths(shot.end - shot.start, lang))}</span><span className="ph">{shot.said}</span>
      </button></li>
  })}</ul></>
}

// With `edit` the person marks the point here, and sends the agent back to it.
export function Task({ studio, task, edit }) {
  const { t, reel, clock, editable, tell, offline, telling } = studio, closed = isClosed(task)
  const kind = task.state === 'skipped' ? 'off' : task.state === 'done' ? (closed ? 'ok' : 'eye') : task.state === 'failed' ? 'bad' : 'wait'
  // The agent makes the cut and then forgets to mark the points: that is no proof of either.
  const waits = task.state === 'recheck' ? 'recheck' : reel.clips.length ? 'unmarked' : 'todo'
  const why = task.why || { off: t('notNeeded'), eye: t('checkYourself'), bad: t('failed'), ok: task.agreed ? t('youSaid') : '', wait: t(waits) }[kind]
  const set = (act, facts) => <button className="btn sm" data-act={act} disabled={!editable} onClick={() => edit({ op: 'change_task', task: task.id, ...facts })}>{t(act)}</button>
  return <li className={kind} data-task={task.id}><Icon name={{ ok: 'ok', bad: 'warn', eye: 'eye', wait: 'wait', off: 'minus' }[kind]} /><span className="t">{task.quote}</span>
    {task.at != null && <button className="chip" onClick={() => clock.seek(task.at)} aria-label={t('goTo', clockText(task.at))}>{clockText(task.at)}</button>}
    {why && <span className="why">{why}</span>}
    {edit && <div className="row acts">{closed ? set('pointBack', { state: 'todo' }) : <>
      <button className="btn sm" data-act="finish" disabled={offline || telling} onClick={() => tell(t('finishPoint', task.quote))}>{t('finish')}</button>
      {set('pointDone', { state: 'done', agreed: true })}{isOpen(task) && set('pointSkip', { state: 'skipped' })}</>}</div>}</li>
}

// The failed ones too: the agent has told the reason and would not come back to them by itself.
export function FinishAll({ studio: { t, reel, offline, telling, tell } }) {
  const open = reel.brief.tasks.filter(isOpen).map(task => task.quote)
  return open.length > 0 && <button className="btn sm" data-act="finishAll" disabled={offline || telling} onClick={() => tell(t('finishPoints', open))}>{t('finishAll')}</button>
}

function BeforeAfter({ studio }) {
  const { t, reel, net, fontReady } = studio
  const last = reel.last, moment = last?.frame
  const frames = useMemo(() => (moment == null ? [] : [moment]), [moment])
  const before = useMemo(() => last?.before?.stage, [contentOf(reel)])
  const [old, offstage] = useDrawings(before, fontReady, frames)
  const compare = Boolean(last?.before)
  return <div className={`top2 ${compare ? '' : 'one'}`}>{offstage}
    {compare && <Picture net={net} reel={reel.id} place={pictureAt(last.before, moment)} stage={last.before.stage} drawing={old[moment]}><span className="tag old">{t('before')}</span></Picture>}
    <Player {...studio} big>{compare && <span className="tag">{t('after')}</span>}</Player>
    <p className="chg"><span className="mono">{t('version', reel.rev)}</span>{last ? describe(t, last.changes) : t('noChanges')}</p></div>
}

// What an attentive viewer would point at. The agent hears the same and puts it right or explains.
function Findings({ studio }) {
  const { t, reel, clock } = studio
  if (!reel.findings?.length) return null
  return <div className="attn" data-findings=""><div className="sec"><h3>{t('findings')}</h3><span className="mono">{reel.findings.length}</span></div>
    <ul className="list">{reel.findings.map((found, i) => <li className="bad" key={`${found.code}-${i}`}><Icon name="warn" /><span className="t">{findingOf(t, found)}</span>
      {found.at != null && <button className="chip" onClick={() => { clock.play(false); clock.seek(found.at) }} aria-label={t('goTo', clockText(found.at))}>{clockText(found.at)}</button>}</li>)}</ul></div>
}

function useCover({ reel, net }) {
  const [picture, setPicture] = useState({ key: '', url: '' })
  const key = reel.cover ? `${reel.id}/${reel.cover.rev}/${reel.cover.size}` : ''
  useEffect(() => {
    if (!key) return
    let live = true, timer = 0
    const ask = () => net.cover(reel.id).then(url => live && setPicture({ key, url }), error => { if (live && !(error instanceof Refused)) timer = setTimeout(ask, 10000) })
    ask()
    return () => { live = false; clearTimeout(timer) }
  }, [key, net])
  return key && picture.key === key ? picture.url : ''
}

function Cover({ studio: { t, reel }, url, aside }) {
  if (!url) return null
  return <div className={`cover ${aside ? 'aside' : ''}`}><img src={url} alt={t('cover')} /><div><h3>{t('cover')}</h3><p className="dim">{t('coverNote')}</p>
    <a className="btn sm" data-act="cover" href={url} download={`${(reel.title || reel.id).replace(/[\\/:*?"<>|…]+/g, ' ').trim()}.jpg`}>{t('downloadCover')}</a></div></div>
}

export function Auto({ studio, note, onPick, toBrief }) {
  const { t, reel, work, phase, lang, agentBusy } = studio
  const [done, setDone] = useState(false), [past, setPast] = useState(false), cover = useCover(studio)
  if (phase === 'setup') return <div className="auto"><div className="now" role="status"><div className="l"><b>{t('setupTitle')}</b><span className="mono">{t('percent', work.percent ?? 0)}</span></div><Bar value={work.percent ?? 0} /><p>{t(work.kind === 'font' ? 'setupFont' : (work.step ?? '').startsWith('downloading') ? 'setupModel' : 'setupLibraries')}</p><p className="dim">{t('setupNote')}</p></div></div>
  const working = phase === 'fetch' || phase === 'transcribe' || phase === 'work' || (phase === 'waiting' && agentBusy)
  if (working) {
    const now = stepOf(reel, work, phase), percent = work && phase !== 'waiting' ? work.percent ?? 0 : 0
    const list = shots(reel), limit = phase === 'work' ? readyShots(reel, work, list) : list.length
    return <div className="auto"><div className="now" role="status"><div className="l"><b>{t(`now.${now}`)}</b><span className="mono">{t('stepOf', now + 1, STEPS)}</span></div><Bar value={((now + percent / 100) / STEPS) * 100} /></div>
      <div className="frames">{reel.clips.length ? <Storyboard studio={studio} limit={limit} /> : <><Materials studio={studio} /><p className="hint">{t('firstFrames')}</p></>}</div><Steps t={t} now={now} /></div>
  }
  if (!reel.video && !reel.clips.length) return <div className="auto">{note && <div className="nt">{note}</div>}<div className="now"><div className="l"><b>{t('waitingTitle')}</b></div><p className="dim">{t('waitingText')}</p></div><div className="frames"><Materials studio={studio} /></div></div>
  const ready = reel.brief.tasks.filter(isClosed), need = reel.brief.tasks.filter(task => !isClosed(task))
  const cut = reel.cuts.reduce((sum, each) => sum + each.n, 0)
  // Two columns that do not wait for each other where there is room, one below the other elsewhere.
  return <div className="auto whole"><div className="col">{note}<BeforeAfter studio={studio} />
    <Findings studio={studio} />
    <Cover studio={studio} url={cover} aside /></div>
    <div className="col"><div className="frames"><div className="hd"><h3>{t('frames')}</h3><span className="mono">{t('totals', tenths(reel.length, lang), Math.round(cut / 30))}</span></div><Storyboard studio={studio} onPick={onPick} /></div>
    <Cover studio={studio} url={cover} />
    {reel.brief.tasks.length > 0 && <div className="attn"><div className="sec"><h3>{t('yourInstruction')}</h3><Score t={t} brief={reel.brief} /></div>
      <ul className="list points">{reel.brief.gaps.map(gap => <Gap t={t} text={gap} key={gap} />)}{need.map(task => <Task studio={studio} task={task} key={task.id} />)}{done && ready.map(task => <Task studio={studio} task={task} key={task.id} />)}</ul>
      {need.length > 0 && <div className="row"><FinishAll studio={studio} /><button className="link" data-act="points" onClick={toBrief}>{t('markYourself')}</button></div>}
      {ready.length > 0 && <button className="fold" onClick={() => setDone(!done)} aria-expanded={done}><Icon name="right" />{done ? t('hideDone') : t('moreDone', ready.length)}</button>}</div>}
    {reel.history.length > 0 && <div className="histo"><button className="fold" onClick={() => setPast(!past)} aria-expanded={past}><Icon name="right" />{t('history')}</button>
      {past && <ol className="steps past">{reel.history.map(each => <li key={each.rev}><span className="mono">{each.rev}</span><span>{describe(t, each.changes)}</span><span className="mono">{t(each.by === 'person' ? 'byPerson' : 'byAgent')}</span></li>)}</ol>}</div>}</div></div>
}

// How many of the tasks are done. What got into none of them is no task, so it is counted apart.
export const Score = ({ t, brief: { tasks, gaps } }) => <span className="mono">{t('doneOf', ...scoreOf(tasks))}{gaps.length > 0 && ` · ${t('unclear', gaps.length)}`}</span>

export const Gap = ({ t, text }) => <li className="bad"><Icon name="warn" /><span className="t">«{text.replace(/^[\s.,;:–—-]+|[\s,;:–—-]+$/g, '')}»</span><span className="why">{t('notUnderstood')}</span></li>

function Materials({ studio }) {
  const { reel, net, t, lang } = studio
  return <ul className="shots">{reel.sources.filter(source => source.kind !== 'music').map(source => <li key={source.id}><div className="shot"><Picture net={net} reel={reel.id} place={{ src: source.id, frame: Math.floor((source.frames ?? 0) / 4) }} /><span className="mono">{source.number}{source.frames ? ` · ${t('seconds', tenths(source.frames, lang))}` : ''}</span></div></li>)}</ul>
}
