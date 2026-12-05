// Calls for Quiz Showdown. Everything goes through the arcade's own server routes to the gateway, which passes the
// signed-in player's ID to the quiz service; the page never sends a time, a score or a right/wrong.
import type { Letter, QuizView } from '~/quiz/types'

export function useQuiz() {
  const { call } = useApi()
  const base = 'games/quiz/games'

  async function latestOpenGame(): Promise<QuizView | null> {
    const { games } = await call<{ games: { id: string, status: string }[] }>(base)
    const open = games.find((g) => g.status === 'playing')
    return open ? call<QuizView>(`${base}/${open.id}`) : null
  }

  function newGame() {
    return call<QuizView>(base, { method: 'POST', body: {} })
  }

  function getGame(id: string) {
    return call<QuizView>(`${base}/${id}`)
  }

  function openRound(id: string, round: number) {
    return call<QuizView>(`${base}/${id}/open`, { method: 'POST', body: { round } })
  }

  /** The player's one answer; the nonce makes a resent answer count once. */
  function answer(id: string, round: number, option: Letter, nonce: string) {
    return call<QuizView>(`${base}/${id}/answer`, { method: 'POST', body: { round, option, nonce } })
  }

  return { latestOpenGame, newGame, getGame, openRound, answer }
}
