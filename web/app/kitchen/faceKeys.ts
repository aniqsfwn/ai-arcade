// Fridge Wars faces: which shape keys game code may drive. The chef's file carries all 44 ARKit single actions for
// completeness, but the game drives the ten states, the five talk shapes (viseme_*), their correctives (corr_*,
// weighted by the product of the state's and the talk shape's weights) and the single actions it needs (blink and
// the like). mouthClose is never driven: it exists only to be added to jawOpen in a capture, and on its own it folds
// the lower lip into the nose. Speech closes the lips with viseme_BMP and its correctives instead
// (the game's art direction).
export const NOT_DRIVEN: readonly string[] = ['mouthClose']

export function drivable(name: string): boolean {
  return !NOT_DRIVEN.includes(name)
}
