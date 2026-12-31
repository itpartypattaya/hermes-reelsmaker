import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import test from 'node:test'
import { STRINGS } from '../strings.js'

const paths = (value, at = '') => typeof value === 'object'
  ? Object.keys(value).flatMap(key => paths(value[key], at ? `${at}.${key}` : key))
  : [`${at}${typeof value === 'function' ? '()' : ''}`]

test('both languages say the same things, with the same gaps to fill', () => {
  assert.deepEqual(paths(STRINGS.ru).sort(), paths(STRINGS.en).sort())
})

test('the list of reels has a word for every state the server knows', () => {
  const view = readFileSync(new URL('../../dashboard/view.py', import.meta.url), 'utf8')
  const phase = view.slice(view.indexOf('def _phase('), view.indexOf('def _work('))
  const known = [...phase.matchAll(/(?:return|else) "(\w+)"/g)].map(found => found[1]).concat('render', 'draft', 'broken')
  assert.ok(new Set(known).size > 8, known.join())
  for (const name of known) assert.ok(STRINGS.en.phases[name], name)
})

test('every phrase the screen asks for exists', () => {
  const folder = new URL('..', import.meta.url)
  const known = new Set(paths(STRINGS.en).map(path => path.replace('()', '')))
  const asked = new Set()
  for (const name of readdirSync(folder)) {
    if (!name.endsWith('.jsx')) continue
    for (const found of readFileSync(new URL(name, folder), 'utf8').matchAll(/\bt\('([\w.]+)'/g)) asked.add(found[1])
  }
  assert.ok(asked.size > 50, 'the screen is read')
  assert.deepEqual([...asked].filter(key => !known.has(key)), [])
})

test('the question about the setup names everything that will be downloaded', () => {
  for (const [lang, sizes] of [['en', ['450 MB', '40 MB', '0.2 MB']], ['ru', ['450 МБ', '40 МБ', '0,2 МБ']]]) {
    const { setupLibraries, setupModel } = STRINGS[lang]
    for (const size of sizes) assert.ok(`${setupLibraries} ${setupModel}`.includes(size), `${lang}: ${size}`)
  }
})
