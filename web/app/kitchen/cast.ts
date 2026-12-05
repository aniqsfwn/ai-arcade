// The Fridge Wars cast as the engine loads it: the four characters, merged at export into at most three meshes each
// (art/kitchen/export_merged.py), served from /assets/kitchen/characters/.

export const CAST = ['chef', 'nutritionist', 'critic', 'inspector'] as const
export type CastKey = (typeof CAST)[number]
export type CastSet = 'split' | 'merged'

/** Where each set lives: the merged models are the game's; the split ones (as built) are copied in only to measure
 * the merge and removed again. */
export function castUrl(set: CastSet, who: string): string {
  return set === 'merged' ? `/assets/kitchen/characters/${who}.glb` : `/assets/kitchen/dev/${who}.glb`
}

/** Parts that cast no shadow: thin rims throw rings on the cheeks. Merged, they are the `_extras` mesh. */
export const NO_SHADOW = /glasses|monocle|_extras/i
