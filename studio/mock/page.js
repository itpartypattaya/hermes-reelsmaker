// Runs the shipped plugin the way Hermes does and keeps the handles for the checks in `mock`.
import plugin from '/desktop/plugin.js'
import { createRoot } from '/vendor.js'
import { busy, chats, lang, register, translate } from '/sdk.js'

const query = new URLSearchParams(location.search), root = document.documentElement
root.dataset.view = query.get('view') ?? 'panel'
root.dataset.theme = query.get('theme') ?? 'light' // of the file given with --tokens
root.classList.toggle('dark', query.get('theme') === 'dark')
if (query.get('shell') === 'classic') delete root.dataset.shell

const mock = { asked: [], items: [], broken: false, slow: 0, events: {}, leave: [], busy, lang, chats }
const rest = async (path, options = {}) => {
  mock.asked.push(`${options.method ?? 'GET'} ${path}`)
  // ?none=1: the first visit, before there is any reel
  if (query.get('none') && path === '/reels' && options.method !== 'POST' && !mock.created) return { reels: [] }
  if (path === '/reels' && options.method === 'POST') mock.created = true
  if (mock.broken) throw new Error('fetch failed')
  if (mock.fail?.(path)) throw new Error('500: Internal Server Error') // as Hermes says it
  const given = mock.give?.(path)
  if (given) return given
  const slow = mock.slow // how long this answer will be on its way
  const answer = await fetch(`/api/plugins/hermes-reelsmaker${path}`, { method: options.method ?? 'GET', headers: options.body ? { 'content-type': 'application/json' } : {}, body: options.body ? JSON.stringify(options.body) : undefined })
  const late = mock.late?.(path) || slow
  if (late) await new Promise(done => setTimeout(done, late))
  if (mock.lose?.(path)) throw new Error('fetch failed') // the answer is lost on its way back
  if (!answer.ok) throw new Error(`${answer.status}: ${await answer.text()}`)
  return answer.json()
}
const screen = createRoot(document.getElementById('studio')), cards = createRoot(document.getElementById('cards'))
// As in Hermes: the panel is a surface of its own, and a chat takes the place of the page.
let panel
globalThis.openStudio = render => {
  chats.panels++
  if (root.dataset.view === 'panel') { screen.render(render()); return () => screen.render(null) }
  const own = document.createElement('div')
  own.id = 'panel'
  document.getElementById('window').append(own)
  panel = createRoot(own)
  panel.render(render())
  return () => panel.render(null)
}
globalThis.leavePage = () => {
  if (root.dataset.view === 'panel') return
  screen.render(null)
  document.getElementById('studio').remove()
  root.dataset.view = 'panel'
}
const locale = new Set()
lang.listen(() => { for (const each of locale) each() })
const key = name => `hermes.plugin.hermes-reelsmaker.${name}`
const ctx = {
  rest,
  i18n: { register, t: translate, onLocaleChange: each => locale.add(each) },
  storage: { get: (name, other) => JSON.parse(localStorage.getItem(key(name)) ?? 'null') ?? other, set: (name, value) => localStorage.setItem(key(name), JSON.stringify(value)), remove: name => localStorage.removeItem(key(name)) },
  registerMany(list) { mock.items.push(...list); return () => { mock.items = mock.items.filter(each => !list.includes(each)) } },
  onEvent: (type, listener) => { mock.events[type] = listener },
  setTimeout: (act, ms) => { const timer = setTimeout(act, ms); return () => clearTimeout(timer) },
  onDispose: act => mock.leave.push(act)
}
globalThis.mock = Object.assign(mock, {
  item: area => mock.items.find(each => each.area === area),
  close: () => screen.render(null),
  card: props => cards.render(mock.item('transcript.toolMedia').data.render(props))
})
if (query.get('reel')) ctx.storage.set('reel', query.get('reel'))
if (query.get('none')) ctx.storage.remove('reel') // nor is one remembered from the last time
plugin.register(ctx)
if (query.get('open') !== '0') root.dataset.view === 'page' || root.dataset.view === 'phone' ? screen.render(mock.item('routes').render()) : mock.item('palette').data.run()
