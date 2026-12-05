// Shapes of the Midnight Mansion service replies (through the gateway), as the page sees them.

export interface Clue {
  id: string
  kind: 'physical' | 'document' | 'testimony' | 'forensic'
  title: string
  text: string
  confidence: string
  source: string
  room: string | null
  object: string | null // where a searched-for clue was found
}

export interface Suspect {
  id: string
  name: string
  role: string
  age: number
  pronoun: 'he' | 'she'
  personality: string
  outfit: string
  palette: string[]
  mood: string
  trust: 'warm' | 'neutral' | 'cold'
}

export interface GameView {
  id: string
  status: 'investigating' | 'confirming' | 'solved' | 'unsolved'
  difficulty: string
  clock: string
  act: number
  act_title: string
  dawn: boolean
  power_out: boolean
  questions_left: number
  question_budget: number
  hints_used: number
  victim: { name: string; role: string }
  murder_room: string
  suspects: Suspect[]
  weapons: { id: string; name: string }[]
  rooms: { id: string; name: string; floor: number; locked: boolean }[]
  clues: Clue[]
  documents: string[]
  world: Record<string, string>
  board: { pins: string[]; links: { from: string; to: string; label: string }[]; notes: string[] }
  npcs: { id: string; room: string }[]
  journal: { at: string; text: string }[]
  verdict: null | { solved: boolean; questions_used: number; hints_used: number; epilogue: string }
  confirm?: { question: string; summary: string; evidence: string[] }
}

export interface SearchReply {
  result: { kind: 'search'; room: string; object: string; text: string; new_clues: string[] }
  game: GameView
}

/** What the 3D runtime may ask of the page; the page talks to the server. */
export interface GameBridge {
  search(room: string, object: string): Promise<SearchReply>
  saveWorld(changes: { object: string; state: string }[]): Promise<void>
  /** Asks a suspect a question; onWord receives the reply as it streams in. */
  ask(suspect: string, question: string, onWord: (word: string) => void, tone?: Tone): Promise<AskReply>
  /** Searches the case files (letters, schedules, the doctor's note once unlocked). */
  files(query: string): Promise<{ result: { passages: { document: string; text: string }[]; new_clues: string[] }; game: GameView }>
  /** Shows a found piece of evidence to a suspect. */
  present(suspect: string, evidenceId: string): Promise<{ result: { reaction: string; text: string; new_clues: string[] }; game: GameView }>
  hint(): Promise<{ result: { text: string }; game: GameView }>
  /** Prepares an accusation; the case pauses until it is confirmed or withdrawn. */
  accuse(suspect: string, weapon: string, evidenceIds: string[]): Promise<{ question: string; summary: string; evidence: string[]; game: GameView }>
  confirm(yes: boolean): Promise<{ result: Verdict | { kind: 'accusation_withdrawn' }; game: GameView }>
}

export interface Verdict {
  kind: 'verdict'
  solved: boolean
  questions_used: number
  hints_used: number
  clues_found: number
  epilogue: string
}

export type Tone = 'polite' | 'accusatory'

export interface AskReply {
  result: { kind: 'interrogate'; suspect: string; reply: string; outcome: string } | { kind: string; error?: string }
  game: GameView
}
