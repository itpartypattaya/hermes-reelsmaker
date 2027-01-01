import { useEffect, useRef, useSyncExternalStore } from 'react'
import { Icon } from './bits.jsx'

// What is written but not sent, by reel. It outlives the Studio: the page of the Studio gives its
// place to the chat and goes on as a panel beside it.
export const lines = {
  all: {}, heard: new Set(), mark: '',
  get: () => lines.all,
  listen: each => { lines.heard.add(each); return () => lines.heard.delete(each) },
  set(reel, text) { lines.all = { ...lines.all, [reel]: text }; for (const each of lines.heard) each() }
}
export const useLine = reel => useSyncExternalStore(lines.listen, lines.get)[reel] ?? ''

// A place of the reel stands first. The next one takes its place, and what was typed stays.
export function withMark(line, before, next) {
  before = before.trimEnd()
  return next + (before && line.startsWith(before) ? line.slice(before.length).trimStart() : line)
}

export function Line({ t, text, onText, onSend, onChat, off, touch, focus }) {
  const box = useRef(null)
  useEffect(() => { if (focus) { box.current.focus(); box.current.setSelectionRange(text.length, text.length) } }, [focus])
  const empty = !text.trim() || text.trim() === lines.mark.trim()
  const send = event => { event.preventDefault(); if (!empty && !off) onSend(text.trim()) }
  // On a phone Enter begins a new line, as in its messengers.
  const keys = event => { if (event.key === 'Enter' && !event.shiftKey && !touch && !event.nativeEvent.isComposing) send(event) }
  return <form className="ask" onSubmit={send}>
    <textarea ref={box} rows={1} value={text} onChange={event => onText(event.target.value)} onKeyDown={keys} placeholder={t('whatToFix')} aria-label={t('whatToFix')} />
    <button className="btn sq pri" data-act="send" disabled={empty || off} aria-label={t('send')} title={t('send')}><Icon name="send" /></button>
    <button className="btn" type="button" data-act="chat" disabled={off} onClick={onChat} title={t('openChat')} aria-label={t('openChat')}><Icon name="chat" /><span>{t('chat')}</span></button>
  </form>
}
