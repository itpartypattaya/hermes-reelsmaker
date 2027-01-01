import { Fragment, useMemo, useRef, useState } from 'react'
import { FinishAll, Gap, Score, Task } from './auto.jsx'
import { Bar, cardOf, Icon, linkSaid, megabytes, nameOf } from './bits.jsx'
import { allWords, clock as clockText, find, heard, isClosed, placesOf, plan, short, tenths, written } from './model.js'
import { Player, useClock, useStill } from './player.jsx'

// The word as it will stand on the screen. What is said does not change.
function Fix({ t, word, editable, save }) {
  const [text, setText] = useState(word.text), next = text.trim()
  return <form className="fix" onSubmit={event => { event.preventDefault(); if (editable && next && next !== word.text) save(next) }}>
    <input value={text} maxLength={120} disabled={!editable} onChange={event => setText(event.target.value)} aria-label={t('onScreen')} />
    <button className="btn sm pri" data-act="saveWord" disabled={!editable || !next || next === word.text}>{t('save')}</button></form>
}

export function Read({ studio, side, word, setWord, cuts = true, onCut, edit }) {
  const { t, reel, clock, lang, editable } = studio
  const now = useClock(clock, at => { for (const clip of reel.clips) for (const each of clip.words) if (at.frame >= each.start && at.frame < each.end) return `${clip.clip}/${each.id}`; return '' })
  const card = cardOf(reel), { video } = studio, spans = useMemo(() => (video ? plan(reel.clips, video.pieces) : []), [reel.clips, video])
  return <div className="read">{reel.clips.map(clip => {
    const gone = at => (cuts ? reel.cuts.filter(each => each.at === at && !each.clip) : []).map(each => <button className="gone" key={each.id} onClick={() => onCut?.(each.id)}>{each.text || t('cutPiece', tenths(each.n, lang))}</button>)
    const over = reel.scenes.filter(scene => !scene.fixed && scene.start >= clip.at && scene.start < clip.at + clip.n)
    const shown = written(clip.words), name = t('clip', reel.clips.indexOf(clip) + 1)
    const picked = word && clip.words.find(each => `${clip.clip}/${each.id}` === word)
    return <div className="par" key={clip.clip}><span className="mono">{clockText(clip.at)}</span><div className="txt">
      {clip.at === 0 && gone(0)}
      {over.map(scene => <div className="onscr" key={scene.id}>{nameOf(t, find(reel, scene.id))}: <b>{scene.text.replace(/\n/g, ' ')}</b></div>)}
      {!clip.words.length && <span className="dim silent">{name}, {t('noWords')}</span>}
      <span>{shown.map((each, i) => {
        if (each.hidden) return <Fragment key={each.hidden[0]}>{i > 0 && ' '}<span className="dim silent" data-hidden="">{shown.length < 2 && `${name}, `}{t('hiddenHere')}{edit && <> <button className="link" data-act="showAgain" disabled={!editable} onClick={() => edit({ op: 'caption', clip: clip.clip, words: each.hidden, text: null })}>{t('showAgain')}</button></>}</span></Fragment>
        const key = `${clip.clip}/${each.id}`
        return <Fragment key={key}>{i > 0 && !each.glue && ' '}<span className="w" role="button" tabIndex={side ? -1 : 0} data-word={key} data-on={now === key || undefined} data-doubt={each.doubt} data-sel={word === key || undefined}
          onClick={() => { clock.seek(each.start); setWord?.(word === key ? '' : key) }} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); clock.seek(each.start); setWord?.(word === key ? '' : key) } }}>{each.text}</span></Fragment>
      })}</span>
      {gone(clip.at + clip.n)}</div>
      {picked && !side && <div className="pop"><b>«{picked.text}»</b>{picked.heard && <span className="dim">{t('heardAs', picked.heard)}</span>}{picked.other ? <span className="dim">{t('otherwise', picked.other)}</span> : picked.doubt && !picked.maybe && <span className="dim">{t('unsure')}</span>}{picked.maybe && <span>{t('maybeName', picked.maybe, placesOf(reel, picked.maybe))}</span>}
        {edit && <Fix t={t} word={picked} editable={editable} save={text => edit({ op: 'caption', clip: clip.clip, words: picked.words ?? [picked.id], text })} key={`${word}/${picked.text}`} />}<div className="row">
        <button className="btn sm" data-act="listen" disabled={!heard(spans, picked)} title={heard(spans, picked) ? undefined : t('listenLater')} onClick={() => { clock.seek(Math.max(0, picked.start - 15)); clock.play(true) }}><Icon name="play" />{t('listen')}</button>{edit && <button className="btn sm" data-act="hideWord" disabled={!editable} onClick={() => edit({ op: 'caption', clip: clip.clip, words: picked.words ?? [picked.id], text: '' })}>{t('hideWord')}</button>}{picked.maybe && edit && [true, false].map(is => <button key={String(is)} className="btn sm" data-act={is ? 'isName' : 'isWord'} disabled={!editable} onClick={() => edit({ op: 'set', meant: { [picked.maybe]: is } })}>{t(is ? 'isName' : 'isWord', picked.maybe)}</button>)}{picked.other && edit && <button className="btn sm" data-act="takeOther" disabled={!editable} onClick={() => edit({ op: 'caption', clip: clip.clip, words: picked.other.words, text: picked.other.other })}>{t('takeOther')}</button>}{picked.heard && edit && <button className="btn sm" data-act="asHeard" disabled={!editable} onClick={() => edit({ op: 'caption', clip: clip.clip, words: picked.words, text: null })}>{t('asHeard')}</button>}</div></div>}</div>
  })}{card && <div className="par"><span className="mono">{clockText(card.start)}</span><div className="txt"><div className="onscr">{t('card')}: <b>{card.text.replace(/\n/g, ' ')}</b></div></div></div>}</div>
}

