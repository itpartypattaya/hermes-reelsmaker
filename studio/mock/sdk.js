// A stand-in for the plugin SDK of Hermes: only what the Studio touches, as in Hermes 1.1.2.
import { React } from '/vendor.js'

export const PALETTE_AREA = 'palette', ROUTES_AREA = 'routes', SIDEBAR_NAV_AREA = 'nav', TOOL_MEDIA_RENDERER_AREA = 'transcript.toolMedia'

const atom = value => {
  const heard = new Set()
  return { get: () => value, set(next) { value = next; for (const each of heard) each(value) }, listen(each) { heard.add(each); return () => heard.delete(each) } }
}
export const useValue = store => React.useSyncExternalStore(store.listen, store.get)
export const lang = atom(new URLSearchParams(location.search).get('lang') ?? 'ru')
export const busy = atom(false)

let bundles = {}
export const register = given => { bundles = given }
export const translate = (key, ...args) => {
  for (const name of [lang.get(), 'en']) {
    const found = key.split('.').reduce((at, part) => at?.[part], bundles[name])
    if (typeof found === 'function') return found(...args)
    if (typeof found === 'string') return found
  }
  return key
}
export const usePluginI18n = () => { useValue(lang); return React.useCallback(translate, [lang.get()]) }
export const useI18n = () => ({ locale: useValue(lang) })

const box = () => document.getElementById('composer')
const seen = () => box()?.offsetParent != null
export const composer = {
  getDraft: async () => (seen() ? box().value || null : null),
  setDraft: async (_, text) => { if (!seen()) return false; box().value = text; return true },
  // the ends are cut, as in Hermes
  insertText: async (_, text, { mode } = {}) => { if (!seen()) return false; text = text.trim(); box().value = mode === 'prefix' ? text + box().value : box().value + text; return true },
  focus: () => box().focus()
}
export const host = { state: { busy }, composer, openWorkspace: (id, options) => globalThis.openStudio(options.render) }
