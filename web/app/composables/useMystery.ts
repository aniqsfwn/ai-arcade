// Calls for Midnight Mansion. Everything goes through the arcade's own server routes to the gateway.
import type { AskReply, GameBridge, GameView, SearchReply, Tone } from '~/game/types'

export function useMystery() {
  const { call } = useApi()
  const base = 'games/mystery/games'

  async function latestOpenCase(): Promise<GameView | null> {
    const { games } = await call<{ games: { id: string; status: string }[] }>(base)
    const open = games.find((g) => g.status === 'investigating')
    return open ? call<GameView>(`${base}/${open.id}`) : null
  }

  function newCase(difficulty: 'auto' | 'easy' | 'normal' | 'hard' = 'auto') {
    return call<GameView>(base, { method: 'POST', body: { difficulty } })
  }

  function bridge(gameId: () => string): GameBridge {
    return {
      search: (room, object) => call<SearchReply>(`${base}/${gameId()}/search`, { method: 'POST', body: { room, object } }),
      saveWorld: async (changes) => {
        await call(`${base}/${gameId()}/world`, { method: 'POST', body: { changes } })
      },
      ask: (suspect, question, onWord, tone) => ask(gameId(), suspect, question, onWord, tone),
      files: (query) => call(`${base}/${gameId()}/files`, { method: 'POST', body: { query } }),
      present: (suspect, evidenceId) => call(`${base}/${gameId()}/present`, { method: 'POST', body: { suspect, evidence_id: evidenceId } }),
      hint: () => call(`${base}/${gameId()}/hint`, { method: 'POST', body: {} }),
      accuse: (suspect, weapon, evidenceIds) => call(`${base}/${gameId()}/accuse`, { method: 'POST', body: { suspect, weapon, evidence_ids: evidenceIds } }),
      confirm: (yes) => call(`${base}/${gameId()}/accuse/confirm`, { method: 'POST', body: { confirm: yes } }),
    }
  }

  /**
   * Asks a suspect a question. The reply streams word by word (server-sent events through the arcade's server);
   * onWord is called for each word, and the final game state comes back at the end.
   */
  async function ask(gameId: string, suspect: string, question: string, onWord: (word: string) => void,
                     tone?: Tone): Promise<AskReply> {
    const send = () => fetch(`/api/${base}/${gameId}/ask`, {
      method: 'POST', headers: { 'content-type': 'application/json', accept: 'text/event-stream' },
      body: JSON.stringify({ suspect, question, ...(tone ? { tone } : {}) }),
    })
    let reply = await send()
    if (reply.status === 401) {
      await fetch('/api/auth/refresh', { method: 'POST' })
      reply = await send()
    }
    if (!reply.ok || !reply.headers.get('content-type')?.startsWith('text/event-stream')) {
      const data = await reply.json().catch(() => ({}))
      const retry = reply.headers.get('retry-after')
      throw { status: reply.status, message: reply.status === 429 ? `Too many questions too quickly. Try again in ${retry ?? 'a few'} seconds.`
        : data.error ?? 'The question did not reach the house. Try again.', fields: {} }
    }
    const reader = reply.body!.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    let done: AskReply | null = null
    while (true) {
      const chunk = await reader.read()
      if (chunk.done) break
      buffer += decoder.decode(chunk.value, { stream: true })
      let cut
      while ((cut = buffer.indexOf('\n\n')) >= 0) {
        const block = buffer.slice(0, cut)
        buffer = buffer.slice(cut + 2)
        const event = /^event: (.*)$/m.exec(block)?.[1]
        const data = /^data: (.*)$/m.exec(block)?.[1]
        if (!event || !data) continue
        const payload = JSON.parse(data)
        if (event === 'token') onWord(payload.t)
        else if (event === 'done') done = payload
        else if (event === 'error') throw { status: 500, message: payload.error, fields: {} }
      }
    }
    if (!done) throw { status: 500, message: 'The conversation was interrupted.', fields: {} }
    return done
  }

  return { latestOpenCase, newCase, bridge, ask }
}
