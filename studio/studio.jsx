import { host, usePluginI18n, useI18n, useValue } from '@hermes/plugin-sdk'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Auto } from './auto.jsx'
import { bring, send } from './chat.js'
import { Bar, Icon, linkSaid, megabytes, nameOf, notesOf } from './bits.jsx'
import { Manual, Strip, Transport } from './manual.jsx'
import { Line, lines, useLine, withMark } from './line.jsx'
import { clock as clockText, find, scoreOf, staleBy } from './model.js'
import { notThere, Refused, serverBroke } from './net.js'
import { Clock } from './player.jsx'
import { loadFont } from '../stage/stage.ts'
import { BriefTab, Drop, FilesTab, TextTab } from './tabs.jsx'

export const ID = 'hermes-reelsmaker'
const BUSY = ['setup', 'fetch', 'transcribe', 'work', 'render']
const QUICK = 1000, SLOW = 5000 // ms between looks: while work goes on, and in peace

// Which reel to show, asked from outside: by the card in the chat. Every open Studio hears it.
const asked = { reel: '', heard: new Set() }
export function show(reel) { asked.reel = reel; for (const listener of asked.heard) listener(reel) }

const never = { get: () => false, listen: () => () => {}, subscribe: () => () => {} }
const coarse = typeof matchMedia === 'function' ? matchMedia('(pointer: coarse)') : null

