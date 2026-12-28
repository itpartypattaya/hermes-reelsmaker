// The one place where the screen meets the graphics of the reel. The final render draws them with
// `stage/stage.ts`; until it is in the repository, this stand-in draws the same description.
// Then the whole file becomes:
//   export { createStage, loadFont } from '../stage/stage.ts'
const FPS = 30

const element = (parent, css, text) => {
  const made = document.createElement('div')
  Object.assign(made.style, css)
  if (text !== undefined) made.textContent = text
  parent.append(made)
  return made
}

export function createStage(host, { font, brand, captions, hook, end }) {
  host.textContent = ''
  const root = element(host, { position: 'absolute', left: 0, top: 0, width: '1080px', height: '1920px', overflow: 'hidden', fontFamily: `${font}, system-ui, sans-serif`, textAlign: 'center' })
  const plate = { display: 'inline-block', background: brand.accent, color: brand.textOnAccent, fontWeight: 700, lineHeight: 1.15, padding: '6px 22px', whiteSpace: 'pre-wrap' }
  const line = (top, size) => element(element(root, { position: 'absolute', left: '60px', right: '60px', top: `${top}px` }), { ...plate, fontSize: `${size}px` }, '')
  const title = line(200, 92), said = line(1320, 60)
  const card = element(root, { position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', background: brand.primary, color: brand.textOnPrimary, fontWeight: 800, fontSize: '130px', whiteSpace: 'pre-line' }, end?.lines.join('\n') ?? '')
  const words = captions?.words ?? []
  const show = (made, text) => { made.style.display = text ? 'inline-block' : 'none'; if (made.textContent !== text) made.textContent = text }
  return {
    root,
    seek(frame) {
      const on = part => Boolean(part && frame >= part.from && frame < part.to)
      card.style.display = on(end) ? 'grid' : 'none'
      show(title, on(hook) ? hook.lines.join('\n') : '')
      const now = words.findIndex(word => frame / FPS >= word.start && frame / FPS < word.end)
      const first = now - (now % 3)
      show(said, now < 0 || on(end) ? '' : words.slice(first, first + 3).filter(word => word.seg === words[now].seg).map(word => word.text).join(' '))
    }
  }
}

export async function loadFont(family, base64) {
  if (!base64) return
  const face = new FontFace(family, Uint8Array.from(atob(base64), char => char.charCodeAt(0)), { weight: '100 900' })
  document.fonts.add(await face.load())
}
