// Springs for anything the player can interrupt: the fridge door, food popping onto the worktop, hovers. The closed
// forms (Ryan Juckett; Daniel Holden) as transcribed in reports/Human rigging and prop animation.md, "Springs for
// anything interruptible": they depend only on elapsed time, so they stay stable at any frame time. Fridge Wars is
// the bouncy game: under-damped springs, damping ratio 0.25 to 0.5 and 3 to 5 Hz for props (starting values from
// that report, tuned by eye). dt in seconds.

export interface Spring {
  x: number
  v: number
}

/** One step of an under-damped spring (zeta < 1 rings and overshoots by exp(-pi zeta / sqrt(1 - zeta^2))). */
export function springUnder(s: Spring, goal: number, freqHz: number, zeta: number, dt: number): void {
  const z = Math.min(zeta, 0.999)
  const w = 2 * Math.PI * freqHz
  const a = w * z
  const al = w * Math.sqrt(1 - z * z)
  const x0 = s.x - goal
  const v0 = s.v
  const e = Math.exp(-a * dt)
  const c = Math.cos(al * dt)
  const sn = Math.sin(al * dt)
  s.x = goal + e * (x0 * c + ((v0 + a * x0) / al) * sn)
  s.v = e * (v0 * c - ((a * v0 + w * w * x0) / al) * sn)
}

/** Exponential smoothing towards a target, with no velocity: halfway there every `halflife` seconds. */
export function damp(x: number, target: number, halflife: number, dt: number): number {
  return x + (target - x) * (1 - Math.exp((-Math.LN2 * dt) / (halflife + 1e-5)))
}

/** The player's operating system asks for less motion: springs then settle without bouncing (the report's "juice
 * with an off switch"). Read once per page; a change mid-game applies to the next motion. */
export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches === true
}

/** A CSS `linear()` easing that follows a spring from 0 to 1, for transitions on the page's own controls (cards
 * that bounce when hovered or picked). Sampled over the duration; the end is pinned to 1. */
export function springEasing(freqHz: number, zeta: number, durationMs: number, samples = 32): string {
  const s: Spring = { x: 0, v: 0 }
  const dt = durationMs / 1000 / samples
  const points = ['0']
  for (let i = 1; i < samples; i++) {
    springUnder(s, 1, freqHz, zeta, dt)
    points.push(s.x.toFixed(4))
  }
  points.push('1')
  return `linear(${points.join(', ')})`
}