export function Studio({ ctx, net, news, aside }) {
  const t = usePluginI18n(ID), { locale } = useI18n(), lang = locale.startsWith('ru') ? 'ru' : 'en'
  const agentBusy = Boolean(useValue(host.state?.busy ?? never))
  const [id, setId] = useState(asked.reel || ctx.storage.get('reel', '') || null), [list, setList] = useState(null), [reel, setReel] = useState(null), [work, setWork] = useState(null), [failed, setFailed] = useState({}) // what is not asked for by itself any more
  const [offline, setOffline] = useState(false), [trouble, setTrouble] = useState(''), [message, setMessage] = useState(null)
  const [mode, setMode] = useState(() => ctx.storage.get('mode', 'auto')), [tab, setTab] = useState('edit'), [menu, setMenu] = useState(false)
  const [selected, select] = useState(null), [word, setWord] = useState(''), [zoom, setZoom] = useState(1)
  const [video, setVideo] = useState(null), [loading, setLoading] = useState(null), [fontReady, setFontReady] = useState(''), [attempt, setAttempt] = useState(0), [fontTry, setFontTry] = useState(0)
  const [saving, setSaving] = useState(false), [saved, setSaved] = useState(null), [uploads, setUploads] = useState([]), [touch, setTouch] = useState(Boolean(coarse?.matches))
  const line = useLine(id), [pointed, setPointed] = useState(0)
  const clock = useMemo(() => new Clock(), []), box = useRef(null), opener = useRef(null), body = useRef(null), stamp = useRef(''), look = useRef(() => {}), controls = useRef(new Map()), leaving = useRef([]), fontFails = useRef(0), going = useRef(null)
  const phase = reel?.phase ?? 'empty', say = (text, tone, act) => setMessage({ text, tone, act })
  const fail = (what, is) => setFailed(old => (Boolean(old[what]) === is ? old : { ...old, [what]: is }))
  const oops = error => (error instanceof Refused ? refused(error) : say(t(serverBroke(error) ? 'serverNote' : 'offline'), 'bad'))

  useEffect(() => { const change = () => setTouch(coarse.matches); coarse?.addEventListener('change', change); return () => coarse?.removeEventListener('change', change) }, [])
  useEffect(() => { asked.heard.add(setId); return () => asked.heard.delete(setId) }, [])
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  useEffect(() => () => { for (const control of controls.current.values()) control.state = 'leave'; for (const stop of leaving.current) stop() }, [])

  // --- what is in the project, asked again and again
  const here = useRef(id), asking = useRef(0), latest = useRef({}), mounted = useRef(true)
  here.current = id
  // An answer that was asked for before something newer happened is dropped: `ticket` is the count
  // of questions and edits at the moment of asking. So is one about a reel that was closed.
  // While work goes on, only how far it has come changes: the reel stays the same object, and
  // nothing that is drawn from it is drawn anew.
  const take = useCallback((answer, ticket) => {
    const far = next => setWork(old => (JSON.stringify(old) === JSON.stringify(next) ? old : next))
    if (answer.same) { if (answer.work && ticket === asking.current) far(answer.work); return }
    if (answer.reel && (answer.reel.id !== here.current || (ticket && ticket !== asking.current))) return
    // An edit has no ticket: what was read meanwhile may be newer than its answer. A look has one,
    // and an older version in it is the truth: the reel was recovered.
    if (!ticket && answer.reel && answer.reel.id === latest.current.id && answer.reel.rev < latest.current.rev) return
    stamp.current = answer.stamp ?? ''
    if (answer.reel) { latest.current = answer.reel; setReel(answer.reel); far(answer.reel.work) }
  }, [])
  const every = BUSY.includes(phase) || agentBusy ? QUICK : SLOW
  useEffect(() => {
    let live = true, timer = 0, fails = 0
    const again = ms => { clearTimeout(timer); if (live) timer = setTimeout(ask, ms) }
    async function ask() {
      clearTimeout(timer)
      try {
        if (!id) {
          const found = await net.reels()
          if (!live) return
          setList(found)
          const last = ctx.storage.get('reel', '')
          if (found.length) return setId(found.some(each => each.id === last) ? last : found[0].id)
        } else {
          const ticket = ++asking.current, answer = await net.look(id, stamp.current)
          if (!live) return
          take(answer, ticket)
        }
        fails = 0
        setOffline(false)
        setTrouble('')
        again(every)
      } catch (error) {
        if (!live) return
        if (error instanceof Refused) {
          if (error.code === 'not_found') { // it was removed: another one is shown when the person asks
            ctx.storage.remove('reel')
            if (asked.reel !== id && latest.current.id !== id) return setId(null) // only remembered from the last time
            if (asked.reel === id) asked.reel = ''
            clock.play(false)
            setReel(null)
            setOffline(false)
            return setTrouble('not_found')
          }
          setTrouble(error.code)
          setOffline(false)
        } else if (serverBroke(error)) {
          if (++fails > 1) { setOffline(false); setTrouble('server') }
        } else if (++fails > 1 || notThere(error)) { setOffline(true); setTrouble(notThere(error) ? 'enable' : '') }
        again(fails > 1 ? SLOW : QUICK)
      }
    }
    look.current = ask
    ask()
    return () => { live = false; clearTimeout(timer) }
  }, [id, every, net, take])
  useEffect(() => { stamp.current = ''; setTrouble(''); setFailed({}); setReel(null); select(null); setWord(''); setMessage(null); setVideo(null); setPointed(0); clock.play(false); clock.seek(0); if (id) ctx.storage.set('reel', id) }, [id])
  useEffect(() => news(facts => {
    if (!facts?.project || facts.project === id) return look.current()
    net.reels().then(found => { setList(found); const other = found.find(each => each.id === facts.project); if (other && id) say(t('otherReel', other.title || t('reel', other.id)), '', { label: t('show'), run: () => setId(other.id) }) }, () => {})
  }), [id, net, t])

  // The reel does not wait for the list of the others, that one is for the menu. One that cannot be
  // opened needs it all the more: the way out of it is another reel.
  useEffect(() => { if ((reel || trouble) && !list) net.reels().then(setList, () => {}) }, [reel?.id, trouble])

  // --- the video under the graphics
  const wanted = reel?.video, address = wanted ? `${reel.id}/${wanted.file}/${wanted.size}` : ''
  useEffect(() => {
    if (!address) return
    const stop = new AbortController()
    let again = 0
    setLoading(0)
    fail('video', false)
    net.video(reel.id, 'base', wanted, setLoading, stop.signal).then(blob => {
      if (stop.signal.aborted) return
      setVideo({ address, url: URL.createObjectURL(blob), blob, pieces: wanted.pieces, shades: wanted.shades, length: wanted.length, footage: wanted.footage })
      setLoading(null)
    }, error => {
      if (stop.signal.aborted) return
      setLoading(null)
      if (error instanceof Refused) look.current()
      if (serverBroke(error)) return fail('video', true)
      again = setTimeout(() => setAttempt(count => count + 1), SLOW)
    })
    return () => { clearTimeout(again); stop.abort(new Error('another video')) }
  }, [address, net, attempt])
  // The old video is on the screen until the new one has come: it is let go only then.
  useEffect(() => { if (video) return () => setTimeout(() => URL.revokeObjectURL(video.url), 2000) }, [video])
  // Nothing is drawn before its fonts are here: with others the lines would break elsewhere.
  // The picture "before" may have a font that the reel does not need any more.
  const fonts = [...new Set([reel?.stage, reel?.last?.before?.stage].flatMap(stage => stage ? Object.values(stage.fonts).flat() : []))].join()
  useEffect(() => {
    if (!fonts) return
    let live = true
    fail('fonts', false)
    Promise.all(fonts.split(',').map(name => net.font(id, name, loadFont)))
      .then(() => { fontFails.current = 0; if (live) setFontReady(fonts) }, error => {
        if (!live) return
        if (!serverBroke(error) || ++fontFails.current < 5) return ctx.setTimeout(() => setFontTry(count => count + 1), SLOW)
        fontFails.current = 0
        fail('fonts', true)
      })
    return () => { live = false }
  }, [id, fonts, fontTry])
  // "after" shows the same moment as "before"; on the tracks the person chooses the moment
  useEffect(() => { if (reel?.last?.frame != null && mode === 'auto' && !clock.playing) clock.seek(reel.last.frame) }, [reel?.id, reel?.last?.rev, mode])
  useEffect(() => { if (reel && clock.frame > reel.length) clock.seek(reel.length - 1) }, [reel?.length])
  useEffect(() => { if (reel && selected && !find(reel, selected)) select(null) }, [reel])

  // --- what the person does
  const refused = error => say(t(`refused.${{ no_libraries: 1, conflict: 1, working: 1, other_work: 1, not_that: 1, busy: 1, no_space: 1, bad_file: 1, gone: 1, refused: 1 }[error.code] ? error.code : 'other'}`, error.rev), 'bad', error.code === 'no_libraries' ? { label: t('install'), run: install } : null)
  const act = async (job, kind = 'work') => {
    const about = here.current
    setSaving(kind)
    setMessage(null)
    try {
      asking.current++
      const answer = await job()
      asking.current++
      take(answer)
      return answer
    } catch (error) {
      if (here.current !== about) return // another reel is open: this is not news about it
      if (error instanceof Refused) refused(error)
      else say(t(serverBroke(error) ? 'serverEdit' : 'lostAnswer'), 'bad')
      stamp.current = ''
      look.current() // the project is read again; an edit is never repeated by itself
    } finally { setSaving(false) }
  }
  // Made for the version on the screen at this moment: a drag that began before somebody else's
  // edit came is refused, not laid over it.
  const edit = async (change, rev = reel.rev) => {
    clock.play(false)
    going.current = { reel: reel.id, answer: act(() => net.edit(reel.id, rev, change), change.op === 'undo' ? 'undo' : 'edit') }
    const answer = await going.current.answer
    if (!answer) return
    if (change.op !== 'change_task') setSaved(answer.rev) // a mark changes nothing in the reel
    if (change.op === 'restore' || change.op === 'cut') select(null)
    const notes = notesOf(t, answer.notes)
    if (notes) say(notes)
    return true
  }
  // The press takes the hand off a slider, and its last move is only being saved then: that move is
  // what the person wants back, not the edit before it. An edit of a reel that was left is not.
  const beingSaved = saving === 'edit' && going.current.reel === id
  const undo = async () => {
    const last = beingSaved ? await going.current.answer : reel
    if (last) edit({ op: 'undo' }, last.rev)
  }
  const closeLost = lost => act(() => net.forgetLost(reel.id, lost))
  const make = what => act(() => net.make(reel.id, what, reel.rev))
  // The press is the person's yes to a large download: it stands beside its size, never by itself.
  const install = () => act(async () => { const to = here.current; return net.make(to, 'setup', (await net.look(to)).reel.rev) })
  const mark = (frame, text, tell) => {
    lines.set(id, withMark(lines.of(id), `${clockText(frame)} ${text}`))
    if (tell || !touch) setPointed(count => count + 1) // on a phone the keyboard would hide the frame
  }
  // `act` gets the chat of this reel: the one that its agent worked in last, else the one beside the
  // panel. The page gives its place to the chat; only Hermes can say what went wrong then.
  const toChat = async act => {
    const about = id, beside = aside ? '' : host.state.focusedStoredSessionId?.get() ?? ''
    if (lines.of(about).sending) return 'failed'
    lines.set(about, { sending: true })
    setMessage(null)
    let done = 'failed'
    try {
      const chat = (await net.chat(about)) || beside
      aside?.(about)
      done = await act(chat)
    } catch { /* the agent or the chat does not answer */ } finally { lines.set(about, { sending: false }) }
    const bad = { failed: 'notSent', unsure: 'notSure' }[done]
    if (bad) mounted.current ? say(t(bad), 'bad') : host.notify?.({ kind: 'error', message: t(bad) })
    return done
  }
  const openChat = () => toChat(async chat => host.composer.focus(await bring(host, chat)))
  const tell = async text => {
    const done = await toChat(chat => send(host, chat, t('toAgent', id, text), { page: Boolean(aside) }))
    if (done === 'sent') say(t('sent'), '', { label: t('openChat'), run: openChat })
    return done
  }
  const sendLine = async text => {
    const about = id
    if (await tell(text) === 'sent') lines.set(about, { text: '', mark: '' }) // else it stays where it was written
  }
  const download = async () => {
    const stop = new AbortController()
    leaving.current.push(() => stop.abort(new Error('closed')))
    setSaved({ percent: 0 })
    try {
      const blob = await net.video(reel.id, 'final', reel.final, percent => setSaved({ percent }), stop.signal)
      const link = document.createElement('a'), url = URL.createObjectURL(blob)
      link.href = url
      link.download = `${(reel.title || reel.id).replace(/[\\/:*?"<>|…]+/g, ' ').trim()}.mp4`
      link.click()
      setTimeout(() => URL.revokeObjectURL(url), 60000)
    } catch (error) { if (!stop.signal.aborted) oops(error) }
    setSaved(null)
  }

  const change = (key, facts) => setUploads(all => all.map(each => (each.key === key ? { ...each, ...facts } : each)))
  const control = (each, state) => {
    const found = controls.current.get(each.key)
    if (found) found.state = state
    if (state === 'drop') controls.current.delete(each.key) // the same file may be chosen again at once
    if (state === 'drop') setUploads(all => all.filter(other => other.key !== each.key))
  }
  const onFiles = async files => {
    const nothing = files.find(file => !file.size)
    if (nothing) say(t('emptyFile', nothing.name), 'bad')
    files = files.filter(file => file.size)
    if (!files.length) return
    let into = id
    try { if (!into) { into = await net.create(); if (!mounted.current) return; setId(into) } } catch (error) { return oops(error) }
    setTab('files')
    const rows = files.map(file => ({ reel: into, key: `${into}/${file.name}/${file.size}/${file.lastModified}`, name: file.name, size: file.size, have: 0, state: 'go', file, control: { state: 'go' } }))
    const fresh = rows.filter(row => !controls.current.has(row.key))
    for (const row of fresh) controls.current.set(row.key, row.control)
    setUploads(all => [...all.filter(each => !fresh.some(row => row.key === each.key)), ...fresh])
    for (const row of fresh) { // one after another: two at once share the same line
      if (row.control.state === 'leave') return
      try {
        const answer = await net.upload(into, row.file, row.control, facts => change(row.key, facts))
        if (answer) { look.current(); const number = answer.reel.sources.find(source => source.id === answer.source).number; change(row.key, { state: 'done', have: row.size, why: t(answer.new ? 'taken' : 'known', number) }) }
      } catch (error) { change(row.key, { state: 'failed', why: error.code === 'damaged' ? t('damaged') : t(`refused.${['no_space', 'bad_file', 'not_opened', 'unreadable', 'slow', 'server'].includes(error.code) ? error.code : 'other'}`) }) }
      if (controls.current.get(row.key) === row.control) controls.current.delete(row.key)
    }
  }

  const open = Boolean(reel?.clips.length) && !offline && !agentBusy && !BUSY.includes(phase), editable = open && !saving
  const title = reel ? reel.title || t('reel', reel.id) : t('studio')
  const studio = { t, lang, reel, work, phase, net, clock, video: video?.address.startsWith(`${id}/`) ? video : null, loading, fontReady: Boolean(fonts) && fontReady === fonts, editable, offline, agentBusy, saving, tell, telling: line.sending }
  const turn = value => { setMode(value); ctx.storage.set('mode', value); setTab('edit') }
  const turnTo = value => { setTab(value); if (value === 'brief' || value === 'files') clock.play(false); if (body.current) body.current.scrollTop = 0 }

  // --- states
  const [tone, state, alive] = status(t, { reel, work, phase, offline, trouble, agentBusy, list })
  const versions = reel ? t('versions', reel.rev, reel.video ? reel.video.rev : t('noVideo')) : ''
  const note = reel ? noteOf({ t, lang, reel, work, phase, offline, make, install, saving: saving || agentBusy, retry: () => { stamp.current = ''; look.current() }, ask: text => mark(clock.frame, text, true) }) : null
  const manual = mode === 'manual' && tab === 'edit'
  let content
  if (trouble === 'enable' || (!reel && offline)) content = <Trouble t={t} text={t(trouble === 'enable' ? 'enable' : 'offlineNote')} head={t('offline')} act={{ label: t('again'), run: () => look.current() }} />
  else if (trouble === 'not_found') content = <Trouble t={t} text={t('goneText')} head={t('errors.not_found')} act={{ label: t('toOthers'), run: () => setId(null) }} />
  else if (trouble && !reel) content = <Trouble t={t} head={errorOf(t, trouble)} text={t({ unknown_schema: 'newerText', server: 'serverNote' }[trouble] ?? 'brokenText')} act={{ label: t('again'), run: () => look.current() }} />
  else if (!id && !list) content = <p className="hint">{t('loading')}</p>
  else if (!id || (reel && phase === 'empty' && tab !== 'files')) content = <div className="empty"><h2>{t('emptyTitle')}</h2><p>{t('emptyText')}</p><Drop t={t} onFiles={onFiles} first /><p className="small">{t('emptyPrivacy')}</p></div>
  else if (!reel) content = <p className="hint">{t('loading')}</p>
  else if (!reel.sources.length && phase === 'error' && tab === 'edit') content = <div className="wrap">{note}<Drop t={t} onFiles={onFiles} first /><p className="hint">{t(work.kind === 'fetch' ? 'linkNext' : 'noLibrariesNext')}</p></div>
  else if (tab === 'text') content = <TextTab studio={studio} edit={edit} word={word} setWord={setWord} onCut={cut => { turn('manual'); select(cut); clock.seek(find(reel, cut).start) }} />
  else if (tab === 'brief') content = <BriefTab studio={studio} edit={edit} />
  else if (tab === 'files') content = <FilesTab studio={studio} uploads={uploads.filter(each => each.reel === reel.id)} control={control} onFiles={onFiles} install={install} closeLost={closeLost} />
  else if (mode === 'manual') content = <Manual studio={studio} note={note} selected={selected} select={select} zoom={zoom} setZoom={setZoom} edit={edit} mark={mark} dirty={saved === reel.rev || staleBy(reel) === 'edits'} goText={clip => { const word = clip.words.find(each => each.text.trim()), key = `${clip.clip}/${word.id}`; setTab('text'); setWord(key); clock.seek(word.start); requestAnimationFrame(() => box.current?.querySelector(`[data-word="${key}"]`)?.scrollIntoView({ block: 'center' })) }} />
  else content = <Auto studio={studio} note={note} toBrief={() => turnTo('brief')} onPick={shot => { select(shot.id); mark(shot.start, `${nameOf(t, find(reel, shot.id))}: `) }} />

  const working = phase === 'fetch' || phase === 'transcribe' || phase === 'work'
  // An undo takes back what was done to the reel and passes the marks by: under the points it would
  // be pressed to take back a mark, and the last cut would go. They have "Open again".
  const foot = !reel || phase === 'empty' ? null
    : working || phase === 'setup' || phase === 'render' ? <button className="btn grow" disabled={offline || saving} onClick={() => act(() => net.stop(reel.id, work?.launch))}>{t(phase === 'render' ? 'cancel' : 'stop')}</button>
      : !reel.clips.length ? null : <>{tab !== 'brief' && <button className="btn" data-act="undo" disabled={!(beingSaved ? open : editable && reel.can_undo)} onClick={undo}>{t(phase === 'final' ? 'undoEdit' : 'undo')}</button>}
        {phase === 'final' ? <button className="btn pri" data-act="download" disabled={offline || Boolean(saved?.percent != null)} onClick={download}>{saved?.percent != null ? t('downloading', saved.percent) : t('download')}</button>
          : !reel.video ? <button className="btn pri" data-act="draft" disabled={!editable} onClick={() => make('draft')}>{t('makeDraft')}</button>
            : <button className="btn pri" data-act="final" disabled={!editable} onClick={() => make('final')}>{t('makeFinal')}</button>}</>
  const tabs = [['edit', t(mode === 'auto' ? 'tabEdit' : 'tabTracks')], ['text', t('tabText')], ['brief', t('tabBrief'), reel?.brief.tasks.length ? scoreOf(reel.brief.tasks).join('/') : ''], ['files', t('tabFiles'), reel ? String(reel.sources.length) : '']]
  const arrows = event => { const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key]; if (!step) return; event.preventDefault(); const at = tabs.findIndex(each => each[0] === tab), next = tabs[(at + step + tabs.length) % tabs.length][0]; turnTo(next); event.currentTarget.querySelector(`[data-tab="${next}"]`)?.focus() }
  const close = () => { setMenu(false); opener.current?.focus() }
  const walk = event => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key]
    if (event.key === 'Tab') setMenu(false)
    if (!step) return
    event.preventDefault()
    const rows = [...event.currentTarget.children]
    rows[(rows.indexOf(document.activeElement) + step + rows.length) % rows.length].focus()
  }
  const escape = event => { if (event.key === 'Escape') { if (menu) return close(); select(null); setWord('') } }

  return <section className="reel-studio" lang={lang} data-cyrillic={lang === 'ru' || /[а-яё]/i.test(title + (reel?.brief.text ?? '')) || undefined} data-touch={touch || undefined} data-phase={phase} aria-label={t('studio')} ref={box} onKeyDown={escape}><div className="studio">
    <header className="st-head"><button className="st-title" onClick={() => { setMenu(!menu); net.reels().then(setList, () => {}) }} disabled={!list?.length && !reel} aria-expanded={Boolean(menu && list)} ref={opener} aria-haspopup="menu" aria-label={reel ? t('otherReels', title) : title}><b>{title}</b>{reel && <Icon name="down" />}</button>
      {reel && <div className="seg" role="group" aria-label={t('who')}>{['auto', 'manual'].map(value => <button key={value} data-mode={value} onClick={() => turn(value)} aria-pressed={mode === value}>{t(value)}</button>)}</div>}</header>
    {(reel || offline) && <div className="st-status" style={{ '--c': tone }} data-live={alive || undefined}><span className="dot" /><span role="status">{state}</span><span className="mono">{versions}</span></div>}
    {reel && <nav className="tabs" role="tablist" onKeyDown={arrows}>{tabs.map(([name, label, count]) => <button key={name} role="tab" data-tab={name} aria-selected={tab === name} tabIndex={tab === name ? 0 : -1} onClick={() => turnTo(name)}>{label}{count && <span className="n">{count}</span>}</button>)}</nav>}
    {message && <div className="say" role="alert" data-tone={message.tone}><span>{message.text}</span>{message.act && <button className="link" onClick={() => { message.act.run(); setMessage(null) }}>{message.act.label}</button>}<button className="play" onClick={() => setMessage(null)} aria-label={t('close')}><Icon name="x" /></button></div>}
    {reel?.lost?.length > 0 && reel.sources.length > 0 && tab === 'edit' && <div className="say" role="status" data-tone="bad" data-lost=""><span>{t('linksLost', reel.lost.length)}</span><button className="link" onClick={() => turnTo('files')}>{t('show')}</button></div>}
    {[['video', setAttempt], ['fonts', setFontTry]].map(([what, retry]) => reel && failed[what] && <div className="say" role="alert" data-tone="bad" data-failed={what} key={what}><span>{t(`${what}Failed`)}</span><button className="link" onClick={() => retry(count => count + 1)}>{t('again')}</button></div>)}
    <div className="st-body" ref={body} data-tab={tab}>{content}</div>
    {reel?.clips.length > 0 && !working && phase !== 'setup' && !manual && (tab === 'edit' || tab === 'text') && <div className="trans"><Transport studio={studio} /><Strip studio={studio} /></div>}
    {reel && phase !== 'empty' && <Line t={t} line={line} onText={text => lines.set(id, { text })} onSend={sendLine} onChat={openChat} offline={offline} touch={touch} focus={pointed} />}
    {foot && <footer className="st-foot">{foot}</footer>}
    {menu && list && <><div className="veil" onClick={close} /><div className="menu" role="menu" ref={into => { if (into && !into.contains(document.activeElement)) (into.querySelector('[aria-current]') ?? into.firstChild)?.focus() }} onKeyDown={walk}>{list.map(each => <button role="menuitem" key={each.id} aria-current={each.id === id || undefined} onClick={() => { setId(each.id); close() }}><span className="cut">{each.title || t('reel', each.id)}</span><span className="mono">{t(`phases.${each.phase}`)}</span></button>)}</div></>}
  </div></section>
}

