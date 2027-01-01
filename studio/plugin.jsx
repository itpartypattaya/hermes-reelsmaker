// Reel Studio: the screen of hermes-reelsmaker in Hermes Desktop and in the Webapp. The sources are
// in `studio/`; `desktop/plugin.js` is built from them by `tools/build_studio.py`.
import { host, PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA, TOOL_MEDIA_RENDERER_AREA } from '@hermes/plugin-sdk'
import { Card } from './card.jsx'
import { connect } from './net.js'
import { STRINGS } from './strings.js'
import styles from './studio.css' with { type: 'text' }
import { ID, show, Studio } from './studio.jsx'

const PATH = '/reel-studio'

export default {
  id: ID,
  name: 'Reel Studio',
  register(ctx) {
    ctx.i18n.register(STRINGS)
    const sheet = document.createElement('style')
    sheet.textContent = styles
    document.head.append(sheet)
    ctx.onDispose(() => sheet.remove())

    const net = connect(ctx), heard = new Set()
    const news = listener => { heard.add(listener); return () => heard.delete(listener) }
    ctx.onEvent(`plugin.${ID}.changed`, event => { for (const listener of heard) listener(event?.payload) })

    const render = () => <Studio ctx={ctx} net={net} news={news} />
    // A chat takes the place of the page, so the Studio goes on beside it.
    const page = () => <Studio ctx={ctx} net={net} news={news} aside={openReel} />
    let closePanel
    const openPanel = () => { closePanel = host.openWorkspace(ID, { surface: 'tool-panel', title: ctx.i18n.t('studio'), minWidth: '22rem', render }) }
    // Hermes leaves the panel open when the plugin is reloaded or switched off, still with the old code in it
    ctx.onDispose(() => closePanel?.())
    const openReel = reel => { show(reel); openPanel() }
    ctx.registerMany([
      { id: 'page', area: ROUTES_AREA, data: { path: PATH }, render: page },
      { id: 'card', area: TOOL_MEDIA_RENDERER_AREA, data: { tools: ['reelsmaker_open', 'reelsmaker_make'], render: props => <Card {...props} open={openReel} /> } }
    ])
    // the words of the menu are given once, so in another language they are given again
    const words = () => {
      const label = ctx.i18n.t('studio')
      return ctx.registerMany([
        { id: 'nav', area: SIDEBAR_NAV_AREA, data: { path: PATH, label, codicon: 'device-camera-video' } },
        { id: 'open', area: PALETTE_AREA, data: { id: `${ID}.open`, label, keywords: ['reel', 'studio', 'video', 'студия', 'ролик', 'монтаж'], run: openPanel } }
      ])
    }
    let remove = words()
    ctx.i18n.onLocaleChange(() => { remove(); remove = words() })
  }
}
