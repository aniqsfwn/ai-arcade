// The staged show (step 2 of the playable round): the round's stored progress events, in order, turned into beats.
// Each beat is one camera shot, who is doing what (a clip from Blender, a face state, a head turn) and a caption in the
// kitchen's own words (code's words and the agents' checked text from the events, nothing invented). Beats play at a
// readable pace whatever the model's speed, so a round on the practice model (two seconds) and one on the real model
// (twenty to forty) look the same; a page reloaded mid-round plays the events it has, then follows the live ones.
import type { FaceState } from './cast3d'

export type Who = 'chef' | 'nutritionist' | 'critic' | 'inspector'
export type ShotName = 'wide' | 'station' | 'inspector' | 'judges' | 'nutritionist' | 'critic' | 'closing'

export interface Beat {
  key: string
  /** A working beat (an agent busy until its result arrives): skipped when its result is already waiting. */
  working?: boolean
  /** Dropped when the show is behind the service: the next beat carries the same news. */
  mergeable?: boolean
  /** The critic's line that leads into his score: while the score waits it gets a little more than the least. */
  lead?: boolean
  shot: ShotName
  caption: { who: string; text: string }
  /** What each character does in this beat (the others keep their idle and their last face). */
  acts: Partial<Record<Who, { clip?: string; face?: FaceState; look?: 'scan' | 'nod' | 'down' | 'camera' }>>
  /** Things on the worktop: the dish appears when plated. */
  dish?: { vessel: string; foods: { food: string; model: string; category: string }[]; sauce: string }
  seconds: number
  final?: boolean
  /** The round's stage the beat belongs to (from its event). */
  stage?: string
  /** The scoreboard shows this score from this beat on (and the pass mark). */
  score?: number
  pass?: number
}

export interface ShowEvent {
  seq: number
  kind: string
  stage: string
  payload: Record<string, any>
}

type Cast = Record<string, { name: string; role: string }>

const CHOP = new Set(['chop', 'slice', 'grate', 'mash', 'crack_eggs', 'season', 'garnish'])
const STIR = new Set(['stir', 'mix', 'whisk', 'simmer', 'boil', 'fry', 'saute', 'flip', 'pour', 'blend', 'drain',
  'roast', 'bake', 'grill', 'steam', 'toast'])

function list(names: string[], max = 4): string {
  const shown = names.slice(0, max)
  const rest = names.length - shown.length
  if (rest > 0) return `${shown.join(', ')} and ${rest} more`
  return shown.length > 1 ? `${shown.slice(0, -1).join(', ')} and ${shown.at(-1)}` : shown[0] ?? ''
}