export function TextTab(props) {
  const { studio, word, setWord } = props, { t, reel, clock } = studio
  const [cuts, setCuts] = useState(true), box = useRef(null)
  const doubts = useMemo(() => allWords(reel).filter(each => each.doubt), [reel])
  if (!reel.clips.length) return <p className="hint">{t('textLater')}</p>
  const next = () => {
    const at = doubts.findIndex(each => `${each.clip}/${each.id}` === word), found = doubts[(at + 1) % doubts.length], key = `${found.clip}/${found.id}`
    setWord(key)
    clock.seek(found.start)
    box.current.querySelector(`[data-word="${key}"]`)?.scrollIntoView({ block: 'center' })
  }
  return <div className="wrap" ref={box}><div className="offstage"><Player {...studio} /></div><div className="note"><span><b>{t(reel.captions === false ? 'noCaptions' : studio.phase === 'final' ? 'readDone' : 'readFirst')}</b> {doubts.length ? t('doubts', doubts.length) : t('noDoubts')}</span><div className="row">
    {doubts.length > 0 && <button className="btn sm" onClick={next}>{t('nextDoubt')}</button>}{reel.cuts.length > 0 && <button className="link" onClick={() => setCuts(!cuts)}>{t(cuts ? 'hideCuts' : 'showCuts')}</button>}</div></div><Read {...props} cuts={cuts} /></div>
}

export function BriefTab({ studio, edit }) {
  const { t, reel } = studio, { text, tasks, gaps } = reel.brief
  if (!text) return <p className="hint">{t('noBrief')}</p>
  // the parts that no task speaks of are underlined in the person's own words
  // (an older plugin at a remote agent does not say where they stand)
  const pieces = (reel.brief.pieces ?? [[text, false]]).map(([words, missing], i) => (missing ? <mark key={i}>{words}</mark> : words))
  return <div className="wrap"><p className="quote">{pieces}</p>{tasks.length > 0 && <div className="sec"><h3>{t('points')}</h3><Score t={t} brief={reel.brief} /><FinishAll studio={studio} /></div>}<ul className="list">{gaps.map(gap => <Gap t={t} text={gap} key={gap} />)}{[...tasks].sort((a, b) => isClosed(a) - isClosed(b)).map(task => <Task studio={studio} task={task} edit={edit} key={task.id} />)}</ul></div>
}

