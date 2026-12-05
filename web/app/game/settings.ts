// Player settings for the 3D game, kept in this browser only.

export type Quality = 'low' | 'balanced' | 'high'

export interface GameSettings {
  sensitivity: number // mouse look, 0.2 to 3
  invertY: boolean
  reduceMotion: boolean // no head bob, softer camera
  quality: Quality
  volume: number // 0 to 1
  debug: boolean
  frameCap: FrameCap // 0 = as fast as the screen allows
}

export type FrameCap = 0 | 30 | 60

const KEY = 'mm-settings-v1'

export function defaultQuality(): Quality {
  // Integrated graphics and small screens start on Balanced; anything with few cores starts on Low.
  const cores = typeof navigator !== 'undefined' ? navigator.hardwareConcurrency ?? 4 : 4
  return cores <= 4 ? 'low' : 'balanced'
}

export function loadSettings(): GameSettings {
  const fallback: GameSettings = {
    sensitivity: 1,
    invertY: false,
    reduceMotion: typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches,
    quality: defaultQuality(),
    volume: 0.7,
    debug: false,
    frameCap: 0,
  }
  try {
    return { ...fallback, ...JSON.parse(localStorage.getItem(KEY) ?? '{}') }
  } catch {
    return fallback
  }
}

export function saveSettings(settings: GameSettings) {
  localStorage.setItem(KEY, JSON.stringify(settings))
}

// scaling: starting render scale (1 = native, 2 = half resolution); the game adjusts it between minScale and
// maxScale to hold targetFps (dynamic resolution), so integrated graphics stay smooth. ao: a little ambient occlusion;
// bloom: a touch of bloom on the flames (both added with the look pass on 5 December 2026).
export const QUALITY = {
  low: { scaling: 1.6, minScale: 1.4, maxScale: 2.2, targetFps: 40, shadows: 0, fireShadows: false, glow: false, flames: 40, env: false, ao: false, bloom: false },
  balanced: { scaling: 1.25, minScale: 1, maxScale: 1.7, targetFps: 50, shadows: 1024, fireShadows: false, glow: false, flames: 70, env: true, ao: false, bloom: true },
  high: { scaling: 1, minScale: 1, maxScale: 1.25, targetFps: 55, shadows: 2048, fireShadows: true, glow: true, flames: 140, env: true, ao: true, bloom: true },
} as const

/** Rooms the 3D house has so far (phase 5 builds the rest). A case set elsewhere cannot be played in 3D yet. */
export const BUILT_ROOMS = ['library', 'study']
