// The script of reelsmaker/entrance.html without a browser: node entrance_page.js SCENE
// The server is played by `answers`; time runs fast. Prints what the person reads at the end.
const { readFileSync } = require('node:fs'), { join } = require('node:path')
const html = readFileSync(join(__dirname, '..', 'reelsmaker', 'entrance.html'), 'utf8')
const script = html.match(/<script>([\s\S]*)<\/script>/)[1].replace('PIECE_SIZE', '4194304')

class Element {
  constructor() { this.children = []; this.textContent = '' }
  append(...more) { this.children.push(...more) }
  prepend(...more) { this.children.unshift(...more) }
  remove() {}
}
const known = {}, id = name => (known[name] ??= new Element())
const document = { documentElement: {}, getElementById: id, querySelector: () => id('h1'), createElement: () => new Element(), addEventListener() {} }

let asked = 0
const taking = { upload: 'u-1', name: 'a.mov', size: 5, have: 5, state: 'taking', error: '' }
const scenes = {
  // the check of a large file takes longer than ten minutes, then the file is refused
  slow: () => ({ ...taking, state: asked < 900 ? 'taking' : 'bad' }),
  good: () => ({ ...taking, state: asked < 900 ? 'taking' : 'done' }),
  // the page shuts while the file is being checked
  shut: () => (asked > 3 ? null : taking),
  // the line is gone for good
  lost: () => { if (asked > 3) throw new TypeError('Failed to fetch'); return taking }
}
const [scene, how] = process.argv.slice(2)
const reply = (status, value) => ({ ok: status < 400, status, json: async () => value })
let sent = how === 'reloaded'
async function fetch(url) {
  if (url.endsWith('begin')) { sent = true; return reply(200, { upload: 'u-1', have: 5 }) }
  if (url.endsWith('end')) return reply(200, {})
  if (!sent) return reply(200, [])
  asked++
  const file = scenes[scene]()
  return file ? reply(200, [file]) : reply(404, {})
}
const quick = done => setImmediate(done)
const page = new Function('document', 'location', 'navigator', 'fetch', 'setTimeout', script)
page(document, { pathname: '/key/' }, { language: 'en' }, fetch, quick)
const settled = async () => { for (let i = 0; i < 20000; i++) await new Promise(quick) }
settled().then(async () => {
  if (how !== 'reloaded') {
    id('files').files = [new File(['12345'], 'a.mov')]
    id('files').onchange()
    await settled()
  }
  console.log(JSON.stringify({ total: id('total').textContent, file: id('list').children[0].children[2].textContent, asked }))
})
