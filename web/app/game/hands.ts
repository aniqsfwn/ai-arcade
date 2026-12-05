// The detective's own hands and forearms in the inspect view. The model (art/blender/build_hands.py) is posed holding
// a sheet 36 cm in front of the eyes and 5 cm below them, and exported relative to that point, so it hangs on the
// same anchor as the inspected item and follows it when the player brings it closer or holds it further away.
import type { Scene } from '@babylonjs/core/scene'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import '@babylonjs/loaders/glTF'
import { approach } from './motion'

/** Where the hold point sits in front of the camera (metres; matches the Blender pose). */
export const HOLD = { down: 0.05, distance: 0.36 }

export class Hands {
  private shown = 1

  private constructor(readonly root: TransformNode, readonly meshes: AbstractMesh[]) {}

  static async load(scene: Scene): Promise<Hands> {
    const result = await ImportMeshAsync('/assets/mansion/characters/detective_hands.glb', scene)
    const root = new TransformNode('detective-hands', scene)
    result.meshes[0]!.parent = root
    const meshes = result.meshes.filter((m) => m.getTotalVertices() > 0)
    for (const mesh of meshes) {
      mesh.isPickable = false
      mesh.renderingGroupId = 1 // drawn with the held item, never clipped by a nearby wall
      if (mesh.skeleton) mesh.alwaysSelectAsActiveMesh = true // skinned bounds do not follow the joints
    }
    root.setEnabled(false)
    return new Hands(root, meshes)
  }

  /** Takes hold on this anchor (the inspect anchor in front of the camera), starting at `at` in anchor space. */
  hold(anchor: TransformNode, at: Vector3) {
    this.root.parent = anchor
    this.root.position.copyFrom(at)
    this.setShown(1)
    this.root.setEnabled(true)
  }

  /** Moves the hands, in anchor space (0, 0, 0 is the reading position). */
  place(at: Vector3) {
    this.root.position.copyFrom(at)
  }

  release() {
    this.root.setEnabled(false)
    this.root.parent = null
  }

  /**
   * While reading: the hands let go (fade out) while the sheet is turned well away from the reading position or held
   * further than arm's length, and take it again when it comes back.
   */
  updateHeld(dt: number, yaw: number, pitch: number, distance: number) {
    const want = Math.abs(yaw) < 0.35 && Math.abs(pitch) < 0.35 && distance < 0.46 ? 1 : 0
    this.setShown(approach(this.shown, want, 10, dt))
  }

  get visibility() {
    return this.root.isEnabled() ? this.shown : 0
  }

  private setShown(value: number) {
    this.shown = value
    for (const mesh of this.meshes) {
      mesh.visibility = value
      mesh.isVisible = value > 0.02
    }
  }
}
