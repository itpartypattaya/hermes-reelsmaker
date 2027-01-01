// What the person writes in the Studio becomes a message in a chat of Hermes: the agent answers
// there, and the Studio has no second chat with a history of its own.
import { wait } from './net.js'

const OPENS = 30000 // ms for a chat to be read and bound to its agent: one on a server may be asleep
const SETTLE = 300 // ms from there until its field listens

// Put this chat on the screen, or a new one when there is none, and give its address. Throws when
// the chat does not open: what was written belongs to it, so it goes to no other one.
export async function bring(host, chat, settle = SETTLE) {
  const profile = host.state.profile?.get()
  if (chat) {
    // An agent that is named shows the chats of all of them in the list, so only another one is.
    const owner = profile && profile !== host.state.gatewayProfile?.get() ? { profile } : {}
    // Its field listens when what was said there is on the screen and the agent is bound to it. They
    // come in any order, and Hermes waits for one of them at a time. Of a chat that is open already
    // nothing is opened again.
    for (const expectHistory of [true, false]) await host.openSession(chat, { ...owner, intent: 'stack', awaitHydration: true, expectHistory, hydrationTimeoutMs: OPENS })
  } else await Promise.race([host.newChat(profile), wait(OPENS).then(() => { throw new Error('no new chat') })])
  await wait(settle)
  return chat || 'new'
}

// 'sent', 'failed', or 'unsure': Hermes says "yes" for a field that is on the screen and does not
// listen yet, so the agent has to be seen at work. It is never sent again by itself. Behind the
// `page` of the Studio an empty new chat says yes as well: there the chat is always opened first.
export async function send(host, chat, text, { page = false, settle = SETTLE, tries = 25, pause = 200 } = {}) {
  let stop = () => {}
  try {
    const { busy } = host.state, given = at => host.composer.submit(at, text)
    let begun = false
    const watch = () => { stop(); begun = busy.get(); stop = busy.listen(now => { begun ||= now }) } // the words wait for an agent at work, or go in at once
    watch()
    if (chat || page || !given('new')) { // an empty new chat beside the Studio is taken as it is
      const at = await bring(host, chat, settle)
      watch()
      for (let left = tries; !given(at); left--) {
        if (left <= 0) return 'failed'
        await wait(pause)
      }
    }
    for (let left = tries; !begun && left > 0; left--) await wait(pause)
    return begun ? 'sent' : 'unsure'
  } catch {
    return 'failed'
  } finally { stop() }
}
