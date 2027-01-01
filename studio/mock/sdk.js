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

// The chats of the page: one is on the screen, or none (null), '' is a new one. `given` is what each
// of them has got. One that is `deaf` is on the screen and not read yet: it says yes and takes nothing.
const wait = ms => new Promise(done => setTimeout(done, ms)), seen = atom('first')
export const chats = {
  given: [], opened: [], panels: 0, slow: 0, deaf: false, broken: false,
  get seen() { return seen.get() }, set seen(id) { seen.set(id) }
}
const shown = id => seen.get() != null && (id === 'new' ? seen.get() === '' : id == null || id === seen.get())
export const composer = {
  submit: (id, text) => {
    if (!shown(id) || !text.trim()) return false
    if (chats.deaf || document.documentElement.dataset.view !== 'panel') return true // the page covers it
    chats.given.push([seen.get(), text])
    if (!busy.get()) { busy.set(true); setTimeout(() => busy.set(false), 400) }
    return true
  },
  focus: id => { chats.focused = id }
}
const showChat = async id => { await wait(chats.slow); if (chats.broken) throw new Error("Timed out loading default's session history."); globalThis.leavePage(); if (seen.get() !== id) { seen.set(id); chats.deaf = false } }
export const host = {
  state: { busy, profile: atom('default'), gatewayProfile: atom('default'), focusedStoredSessionId: { get: () => seen.get() || null, listen: seen.listen } },
  composer,
  notify: said => { chats.notice = said.message },
  // as in Hermes: the agent is bound soon, what was said comes later, and the field listens after both
  openSession: async (id, options) => {
    chats.opened.push([id, options])
    const open = seen.get() === id
    await showChat(id)
    if (!open) { chats.deaf = true; chats.read = wait(600).then(() => { chats.deaf = false }) }
    if (options.expectHistory) await chats.read
  },
  newChat: () => showChat(''),
  openWorkspace: (id, options) => globalThis.openStudio(options.render)
}