export function Drop({ t, onFiles, children, first }) {
  const input = useRef(null), [over, setOver] = useState(false)
  const take = event => { event.preventDefault(); event.stopPropagation(); setOver(false); onFiles([...(event.dataTransfer?.files ?? [])]) }
  return <div className="dropz" data-over={over || undefined} onDragOver={event => { event.preventDefault(); event.stopPropagation(); setOver(true) }} onDragLeave={() => setOver(false)} onDrop={take}>
    <Icon name="up" /><span>{t(first ? 'dropFirst' : 'drop')}</span><button className="btn sm" onClick={() => input.current.click()}>{t('choose')}</button>{children}
    <input ref={input} type="file" multiple hidden accept="video/*,image/*,audio/*,.heic,.heif,.mkv,.mts,.m2ts" onChange={event => { onFiles([...event.target.files]); event.target.value = '' }} /></div>
}

function Thumb({ studio, source }) {
  const url = useStill(studio.net, studio.reel.id, source.kind === 'music' ? null : { src: source.id, frame: Math.floor((source.frames ?? 0) / 4) })
  return <span className="th">{url ? <img src={url} alt="" /> : <Icon name={{ photo: 'image', music: 'music' }[source.kind] ?? 'film'} />}</span>
}

export function Upload({ t, lang, each, control, install }) {
  const total = megabytes(each.size, lang), bad = ['broken', 'stumbled', 'failed'].includes(each.state)
  const text = each.state === 'failed' ? each.why : each.state === 'broken' ? t('broken') : each.state === 'stumbled' ? t('stumbled') : each.state === 'paused' ? t('paused') : each.state === 'libraries' ? t(install ? 'refused.no_libraries' : 'libraries') : each.state === 'read' ? t('reading') : each.state === 'check' ? t('checking') : each.state === 'done' ? each.why
    : t('uploading', megabytes(each.have, lang), total, each.left == null ? '' : t('minutes', each.left))
  const percent = Math.round((100 * each.have) / each.size)
  return <li className={bad ? 'bad' : ''} data-upload={each.state}><span className="mono" /><span className="th"><Icon name="up" /></span><span className="t name" title={each.name}>{short(each.name)}</span><span className="mono">{t('percent', percent)}</span>
    {each.state !== 'done' && each.state !== 'failed' && <Bar value={percent} />}<span className="why" role="status">{text}</span>
    <div className="acts">{each.state === 'libraries' && install && <button className="btn sm" data-act="install" onClick={install}>{t('install')}</button>}{each.state === 'paused' ? <button className="btn sm" onClick={() => control(each, 'go')}>{t('resume')}</button> : ['go', 'broken', 'stumbled'].includes(each.state) ? <button className="btn sm" onClick={() => control(each, 'pause')}>{t('pauseUpload')}</button> : null}
      {each.state !== 'check' && <button className="btn sm" onClick={() => control(each, 'drop')}>{t(each.state === 'done' || each.state === 'failed' ? 'close' : 'drop_it')}</button>}</div></li>
}

// A remote agent may still run an older plugin than this screen: it sends no names.
export function FilesTab({ studio, uploads, control, onFiles, install, closeLost }) {
  const { t, reel, lang } = studio
  return <div className="wrap"><Drop t={t} onFiles={onFiles}><span className="dim">{t('bigFiles')}</span></Drop><ul className="list files">{uploads.map(each => <Upload t={t} lang={lang} each={each} control={control} install={studio.phase === 'setup' ? null : install} key={each.key} />)}
    {(reel.lost ?? []).map(each => <li className="bad" data-lost={each.id} key={each.id}><span className="mono" /><span className="th"><Icon name="warn" /></span><span className="t name" title={each.name}>{short(each.name)}</span><span className="why">{t('linkFailed')}. {linkSaid(t, each.code)}</span><div className="acts"><button className="btn sm" disabled={studio.offline || Boolean(studio.saving)} onClick={() => closeLost(each.id)}>{t('close')}</button></div></li>)}
    {reel.sources.map(source => <li key={source.id}><span className="mono">{source.number}</span><Thumb studio={studio} source={source} /><span className="t name" title={(source.names ?? []).join(' / ') || undefined}>{(source.names ?? []).map(short).join(' / ') || t(source.kind)}</span><span className="mono">{[source.frames && t('seconds', tenths(source.frames, lang)), source.size != null && t('mb', megabytes(source.size, lang))].filter(Boolean).join(' · ')}</span>{(source.said || source.heard) && <span className="why">{source.said ? `«${source.said}»` : t(`heard.${source.heard}`)}</span>}</li>)}</ul>
    {reel.sources.length > 0 && <p className="hint">{t('numbers')}</p>}</div>
}

