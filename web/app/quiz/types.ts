// What the Quiz Showdown service sends the page (games/quiz/app/view.py). Before a round is locked there is no
// correct letter, explanation or contestant pick in it; times are the server's clock in seconds.

export type Phase = 'ready' | 'intro' | 'answering' | 'locked'
export type Letter = 'A' | 'B' | 'C' | 'D'
export type Outcome = 'right' | 'wrong' | 'unanswered'

export interface RoundView {
  n: number
  final: boolean
  phase: Phase
  category?: string
  difficulty?: string
  opens_at?: number
  closes_at?: number
  host?: { intro: string, question?: string, countdown?: string, reveal?: string }
  question?: { text: string, options: [string, string, string, string] }
  you?: { option: Letter } | null
  contestants?: Record<string, { submitted: boolean, line: string | null }>
  result?: {
    correct: Letter
    explanation: string
    picks: Record<string, Letter | null>
    outcome: Record<string, Outcome>
    points: Record<string, number>
  }
}

export interface Score { points: number, correct: number, wrong: number, unanswered: number }

export interface QuizView {
  id: string
  status: 'preparing' | 'playing' | 'finished'
  server_now: number
  rounds_total: number
  round_seconds: number
  intro_seconds: number
  current: number
  contestants: { id: string, name: string, role: string }[]
  rounds: RoundView[]
  scores: Record<string, Score>
  winner: { ids: string[], you_won: boolean, shared: boolean } | null
  closing: string | null
  /** while "preparing": how many rounds the agents have finished (honest progress for the opening show) */
  prepared: number
}
