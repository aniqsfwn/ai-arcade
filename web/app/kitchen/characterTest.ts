// Fridge Wars prototype character in the engine (development only): loads an exported chef (glTF with a skin and
// face shape keys) into Babylon.js to prove that skinning and morph targets survive the export, with hooks to change
// an expression and raise an arm. Every motion is delta-time based.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { ArcRotateCamera } from '@babylonjs/core/Cameras/arcRotateCamera'
import { Vector3, Quaternion } from '@babylonjs/core/Maths/math.vector'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import { Space } from '@babylonjs/core/Maths/math.axis'
import '@babylonjs/core/Morph/morphTargetManager'
import '@babylonjs/loaders/glTF'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { drivable } from './faceKeys'
import { NO_SHADOW } from './cast'

export interface CharacterReport {
  meshes: number
  skinned: number
  skeletons: number
  bones: number
  morphTargets: string[]
  vertices: number
}

export class KitchenCharacterTest {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: ArcRotateCamera
  private meshes: AbstractMesh[] = []
  private nodes = new Map<string, TransformNode>()
  private targets = new Map<string, number>()
  private wanted = new Map<string, number>()
  ready: Promise<void>

  constructor(canvas: HTMLCanvasElement, url: string) {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true, antialias: true })
    this.scene = new Scene(this.engine)
    this.scene.clearColor = new Color4(0.23, 0.16, 0.21, 1)
    this.camera = new ArcRotateCamera('cam', Math.PI / 2 - 0.35, 1.3, 4.2, new Vector3(0, 1.0, 0), this.scene)
    this.camera.fov = 0.5
    this.camera.minZ = 0.05
    const fill = new HemisphericLight('fill', new Vector3(0, 1, 0.2), this.scene)
    fill.intensity = 0.55
    fill.groundColor = Color3.FromHexString('#6A4A3A')
    const key = new DirectionalLight('key', new Vector3(0.5, -1, -0.8), this.scene)
    key.position = new Vector3(-3, 6, 5)
    key.intensity = 2.2
    key.diffuse = Color3.FromHexString('#FFE8CC')
    const shadows = new ShadowGenerator(1024, key)
    shadows.usePercentageCloserFiltering = true
    shadows.darkness = 0.3
    const ip = this.scene.imageProcessingConfiguration
    ip.toneMappingEnabled = true
    ip.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES
    const floor = CreateGround('floor', { width: 8, height: 8 }, this.scene)
    const floorMat = new PBRMaterial('floor_mat', this.scene)
    floorMat.albedoColor = Color3.FromHexString('#8A5A36')
    floorMat.roughness = 0.7
    floorMat.metallic = 0
    floor.material = floorMat
    floor.receiveShadows = true
    this.ready = this.load(url, shadows)
    this.scene.onBeforeRenderObservable.add(() => this.update(this.engine.getDeltaTime() / 1000))
    this.engine.runRenderLoop(() => this.scene.render())
  }

  private async load(url: string, shadows: ShadowGenerator): Promise<void> {
    const result = await ImportMeshAsync(url, this.scene)
    this.meshes = result.meshes
    // the models carry the show's clips; this page shows the bind pose, so nothing plays
    for (const group of result.animationGroups) group.stop()
    for (const node of result.transformNodes) this.nodes.set(node.name, node)
    for (const mesh of this.meshes) {
      // thin glasses rims throw ring shadows on the cheeks: they cast none, nor a monocle and its chain;
      // merged at export, those parts are the character's `_extras` mesh
      if (mesh.getTotalVertices() > 0 && !NO_SHADOW.test(mesh.name)) shadows.addShadowCaster(mesh, false)
      // a skinned mesh is culled by its rest-pose bounds: keep it drawn when a pose moves it past them
      if (mesh.skeleton) mesh.alwaysSelectAsActiveMesh = true
      const manager = mesh.morphTargetManager
      if (!manager) continue
      for (let i = 0; i < manager.numTargets; i++) this.targets.set(manager.getTarget(i).name, 0)
    }
    await this.scene.whenReadyAsync()
  }

  /** Ease the named shape key towards a weight (0 to 1); every other key eases back to 0. */
  setExpression(name: string, weight: number): void {
    if (name && !drivable(name)) throw new Error(`the game never drives the shape key ${name}`)
    this.wanted.clear()
    if (name) this.wanted.set(name, weight)
  }

  /** Frame the whole figure, or his face in close-up. */
  frame(kind: 'body' | 'face'): void {
    this.camera.setTarget(new Vector3(0, kind === 'face' ? 1.5 : 1.0, 0))
    this.camera.radius = kind === 'face' ? 1.3 : 4.2
  }

  /** Raise an arm out to the side by the given angle in radians (instant). */
  raiseArm(side: 'L' | 'R', angle: number): void {
    const node = this.nodes.get(`upper_arm.${side}`)
    if (!node) throw new Error(`no bone upper_arm.${side}`)
    node.rotationQuaternion ??= Quaternion.Identity()
    // the chef faces +z in the engine; Babylon is left-handed, so raising the left arm turns it negatively about z
    node.rotate(new Vector3(0, 0, 1), side === 'L' ? -angle : angle, Space.WORLD)
  }

  private update(dt: number): void {
    const step = Math.min(dt, 0.1)
    for (const mesh of this.meshes) {
      const manager = mesh.morphTargetManager
      if (!manager) continue
      for (let i = 0; i < manager.numTargets; i++) {
        const target = manager.getTarget(i)
        const goal = this.wanted.get(target.name) ?? 0
        target.influence += (goal - target.influence) * Math.min(1, step * 10)
      }
    }
  }

  report(): CharacterReport {
    const skinned = this.meshes.filter((m) => m.skeleton)
    const skeletons = new Set(skinned.map((m) => m.skeleton))
    return {
      meshes: this.meshes.filter((m) => m.getTotalVertices() > 0).length,
      skinned: skinned.length,
      skeletons: skeletons.size,
      bones: [...skeletons][0]?.bones.length ?? 0,
      morphTargets: [...this.targets.keys()],
      vertices: this.meshes.reduce((sum, m) => sum + m.getTotalVertices(), 0),
    }
  }

  dispose(): void {
    this.engine.stopRenderLoop()
    this.scene.dispose()
    this.engine.dispose()
  }
}