const errorOf = (t, code) => { const own = t(`errors.${code}`); return own === `errors.${code}` ? t('error') : own }
// A download by a link has its own words: its codes are about disks and addresses.
const reasonOf = (t, work) => (work.kind === 'fetch' ? linkSaid(t, work.code) : '')
const headOf = (t, work) => (work.kind === 'fetch' ? t('linkFailed') : errorOf(t, work.code))

function status(t, { reel, work, phase, offline, trouble, agentBusy, list }) {
  const blue = 'var(--portal-text-brand)', green = 'var(--portal-status-online)', amber = 'var(--portal-status-attention)', red = 'var(--portal-text-danger)', grey = 'var(--portal-text-quaternary)'
  if (offline) return [grey, t('offline')]
  if (trouble) return [red, errorOf(t, trouble)]
  if (!reel) return [grey, list ? t('empty') : t('loading')]
  if (phase === 'render') return [blue, t(work.kind === 'final' ? 'renderFinal' : 'renderDraft'), true]
  if (phase === 'setup' || phase === 'fetch' || phase === 'transcribe' || phase === 'work') return [blue, t(phase), true]
  if (agentBusy) return [blue, t('thinking'), true]
  if (phase === 'empty') return [grey, t('noFiles')]
  if (phase === 'waiting') return [grey, t(reel.clips.length ? 'assembled' : 'waiting')]
  return [{ draft: green, final: green, stale: amber, error: red }[phase] ?? grey, t(staleBy(reel) === 'font' ? 'newFont' : phase)]
}

