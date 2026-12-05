// Development-only character debug view: the skeleton, the root's intended facing against the body's measured facing,
// the up direction, and markers on the head, pelvis, foot contacts and hands. Used by the character lab
// (pages/lab/character.vue); never created in the game unless the dev tools are switched on.
import type { Scene } from '@babylonjs/core/scene'
import type { Mesh } from '@babylonjs/core/Meshes/mesh'
import type { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { SkeletonViewer } from '@babylonjs/core/Debug/skeletonViewer'
import { CreateLineSystem } from '@babylonjs/core/Meshes/Builders/linesBuilder'
import { CreateSphere } from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import type { LinesMesh } from '@babylonjs/core/Meshes/linesMesh'
import type { Character } from './character'

const MARKERS: [string, Color3][] = [
  ['head', new Color3(1, 0.85, 0.2)], ['pelvis', new Color3(1, 0.4, 0.2)],
  ['ball_l', new Color3(0.3, 1, 0.4)], ['ball_r', new Color3(0.3, 1, 0.4)],
  ['hand_l', new Color3(0.4, 0.7, 1)], ['hand_r', new Color3(0.4, 0.7, 1)],
]

export class CharacterDebug {
  private viewer: SkeletonViewer | null = null
  private arrows: LinesMesh | null = null
  private markers: { node: TransformNode; ball: Mesh }[] = []

  constructor(private readonly scene: Scene, private readonly character: Character) {
    const skinned = character.meshes.find((m) => m.skeleton && m.name.toLowerCase().includes('human')) ?? character.meshes.find((m) => m.skeleton)
    if (skinned?.skeleton) {
      this.viewer = new SkeletonViewer(skinned.skeleton, skinned as Mesh, scene, false, 3, { displayMode: SkeletonViewer.DISPLAY_LINES })
      this.viewer.color = new Color3(1, 1, 1)
    }
    const nodes = character.root.getDescendants(false) as TransformNode[]
    for (const [name, colour] of MARKERS) {
      const node = nodes.find((n) => n.name === name)
      if (!node) continue
      const ball = CreateSphere(`debug-${name}`, { diameter: 0.035, segments: 8 }, scene)
      const material = new StandardMaterial(`debug-${name}`, scene)
      material.emissiveColor = colour
      material.disableLighting = true
      ball.material = material
      ball.renderingGroupId = 2
      ball.isPickable = false
      this.markers.push({ node, ball })
    }
    scene.onAfterAnimationsObservable.add(this.update)
  }

  private update = () => {
    for (const { node, ball } of this.markers) {
      node.computeWorldMatrix(true)
      ball.position.copyFrom(node.absolutePosition)
    }
    // Arrows from the feet: white is up, blue is where the root says he faces, green is where his hips face.
    const base = this.character.root.position.add(new Vector3(0, 0.02, 0))
    const root = this.character.yawAngle
    const body = this.character.bodyFacing()
    const along = (angle: number, length: number) => base.add(new Vector3(Math.sin(angle) * length, 0, Math.cos(angle) * length))
    const lines = [[base, base.add(new Vector3(0, 0.6, 0))], [base, along(root, 0.9)], [base, along(body, 0.7)]]
    const colors = [[new Color4(1, 1, 1, 1), new Color4(1, 1, 1, 1)], [new Color4(0.3, 0.5, 1, 1), new Color4(0.3, 0.5, 1, 1)],
      [new Color4(0.3, 1, 0.4, 1), new Color4(0.3, 1, 0.4, 1)]]
    this.arrows = CreateLineSystem('debug-axes', { lines, colors, updatable: true, instance: this.arrows ?? undefined }, this.scene)
    this.arrows.renderingGroupId = 2
    this.viewer?.update()
  }

  dispose() {
    this.scene.onAfterAnimationsObservable.removeCallback(this.update)
    this.viewer?.dispose()
    this.arrows?.dispose()
    for (const { ball } of this.markers) ball.dispose()
  }
}
