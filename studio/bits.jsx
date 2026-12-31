import { clock, hasCard } from './model.js'

const P = {
  play: <path d="M7 4.8v14.4L19 12z" fill="currentColor" stroke="none" />, pause: <path d="M8 5v14M16 5v14" strokeWidth="3" />,
  down: <path d="m6 9 6 6 6-6" />, right: <path d="m9 6 6 6-6 6" />, left: <path d="m15 6-6 6 6 6" />,
  ok: <><circle cx="12" cy="12" r="9" /><path d="m8 12.3 2.7 2.7L16 9.5" /></>, warn: <><path d="M12 4 2.8 19.5h18.4z" /><path d="M12 10v4.5M12 17v.1" /></>,
  eye: <><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z" /><circle cx="12" cy="12" r="2.8" /></>, wait: <circle cx="12" cy="12" r="9" />, spin: <path d="M12 3a9 9 0 1 0 9 9" />,
  film: <><rect x="3" y="4.5" width="18" height="15" rx="1.5" /><path d="M7.5 4.5v15M16.5 4.5v15M3 9.5h4.5M3 14.5h4.5M16.5 9.5H21M16.5 14.5H21" /></>, layers: <><path d="m12 4 9 4.6-9 4.6-9-4.6z" /><path d="m3 13.4 9 4.6 9-4.6" /></>,
  image: <><rect x="3" y="4.5" width="18" height="15" rx="1.5" /><circle cx="9" cy="10" r="1.7" /><path d="m4 18 5.5-5 3.5 3 3-2.6 4.5 4" /></>, text: <path d="M5 7V5h14v2M12 5v14M9 19h6" />,
  voice: <path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3" />, music: <><circle cx="7" cy="17.5" r="2.7" /><circle cx="17" cy="15.5" r="2.7" /><path d="M9.7 17.5V6l10-2v11.5" /></>,
  plus: <path d="M12 5v14M5 12h14" />, minus: <path d="M5 12h14" />, up: <path d="M12 16V4.5M7.5 9 12 4.5 16.5 9M4 16v3.5h16V16" />, x: <path d="m6 6 12 12M18 6 6 18" />
}
export const Icon = ({ name, className = '' }) => <svg className={`i ${className}`} viewBox="0 0 24 24" aria-hidden="true">{P[name]}</svg>
export const Bar = ({ value }) => <div className="bar" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value)}><i style={{ width: `${value}%` }} /></div>
export const megabytes = (size, lang) => (size < 1e7 ? Math.max(0.1, Math.round(size / 1e5) / 10) : Math.round(size / 1e6)).toLocaleString(lang)

// A word may be said in English by the core ("retake") or by the person's agent in any language.
export const said = (t, group, word) => { const own = t(`${group}.${word}`); return own === `${group}.${word}` ? word : own }

export function nameOf(t, item) {
  if (!item) return ''
  if (item.type === 'clip') return t('clip', item.number)
  if (item.type === 'insert') return t('insert', item.number)
  if (item.type === 'music') return t('music')
  if (item.type === 'scene') { const own = t(`scenes.${item.scene}`); return own.startsWith('scenes.') ? t('scene') : own }
  return ''
}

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
    if ('highlight' in fields) return t(fields.highlight === false ? 'markOff' : 'markOn')
    if ('brand' in fields || 'layout' in fields) return t('brandChanged')
    const text = t(`did.${change.op}`, change.op === 'undo' ? change.to : change.said ?? '')
    return text.startsWith('did.') ? change.op : text
  })
  const once = [...new Set(lines)]
  return once.length > 3 ? `${once.slice(0, 3).join('. ')}…` : once.join('. ')
}

// What the checks have found, in the person's language; the words of the core are for the agent.
export const findingOf = (t, found) => {
  const text = t(`found.${found.code}`, found.what)
  return text.startsWith('found.') ? found.text : text
}

export const notesOf = (t, notes) => [...new Set(notes.map(note => {
  const text = t(`notes.${note.code}`, /“(.*)”/.exec(note.text)?.[1] ?? '')
  return text.startsWith('notes.') ? '' : text
}).filter(Boolean))].join(' ')

export const cardOf = reel => (hasCard(reel) ? reel.scenes.find(scene => scene.fixed === 'end') : null)
