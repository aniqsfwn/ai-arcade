// Quiz Showdown character lab (development only): one cast member under show-style light, with its face shapes,
// the twelve expressions, eyes that look at a target, blinking and a relaxed arm pose. Used to validate a character
// in the engine before it goes on the set. Playwright drives it through window.__quizLab. The character itself
// (face, eyes, blinks, pose) is QuizCharacter in character.ts, shared with the studio.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { UniversalCamera } from '@babylonjs/core/Cameras/universalCamera'
import { CreateDisc } from '@babylonjs/core/Meshes/Builders/discBuilder'
import { CreateTorus } from '@babylonjs/core/Meshes/Builders/torusBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import { QuizCharacter, type FaceSheet } from './character'
import { addShowLights, BACKGROUND } from './showLights'

export type View = 'face' | 'face_three_quarter' | 'body' | 'body_three_quarter' | 'podium_wide' | 'podium_question'
  | 'lineup' | 'lineup_three_quarter'

export class QuizCharacterLab {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: UniversalCamera
  readonly character: QuizCharacter
  ready: Promise<void>
  private instrumentation: SceneInstrumentation
  private rendered: number[] = [] // times of the frames drawn in the last second (the engine's own count includes skipped ones)

  constructor(canvas: HTMLCanvasElement, private readonly id = 'pip') {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true, antialias: true })
    this.scene = new Scene(this.engine)
    this.scene.clearColor = Color4.FromHexString(`${BACKGROUND}FF`)
    this.camera = new UniversalCamera('camera', new Vector3(0, 1.5, 3), this.scene)
    this.camera.minZ = 0.02
    this.camera.fov = 0.5
    this.instrumentation = new SceneInstrumentation(this.scene)
    this.instrumentation.captureFrameTime = true
    this.character = new QuizCharacter(this.scene, id)
    this.ready = this.load()
    this.scene.onBeforeRenderObservable.add(() => this.character.update(this.camera.position))
    // ?fps=60 caps the frame rate (headed test runs on the shared PC); without it the loop runs at the screen rate
    const cap = Number(new URLSearchParams(globalThis.location?.search ?? '').get('fps')) || 0
    let last = 0
    this.engine.runRenderLoop(() => {
      const now = performance.now()
      if (cap > 0 && now - last < 1000 / cap - 1) return
      last = now
      this.scene.render()
      this.rendered.push(now)
      while (this.rendered.length && this.rendered[0]! < now - 1000) this.rendered.shift()
    })
  }

  private async load(): Promise<void> {
    await this.character.load()
    this.scene.executeWhenReady(() => undefined)
    this.scene.render()
    this.lightAndStage()
    this.setView('face')
    this.lookAt('camera')
  }

  get sheet(): FaceSheet | null { return this.character.sheet }
  get blinking(): boolean { return this.character.blinking }
  set blinking(on: boolean) { this.character.blinking = on }
  get expression(): string { return this.character.expression }
  get testAction() { return this.character.testAction }

  private lightAndStage(): void {
    const scene = this.scene
    const head = this.character.headPosition()
    const f = this.character.forward
    addShowLights(scene, head, f)
    // a small show floor: dark glossy disc with a cyan ring, so the feet have something to stand on
    const floor = CreateDisc('floor', { radius: 2.2, tessellation: 96 }, scene)
    floor.rotation.x = Math.PI / 2
    floor.position.y = 0.001
    const floorMat = new PBRMaterial('floor', scene)
    floorMat.albedoColor = Color3.FromHexString('#0C0820')
    floorMat.metallic = 0
    floorMat.roughness = 0.6
    floorMat.specularIntensity = 0.3
    floor.material = floorMat
    // a stand-in podium in front of the character (1.05 m, the height in ART_DIRECTION), for the podium views
    const podium = CreateCylinder('podium', { height: 1.05, diameterTop: 0.78, diameterBottom: 0.9, tessellation: 48 }, scene)
    podium.position = new Vector3(head.x, 0.525, head.z).add(f.scale(0.5))
    const podiumMat = new PBRMaterial('podium', scene)
    podiumMat.albedoColor = Color3.FromHexString('#2A2740')
    podiumMat.metallic = 0.3
    podiumMat.roughness = 0.45
    podiumMat.emissiveColor = Color3.FromHexString('#1A0E06')
    podium.material = podiumMat
    const trim = CreateTorus('podium_trim', { diameter: 0.8, thickness: 0.03, tessellation: 64 }, scene)
    trim.position = podium.position.add(new Vector3(0, 0.5, 0))
    const trimMat = new StandardMaterial('trim', scene)
    trimMat.emissiveColor = Color3.FromHexString('#FF8A3D')
    trimMat.disableLighting = true
    trim.material = trimMat
    this.podiumMeshes = [podium, trim]
    const ring = CreateTorus('ring', { diameter: 2.6, thickness: 0.025, tessellation: 128 }, scene)
    ring.position.y = 0.005
    const ringMat = new StandardMaterial('ring', scene)
    ringMat.emissiveColor = Color3.FromHexString('#2DE2FF')
    ringMat.disableLighting = true
    ring.material = ringMat
  }

  private podiumMeshes: AbstractMesh[] = []
  private lookingAtCamera = true

  setView(view: View): void {
    // the stand-in podium is part of the show cameras only; the other views show the whole character
    for (const mesh of this.podiumMeshes) mesh.isVisible = view.startsWith('podium')
    const head = this.character.headPosition()
    const f = this.character.forward
    const right = Vector3.Cross(Vector3.Up(), f).normalize()
    const face = head.add(new Vector3(0, 0.07, 0)).add(f.scale(0.03))
    let eye: Vector3
    let target: Vector3
    let fov: number
    switch (view) {
      // faces with a long lens: a vertical field of 0.27 rad is about an 88 mm lens on a 35 mm camera
      case 'face':
        eye = face.add(f.scale(1.5)).add(new Vector3(0, 0.02, 0)); target = face.subtract(new Vector3(0, 0.035, 0)); fov = 0.27; break
      case 'face_three_quarter':
        eye = face.add(f.scale(1.2)).add(right.scale(0.88)).add(new Vector3(0, 0.06, 0)); target = face.subtract(new Vector3(0, 0.035, 0)); fov = 0.27; break
      case 'body':
        target = new Vector3(head.x, head.y * 0.52, head.z); eye = target.add(f.scale(4.6)).add(new Vector3(0, 0.15, 0)); fov = 0.42; break
      case 'body_three_quarter':
        target = new Vector3(head.x, head.y * 0.52, head.z); eye = target.add(f.scale(3.6)).add(right.scale(2.6)).add(new Vector3(0, 0.25, 0)); fov = 0.42; break
      // the planned show cameras (ART_DIRECTION sections 2 and 6), before the stage exists: the wide shot from just
      // behind and above the player's podium at the front edge of the 12 m stage, about 7.5 m from an AI contestant
      // and wide enough for all four podiums, the host and the main screen; the question shot higher and closer
      case 'podium_wide':
        target = new Vector3(head.x, 1.3, head.z); eye = target.add(f.scale(7.5)).add(right.scale(-1.0)).add(new Vector3(0, 0.75, 0)); fov = 0.8; break
      // fixed cameras that do not depend on the character, so two characters shot alone line up at the same scale
      case 'lineup':
        target = new Vector3(0, 0.95, 0); eye = target.add(f.scale(5.2)).add(new Vector3(0, 0.1, 0)); fov = 0.42; break
      case 'lineup_three_quarter':
        target = new Vector3(0, 0.95, 0); eye = target.add(f.scale(4.2)).add(right.scale(3.0)).add(new Vector3(0, 0.2, 0)); fov = 0.42; break
      case 'podium_question':
        target = new Vector3(head.x, 1.35, head.z); eye = target.add(f.scale(5.2)).add(right.scale(-0.7)).add(new Vector3(0, 1.0, 0)); fov = 0.62; break
    }
    this.camera.position.copyFrom(eye)
    this.camera.fov = fov
    this.camera.setTarget(target)
    if (this.lookingAtCamera) this.character.lookAtPoint('camera')
  }

  lookAt(where: 'camera' | 'left' | 'right' | 'up' | 'down' | 'ahead'): void {
    const head = this.character.headPosition().add(new Vector3(0, 0.07, 0))
    const f = this.character.forward
    const left = Vector3.Cross(f, Vector3.Up()).normalize() // the character's left (left-handed axes)
    this.lookingAtCamera = where === 'camera'
    const offsets: Record<string, Vector3> = {
      ahead: f.scale(3), left: f.scale(3).add(left.scale(1.6)), right: f.scale(3).subtract(left.scale(1.6)),
      up: f.scale(3).add(new Vector3(0, 1.3, 0)), down: f.scale(3).add(new Vector3(0, -1.2, 0)),
    }
    this.character.lookAtPoint(where === 'camera' ? 'camera' : head.add(offsets[where]!))
  }

  /** Plays the exported test action that shows every face shape in turn. */
  playTest(): void {
    this.character.playTest()
  }

  /** An expression with a speech mouth shape over it (PP, FF, EE, OO, AA): brows, lids and cheeks stay. */
  setSpeech(expression: string, viseme: string, instant = false): void {
    this.character.setSpeech(expression, viseme, instant)
  }

  setExpression(name: string, instant = false): void {
    this.character.setExpression(name, instant)
  }

  /** For tests: the morph influences currently applied. */
  influences(): Record<string, number> {
    return this.character.influences()
  }

  stats() {
    return {
      fps: this.rendered.length,
      frameMs: Math.round(this.instrumentation.frameTimeCounter.lastSecAverage * 100) / 100,
      drawCalls: (this.scene.getEngine() as Engine & { _drawCalls?: { current: number } })._drawCalls?.current ?? -1,
      meshes: this.scene.meshes.length,
      morphTargets: this.character.morphTargets,
      animations: this.scene.animationGroups.map((g) => g.name),
      expression: this.character.expression,
      measure: this.character.sheet?.measure,
    }
  }

  private saved = new Map<AbstractMesh, unknown>()

  /** Flat black character on white, to judge shapes and expressions by their outline. */
  setSilhouette(on: boolean): void {
    const black = this.scene.getMaterialByName('silhouette') as StandardMaterial | null
      ?? (() => {
        const m = new StandardMaterial('silhouette', this.scene)
        m.diffuseColor = Color3.Black()
        m.specularColor = Color3.Black()
        m.emissiveColor = Color3.Black()
        m.disableLighting = true
        return m
      })()
    for (const mesh of this.scene.meshes) {
      if (['floor', 'ring', 'podium', 'podium_trim'].includes(mesh.name)) {
        mesh.isVisible = !on
        continue
      }
      if (on) {
        if (!this.saved.has(mesh)) this.saved.set(mesh, mesh.material)
        mesh.material = black
      } else if (this.saved.has(mesh)) {
        mesh.material = this.saved.get(mesh) as typeof mesh.material
      }
    }
    if (!on) this.saved.clear()
    this.scene.clearColor = on ? new Color4(1, 1, 1, 1) : Color4.FromHexString(`${BACKGROUND}FF`)
  }

  dispose(): void {
    this.engine.stopRenderLoop()
    this.scene.dispose()
    this.engine.dispose()
  }
}
