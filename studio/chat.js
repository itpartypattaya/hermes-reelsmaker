// What the person writes in the Studio becomes a message in a chat of Hermes: the agent answers
// there, and the Studio has no second chat with a history of its own.
import { wait } from './net.js'

const PATIENCE = 15000 // ms for a chat to open and to be read

// Put this chat on the screen, or a new one when there is none, and give its address.
export async function bring(host, chat) {
  const profile = host.state.profile?.get()
  if (chat) {
    // An agent that is named shows the chats of all of them in the list, so only another one is.
    const owner = profile && profile !== host.state.gatewayProfile?.get() ? { profile } : {}
    try {
      await host.openSession(chat, { ...owner, intent: 'stack', awaitHydration: true, expectHistory: true, hydrationTimeoutMs: PATIENCE })
      return chat
    } catch { /* it was deleted, or its agent does not answer */ }
  }
  await host.newChat(profile)
  return 'new'
}

// To the chat of the reel; when there is none, to the one on the screen. True when it was taken.
// Hermes lets nothing into a chat that nobody sees, so that one is opened first.
export async function send(host, chat, text, tries = 25, pause = 200) {
  try {
    if (host.composer.submit(chat || null, text)) return true
    const at = await bring(host, chat)
    for (; tries > 0; tries--) { // the field of a chat that was just opened comes a moment later
      if (host.composer.submit(at, text)) return true
      await wait(pause)
    }
  } catch { /* an older Hermes, or one without a connection */ }
  return false
}