/** The beats for one event (none for the bare stage markers, which the beats already show). */
export function beatsFor(event: ShowEvent, cast: Cast): Beat[] {
  const name = (who: Who) => cast[who]?.name ?? who
  const p = event.payload ?? {}
  switch (event.kind) {
    case 'stage': {
      // a stage has begun and its agent is working (a real model takes seconds): the show cuts to whoever is busy,
      // doing their work, until their result arrives, so the player never looks at a still picture
      const working: Record<string, Omit<Beat, 'key' | 'seconds'>> = {
        inspecting_pantry: { shot: 'inspector', caption: { who: name('inspector'), text: 'Checking your ingredients…' },
          acts: { inspector: { face: 'suspicious', look: 'scan' } } },
        creating_recipe: { shot: 'station', caption: { who: name('chef'), text: 'Working out a recipe…' },
          acts: { chef: { clip: 'chop', face: 'thinking', look: 'down' } } },
        reviewing_nutrition: { shot: 'nutritionist', caption: { who: name('nutritionist'), text: 'Reading the recipe…' },
          acts: { nutritionist: { face: 'thinking', look: 'nod' }, chef: { clip: 'stir' } } },
        cooking: { shot: 'station', caption: { who: name('chef'), text: 'Cooking…' },
          acts: { chef: { clip: 'stir', face: 'happy', look: 'down' } } },
        // The tasting is seen on the judges' shot: the dish hops onto the desk, the fork goes to his mouth
        judging: { shot: 'judges', caption: { who: name('critic'), text: 'Tasting…' },
          acts: { critic: { face: 'thinking', look: 'down' } } },
      }
      const beat = working[event.stage]
      return beat ? [{ ...beat, key: `${event.seq}w`, seconds: 1.8, working: true }] : []
    }
    case 'submitted': {
      const items = (p.ingredients ?? []).map((i: any) => i.name)
      const allergies = (p.allergies ?? []).map((a: any) => a.entry)
      return [{ key: `${event.seq}`, shot: 'wide', seconds: 3,
        caption: { who: 'The studio', text: `Order in: ${list(items)}${allergies.length ? `. Allergies: ${list(allergies)}` : ''}.` },
        acts: { chef: { clip: 'idle', face: 'excited' }, inspector: { face: 'curious' } } }]
    }
    case 'pantry_report': {
      const accepted = (p.accepted ?? []).map((i: any) => i.name)
      const rejected = (p.rejected ?? []).map((r: any) => r.name ?? r.item ?? r)
      return [
        { key: `${event.seq}a`, shot: 'inspector', seconds: 3.4, mergeable: true, caption: { who: name('inspector'),
          text: p.summary || `Checking ${accepted.length + rejected.length} items.` },
        acts: { inspector: { face: 'suspicious', look: 'scan' } } },
        { key: `${event.seq}b`, shot: 'inspector', seconds: 3, caption: { who: name('inspector'),
          text: rejected.length ? `${list(accepted)} pass. Set aside: ${list(rejected)}.`
            : `All ${accepted.length} pass inspection.` },
        acts: { inspector: { face: rejected.length ? 'frustrated' : 'confident', look: 'nod' } } },
      ]
    }
    case 'recipe': {
      const recipe = p.recipe ?? {}
      const techniques: string[] = recipe.techniques ?? []
      const beats: Beat[] = [{ key: `${event.seq}a`, shot: 'station', seconds: 3.6,
        caption: { who: name('chef'), text: `${recipe.name ?? 'A new dish'}: ${(recipe.steps ?? []).length} steps.` },
        acts: { chef: { clip: techniques.some((t) => CHOP.has(t)) ? 'chop' : 'stir', face: 'excited', look: 'down' } } }]
      if (techniques.some((t) => STIR.has(t))) {
        beats.push({ key: `${event.seq}b`, shot: 'station', seconds: 3, caption: { who: name('chef'),
          text: (recipe.steps ?? []).find((s: string) => /stir|simmer|fry|boil|whisk|mix|sauté|roast|bake/i.test(s))
            ?? 'Into the pan.' }, acts: { chef: { clip: 'stir', face: 'happy', look: 'down' } } })
      }
      return beats
    }
    case 'nutrition': {
      const review = p.review ?? {}
      return [{ key: `${event.seq}`, shot: 'nutritionist', seconds: 4, caption: { who: name('nutritionist'),
        text: review.overall || review.assessment || 'A balanced plate.' },
      acts: { nutritionist: { face: review.balance === 'poor' ? 'disappointed' : 'thinking', look: 'nod' },
        chef: { clip: 'idle' } } }]
    }
    case 'allergy_check': {
      const declared: string[] = (p.declared ?? []).map((d: string) => d.toLowerCase())
      const found = [...new Set<string>((p.findings ?? []).map((f: any) => f.label ?? f.term))]
      const outside = [...new Set<string>([...(p.off_pantry ?? []), ...(p.rule_breaks ?? [])])]
      // not safe (an allergen) and outside the kitchen's rules (something not in the fridge) are told apart
      const text = !p.safe ? `Not safe to serve${found.length ? `: ${list(found)}` : ''}.`
        : !p.rules_kept ? `Not in your fridge${outside.length ? `: ${list(outside)}` : ''}. ${name('chef')} must cook from what you picked.`
          : declared.length ? `Checked against ${list(declared)}: safe.` : 'Checked: every item from the pantry.'
      return [{ key: `${event.seq}`, shot: 'station', seconds: 3, caption: { who: 'The kitchen', text },
        acts: { chef: { clip: 'idle', face: p.safe && p.rules_kept ? 'confident' : 'surprised' } } }]
    }
    case 'plating': {
      const plan = p.plan ?? {}
      const foods = [plan.base, ...(plan.mains ?? []), plan.garnish].filter(Boolean)
      return [{ key: `${event.seq}`, shot: 'station', seconds: 3.6, caption: { who: name('chef'),
        text: `Plated: a ${String(plan.vessel ?? 'plate').replaceAll('_', ' ')} of ${list(foods.map((f: any) => f.food))}.` },
      acts: { chef: { clip: 'present', face: 'happy', look: 'camera' } },
      dish: { vessel: plan.vessel ?? 'plate', foods, sauce: plan.sauce ?? 'none' } }]
    }
    case 'verdict': {
      const passed = !!p.passed
      return [
        { key: `${event.seq}a`, shot: 'critic', seconds: 3.4, lead: true, caption: { who: name('critic'),
          text: p.reason || 'Hmm.' }, acts: { critic: { face: 'thinking', look: 'down' } } },
        { key: `${event.seq}b`, shot: 'judges', seconds: 3.6, score: Number(p.score), pass: Number(p.pass_score ?? 7),
          caption: { who: name('critic'),
          text: `${p.score} out of 10. ${p.feedback ?? ''}`.trim() },
        acts: { critic: { face: passed ? 'excited' : 'disappointed', look: 'camera' },
          nutritionist: { face: passed ? 'happy' : 'disappointed' }, chef: { face: passed ? 'happy' : 'frustrated' } } },
      ]
    }
    case 'redo':
      return [{ key: `${event.seq}`, shot: 'station', seconds: 3, caption: { who: 'The kitchen',
        text: `Sent back for another try (${p.redos_left} left).` },
      acts: { chef: { clip: 'idle', face: 'frustrated' } } }]
    case 'finished': {
      const served = event.stage === 'served'
      return [{ key: `${event.seq}`, shot: 'closing', seconds: 3.5, final: true, caption: { who: 'The studio',
        text: served ? `Served! ${p.points ?? ''} points.`.trim() : 'Not served this time.' },
      acts: { chef: { clip: served ? 'present' : 'idle', face: served ? 'excited' : 'disappointed' },
        critic: { face: served ? 'happy' : 'disappointed' }, nutritionist: { face: served ? 'happy' : 'neutral' },
        inspector: { face: served ? 'happy' : 'neutral' } } }]
    }
    case 'failed':
      return [{ key: `${event.seq}`, shot: 'closing', seconds: 3, final: true, caption: { who: 'The studio',
        text: p.message ?? 'The kitchen had a problem.' }, acts: { chef: { clip: 'idle', face: 'disappointed' } } }]
    default:
      return []
  }
}

