// Level of detail for people. Each person's model carries a lighter copy of every part (`<part>_lod`, made by
// web/scripts/build-character.mjs): the same skeleton and materials, about 40 percent of the triangles, no face shapes,
// and no teeth, tongue or eyelash cards. Babylon draws the copy in the part's place (Mesh.addLODLevel: the copy is
// never drawn on its own, and skinning uses the shared skeleton). This module decides once per person and frame which
// to draw: all of a person's parts switch together, by the distance along the floor from the detective to the person
// (the eye's height would add more for a body on the floor than for a standing butler), with a band so that
// standing near the boundary does not make the figure flicker between the two.
import type { Scene } from '@babylonjs/core/scene'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { BoundingSphere } from '@babylonjs/core/Culling/boundingSphere'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'

const COPY = /_lod(_primitive\d+)?$/
/** Asked with a sphere this far away, a part answers with its lighter copy (whose level is set at 1000 m). */
const FAR = new BoundingSphere(new Vector3(1e6, 1e6, 1e6), new Vector3(1e6, 1e6, 1e6))

/** Splits a loaded model's meshes into its parts and their lighter copies. */
export function splitCopies(meshes: AbstractMesh[]): { parts: AbstractMesh[]; copies: AbstractMesh[] } {
  return { parts: meshes.filter((m) => !COPY.test(m.name)), copies: meshes.filter((m) => COPY.test(m.name)) }
}

export class Detail {
  /** The lighter copies are being drawn. */
  light = false
  /** 'auto' by distance; 'near' or 'light' forced (tests and comparison pictures). */
  mode: 'auto' | 'near' | 'light' = 'auto'
  /** Pairs found: [part, copy or null (the part is not drawn at all from far away)]. */
  readonly pairs: [Mesh, Mesh | null][] = []

  constructor(private readonly at: () => Vector3, readonly lightBeyond: number, readonly nearWithin: number) {}

  /** Gives each part its lighter copy as Babylon's level of detail, and marks the part as belonging to this person. */
  pair(parts: AbstractMesh[], copies: AbstractMesh[]) {
    for (const part of parts) {
      if (!(part instanceof Mesh) || part.getTotalVertices() === 0) continue
      const copy = (copies.find((c) => c.name.replace('_lod', '') === part.name) as Mesh | undefined) ?? null
      part.addLODLevel(1000, copy)
      part.metadata = { ...(part.metadata ?? {}), detail: this }
      this.pairs.push([part, copy])
    }
  }

  update(eye: Vector3) {
    if (this.mode !== 'auto') {
      this.light = this.mode === 'light'
      return
    }
    const distance = floorDistance(eye, this.at())
    if (this.light && distance < this.nearWithin) this.light = false
    else if (!this.light && distance > this.lightBeyond) this.light = true
  }
}

/** Distance between two points along the floor (ignoring height). */
export function floorDistance(a: Vector3, b: Vector3): number {
  return Math.hypot(a.x - b.x, a.z - b.z)
}

/** One selector for the scene: a person's parts follow their person's choice; everything else as Babylon would. */
export function installDetail(scene: Scene) {
  scene.customLODSelector = (mesh, camera) => {
    const detail = mesh.metadata?.detail as Detail | undefined
    if (!detail) return mesh.getLOD(camera)
    return detail.light ? (mesh as Mesh).getLOD(camera, FAR) : mesh // paired parts are always Meshes
  }
}
