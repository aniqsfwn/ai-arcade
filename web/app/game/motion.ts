// Frame-rate independent motion helpers.

/** Cubic smoothstep: zero velocity at both ends. */
export function smoothstep(t: number): number {
  const x = Math.min(1, Math.max(0, t))
  return x * x * (3 - 2 * x)
}

/** Exponential approach: x += (target - x)(1 - e^(-lambda*dt)). Same feel at 30 and 120 FPS. */
export function approach(current: number, target: number, lambda: number, dt: number): number {
  return current + (target - current) * (1 - Math.exp(-lambda * dt))
}

/**
 * Clamp large frame-time spikes (tab switch, loading hitch) so nothing jumps: at most 1/15 s, the 3d-animation skill's
 * value for every hand-written motion (beyond it a smoothing step stops looking like motion).
 */
export const MAX_DT = 1 / 15
export function clampDelta(seconds: number): number {
  return Math.min(Math.max(seconds, 0), MAX_DT)
}

/**
 * A shot that puts two points of a subject at chosen heights on the screen: `topAngle` and `bottomAngle` are the points'
 * elevations seen from the eye (radians, up positive), `top` and `bottom` where they should appear (shares of the view
 * height from its top edge). Returns the camera pitch (positive looks down) and the vertical field of view. When the
 * subject is too close for the widest allowed view, the top point keeps its place and the bottom one falls lower.
 */
export function frameShot(topAngle: number, bottomAngle: number, top: number, bottom: number,
                          maxFov: number, minFov = (15 * Math.PI) / 180): { pitch: number; fov: number } {
  // With pitch p, a point at elevation a sits tan(a + p) / (2 tan(fov / 2)) above the centre of the view. Both points
  // share the fov, so p solves tan(topAngle + p) (0.5 - bottom) = tan(bottomAngle + p) (0.5 - top).
  const gap = (p: number) => Math.tan(topAngle + p) * (0.5 - bottom) - Math.tan(bottomAngle + p) * (0.5 - top)
  let lo = -topAngle + 1e-5 // the top point on the axis: gap > 0
  let hi = -bottomAngle - 1e-5 // the bottom point on the axis: gap < 0
  for (let i = 0; i < 50; i++) {
    const mid = (lo + hi) / 2
    if (gap(mid) > 0) lo = mid
    else hi = mid
  }
  const pitch = (lo + hi) / 2
  const fov = 2 * Math.atan(Math.tan(topAngle + pitch) / (2 * (0.5 - top)))
  if (fov <= maxFov) return { pitch, fov: Math.max(minFov, fov) }
  return { pitch: Math.atan(2 * (0.5 - top) * Math.tan(maxFov / 2)) - topAngle, fov: maxFov }
}

/** Animates a value from 0 to 1 over `duration` seconds with smoothstep easing. */
export class Tween {
  private elapsed = 0
  constructor(private readonly duration: number, private readonly onUpdate: (k: number) => void,
              private readonly onDone?: () => void) {}

  /** Returns true while running. */
  step(dt: number): boolean {
    this.elapsed = Math.min(this.duration, this.elapsed + dt)
    this.onUpdate(smoothstep(this.elapsed / this.duration))
    if (this.elapsed >= this.duration) {
      this.onDone?.()
      return false
    }
    return true
  }
}
