import { usePluginI18n } from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'
import { ID } from './studio.jsx'

const facts = result => { try { return (typeof result === 'string' ? JSON.parse(result) : result) ?? {} } catch { return {} } }

// The video of a reel in the chat, with the way into the Studio.
export function Card({ file, result, fallback, open }) {
  const t = usePluginI18n(ID), [src, setSrc] = useState(null)
  useEffect(() => { let live = true; file.resolveUrl().then(url => live && setSrc(url), () => live && setSrc('')); return () => { live = false } }, [file.path])
  const { project, rev, work } = facts(result)
  if (file.kind !== 'video' || src === '' || !project) return fallback
  return <div className="reel-studio reel-card"><div className="rcard">{src ? <video src={src} controls playsInline preload="metadata" /> : <div className="ghost" />}
    <div className="rc-b"><b>{t(work?.kind === 'final' ? 'final' : 'draftReel')}</b>{(work?.rev ?? rev) != null && <span className="mono">{t('version', work?.rev ?? rev)}</span>}<div className="rc-a"><button className="btn pri" onClick={() => open(project)}>{t('open')}</button></div></div></div></div>
}