// The message about the state, above everything else in "Auto" and "By hand".
function noteOf({ t, lang, reel, work, phase, offline, make, install, saving, retry, ask }) {
  if (offline) return <div className="note" role="alert"><b>{t('offline')}</b><span className="dim">{t('offlineNote')}</span><div className="row"><button className="btn sm" onClick={retry}>{t('reconnect')}</button></div></div>
  if (phase === 'render') return <div className="note" role="status"><b>{t(work.kind === 'final' ? 'renderFinal' : 'renderDraft')}: {t('percent', work.percent ?? 0)}</b><Bar value={work.percent ?? 0} /><span className="dim">{t('renderNote')}</span></div>
  if (phase === 'final') return <div className="note" role="status"><b>{t('final')}</b><span className="mono">{t('finalSize', t('seconds', Math.round(reel.length / 30)), t('mb', megabytes(reel.final.size, lang)))}</span><span className="dim">{t('finalNote')}</span></div>
  if (phase === 'error') return <div className="note" data-tone="bad" role="alert"><b>{headOf(t, work)}</b>{work.kind === 'setup' && <span>{t('refused.no_libraries')}</span>}{work.code === 'little_memory' ? <span>{t('littleMemory')}</span> : reasonOf(t, work) ? <span>{reasonOf(t, work)}</span> : work.error && <span className="why" lang="en">{work.error}</span>}<div className="row">{work.kind === 'setup' && <button className="btn sm" data-act="install" disabled={saving} onClick={install}>{t('install')}</button>}{['draft', 'final'].includes(work.kind) && <button className="btn sm" data-act="retry" disabled={saving} onClick={() => make(work.kind)}>{t('again')}</button>}<button className="link" onClick={() => ask(`${headOf(t, work)}. `)}>{t('askAgent')}</button></div></div>
  if (phase === 'stale') return <div className="note" role="status"><span>{t(staleBy(reel) === 'font' ? 'newFontNote' : 'staleNote')}</span><div className="row"><button className="btn sm" data-act="update" disabled={saving} onClick={() => make('draft')}>{t('update')}</button></div></div>
  if (phase === 'waiting' && reel.clips.length) return <div className="note" role="status"><span>{t('assembledText')}</span></div>
  return null
}

const Trouble = ({ head, text, act }) => <div className="empty" role="alert"><h2>{head}</h2><p>{text}</p><button className="btn" onClick={act.run}>{act.label}</button></div>