/** How long a beat stays on screen: as long as its caption takes to read (about 0.9 s plus 0.22 s a word,
 * never under 1.4 s and never over 3.4 s). */
export const PACE = { base: 0.9, perWord: 0.22, least: 1.4, most: 3.4, behind: 2, lead: 2.2 }

export function readingSeconds(text: string): number {
  const words = text.trim().split(/\s+/).filter(Boolean).length
  return Math.min(PACE.most, Math.max(PACE.least, PACE.base + PACE.perWord * words))
}

/** Plays beats one after another, each for its reading time. When the service is two or more beats ahead of the show,
 * each beat gets the shortest time, an inspector's summary is dropped for the result line after it, and a working beat
 * whose result is already waiting is skipped, so the show catches up with the kitchen. `speed` 2 is fast forward. */
export class Show {
  private queue: Beat[] = []
  speed = 1
  private seen = new Set<number>()
  private current: Beat | null = null
  private left = 0
  private shown = 0
  private late = false
  finished = false
  played: string[] = []
  /** When each beat started, in seconds from the first, and the shot it opened on (to measure the waits). */
  timeline: { key: string; t: number; shot: string }[] = []
  private clock = 0

  constructor(private readonly cast: Cast, private readonly onBeat: (beat: Beat) => void) {}

  push(events: ShowEvent[]): void {
    for (const event of events) {
      if (this.seen.has(event.seq)) continue
      this.seen.add(event.seq)
      for (const beat of beatsFor(event, this.cast)) {
        this.queue.push({ ...beat, stage: event.stage, seconds: readingSeconds(beat.caption.text) })
      }
    }
  }

  update(realDt: number): void {
    const dt = realDt * this.speed
    this.clock += realDt
    // a score is waiting: whatever is on screen before it ends once it has had the shortest time
    const scoreWaiting = this.queue.some((b) => b.score !== undefined)
    if (this.current) {
      this.left -= dt
      this.shown += dt
      if (scoreWaiting && !this.current.lead && this.current.score === undefined && this.shown >= PACE.least) {
        this.left = 0
      }
      if (this.left > 0) return
      if (this.current.final) {
        this.finished = true
        this.current = null
        return
      }
    }
    let next = this.queue.shift()
    // a working beat whose result has already arrived, and (when behind) a summary the next beat repeats, are skipped
    while (next && ((next.working && this.queue.length > 0)
      || (next.mergeable && this.queue.length >= PACE.behind))) next = this.queue.shift()
    if (!next) {
      this.current = this.current && this.left > 0 ? this.current : null
      return
    }
    const behind = this.queue.length >= PACE.behind
    const scoreNext = this.queue.some((b) => b.score !== undefined)
    // late: other beats were still waiting in front of the critic's line when his score came in
    if (scoreNext && !next.lead) this.late = true
    this.current = next
    this.shown = 0
    // behind, or with a score waiting, a beat gets the shortest time; the critic's lead-in line a little longer
    // (the shortest time for it too when the show is still behind: the result card repeats the critic's last line)
    this.left = next.lead && scoreNext ? Math.min(next.seconds, this.late ? PACE.least : PACE.lead)
      : behind || scoreNext ? PACE.least : next.seconds
    if (next.score !== undefined) this.late = false
    this.played.push(next.key)
    this.timeline.push({ key: next.key, t: Math.round(this.clock * 100) / 100, shot: next.shot })
    this.onBeat(next)
  }

  get beat(): Beat | null {
    return this.current
  }
}
