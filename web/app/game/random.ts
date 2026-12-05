/** Deterministic pseudo-random numbers, so a room is dressed the same way every time it is built. */
export function seeded(seed: number) {
  let s = seed >>> 0
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0
    return s / 2 ** 32
  }
}
