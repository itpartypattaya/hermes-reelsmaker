import { useEffect, useRef, useSyncExternalStore } from 'react'
import { Icon } from './bits.jsx'

const NEW = { text: '', mark: '', sending: false }

// By reel: what is written and not sent, the place that the Studio has put before it, and whether it
// is on its way. It outlives the Studio: the page gives its place to the chat and goes on as a panel
// beside it, and that one has to know that the words are being sent already.
export const lines = {
  all: {}, heard: new Set(),
  get: () => lines.all,
  listen: each => { lines.heard.add(each); return () => lines.heard.delete(each) },
  of: reel => lines.all[reel] ?? NEW,
  set(reel, facts) { lines.all = { ...lines.all, [reel]: { ...lines.of(reel), ...facts } }; for (const each of lines.heard) each() }
}
export const useLine = reel => useSyncExternalStore(lines.listen, lines.get)[reel] ?? NEW

// The next place takes the place of the last one, and what was typed stays.
export function withMark({ text, mark }, next) {
  const before = mark.trimEnd()
  return { text: next + (before && text.startsWith(before) ? text.slice(before.length).trimStart() : text), mark: next }
}

export function Line({ t, line: { text, mark, sending }, onText, onSend, onChat, offline, touch, focus }) {
  const box = useRef(null)
  useEffect(() => { if (focus) { box.current.focus(); box.current.setSelectionRange(text.length, text.length) } }, [focus])
  const empty = !text.trim() || text.trim() === mark.trim(), off = offline || sending
  const send = event => { event.preventDefault(); if (!empty && !off) onSend(text.trim()) }
  // On a phone Enter begins a new line, as in its messengers.
  const keys = event => { if (event.key === 'Enter' && !event.shiftKey && !touch && !event.nativeEvent.isComposing) send(event) }
  return <form className="ask" onSubmit={send}>
    <textarea ref={box} rows={1} value={text} readOnly={sending} onChange={event => onText(event.target.value)} onKeyDown={keys} placeholder={t('whatToFix')} aria-label={t('whatToFix')} />
    <button className="btn sq pri" data-act="send" disabled={empty || off} aria-label={t(sending ? 'sending' : 'send')} title={t(sending ? 'sending' : 'send')}><Icon name={sending ? 'spin' : 'send'} className={sending ? 'spin' : ''} /></button>
    <button className="btn" type="button" data-act="chat" disabled={off} onClick={onChat} title={t('openChat')} aria-label={t('openChat')}><Icon name="chat" /><span>{t('chat')}</span></button>
  </form>
}
