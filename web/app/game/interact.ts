// What the detective is looking at, and what pressing E (or clicking) does.
// A prompt is shown only when the target is within reach, in the line of sight and usable right now, so a visible
// prompt always matches an action that will work. Walls and furniture block the ray, so nothing is used through them.
import type { Scene } from '@babylonjs/core/scene'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { Ray } from '@babylonjs/core/Culling/ray'
import type { Player } from './player'

export const REACH = 2.2 // metres

export interface Interactable {
  id: string
  meshes: AbstractMesh[]
  /** Short prompt, e.g. "Open the door". Null hides the prompt (nothing to do right now). */
  prompt(): string | null
  use(): void | Promise<void>
  reach?: number
  /** Small things (a drawer, a letter on a desk) win over the large search box around the furniture they sit on. */
  priority?: number
}

const NEAR_TIE = 0.3 // metres: hits this close behind the first one count as "on the same piece of furniture"

export class Interactions {
  private readonly items = new Map<AbstractMesh, Interactable>()
  current: Interactable | null = null
  busy = false

  constructor(private readonly scene: Scene, private readonly player: Player) {}

  add(item: Interactable) {
    for (const mesh of item.meshes) {
      mesh.isPickable = true
      this.items.set(mesh, item)
    }
  }

  /** Recomputes the target. Returns the prompt to show, or null. */
  update(): string | null {
    if (!this.player.enabled || this.busy) {
      this.current = null
      return null
    }
    const camera = this.player.camera
    const ray = new Ray(camera.globalPosition, this.player.forward, 3)
    const hits = (this.scene.multiPickWithRay(ray, (mesh) => mesh.isPickable && mesh.isEnabled() && mesh !== this.player.body) ?? [])
      .filter((h) => h.hit && h.pickedMesh)
      .sort((a, b) => a.distance - b.distance)
    let best: { item: Interactable; distance: number } | null = null
    for (const hit of hits) {
      if (hit.distance > hits[0]!.distance + NEAR_TIE) break
      const item = this.items.get(hit.pickedMesh!)
      if (!item) {
        if (hit === hits[0]) break // a wall or other plain surface is in the way
        continue
      }
      if (!best || (item.priority ?? 0) > (best.item.priority ?? 0)) best = { item, distance: hit.distance }
    }
    const item = best?.item ?? null
    if (!item || best!.distance > (item.reach ?? REACH)) {
      this.current = null
      return null
    }
    const prompt = item.prompt()
    this.current = prompt ? item : null
    return prompt
  }

  async useCurrent() {
    if (!this.current || this.busy) return
    this.busy = true
    try {
      await this.current.use()
    } finally {
      this.busy = false
    }
  }
}
