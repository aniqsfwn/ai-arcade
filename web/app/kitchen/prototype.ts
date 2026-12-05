// Fridge Wars phase 2 prototype: one cooking station, the hero ingredient, the fridge close-up, one camera rig and
// one lighting setup. Used to judge proportions, materials, light and camera against the art direction. The set
// itself (lights, look, walls, station, fridge, food) is shared with the game in studioSet.ts. Every motion is
// delta-time based.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { ArcRotateCamera } from '@babylonjs/core/Cameras/arcRotateCamera'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import { FRIDGE_X, FRIDGE_Z, StudioSet, ease, lightAndLook, type Shot } from './studioSet'

export type ShotName = 'studio' | 'station' | 'ingredient' | 'fridge' | 'fridge_door'

const SHOTS: Record<ShotName, Shot> = {
  // elevated three-quarter view like the reference studio: about 28 degrees down, from the front-right
  studio: { target: new Vector3(-1.2, 0.8, 0), alpha: Math.PI / 2 - 0.62, beta: 1.08, radius: 7.8 },
  station: { target: new Vector3(-0.3, 1.0, 0), alpha: Math.PI / 2 - 0.42, beta: 1.02, radius: 3.3 },
  ingredient: { target: new Vector3(0, 1.0, 0), alpha: Math.PI / 2 - 0.35, beta: 0.95, radius: 0.85 },
  // the view the player picks ingredients from: the two bin shelves fill the frame
  fridge: { target: new Vector3(FRIDGE_X, 1.28, FRIDGE_Z + 0.1), alpha: Math.PI / 2, beta: 1.5, radius: 1.2 },
  fridge_door: { target: new Vector3(FRIDGE_X - 0.35, 1.15, FRIDGE_Z + 0.55), alpha: Math.PI / 2 - 0.55, beta: 1.38,
    radius: 2.5 },
}

export class KitchenPrototype {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: ArcRotateCamera
  private instrumentation: SceneInstrumentation
  private set: StudioSet
  private doorAngle = 0
  private doorTarget = 0
  private move: { from: Shot; to: Shot; t: number; duration: number } | null = null
  private frameTimes: number[] = []
  ready: Promise<void>

  constructor(canvas: HTMLCanvasElement) {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true, antialias: true })
    this.engine.setHardwareScalingLevel(1 / Math.min(window.devicePixelRatio || 1, 1.5))
    this.scene = new Scene(this.engine)
    const s = SHOTS.studio
    this.camera = new ArcRotateCamera('cam', s.alpha, s.beta, s.radius, s.target.clone(), this.scene)
    this.camera.fov = 0.72
    this.camera.minZ = 0.03
    this.camera.maxZ = 80
    this.instrumentation = new SceneInstrumentation(this.scene)
    this.instrumentation.captureFrameTime = true
    this.set = new StudioSet(this.scene, lightAndLook(this.scene, this.camera))
    this.ready = this.load()
    this.scene.onBeforeRenderObservable.add(() => this.update(this.engine.getDeltaTime() / 1000))
    this.engine.runRenderLoop(() => this.scene.render())
  }

  private async load(): Promise<void> {
    await this.set.load()
    const p = this.set.boardAt
    if (p) SHOTS.ingredient.target = new Vector3(p.x, p.y + 0.06, p.z)
    this.placeHero()
    this.setDoor(1, true)
    await this.scene.whenReadyAsync()
  }

  placeHero(): void {
    const p = this.set.boardAt
    if (!p) return
    this.set.placeInstance('tomato', new Vector3(p.x - 0.08, p.y + 0.04, p.z + 0.03), 0.4, 'hero_tomato')
    this.set.placeInstance('tomato', new Vector3(p.x + 0.04, p.y + 0.04, p.z - 0.06), 1.7, 'hero_tomato_2')
    this.set.placeInstance('lemon', new Vector3(p.x + 0.12, p.y + 0.035, p.z + 0.06), 0.9, 'hero_lemon')
    this.set.placeInstance('carrot', new Vector3(p.x - 0.02, p.y + 0.028, p.z + 0.1), 0.3, 'hero_carrot')
  }

  setDoor(open: number, instant = false): void {
    this.doorTarget = open
    if (instant) this.doorAngle = open
  }

  goTo(shot: ShotName, duration = 1.6): void {
    const c = this.camera
    const from: Shot = { target: c.target.clone(), alpha: c.alpha, beta: c.beta, radius: c.radius }
    this.move = { from, to: SHOTS[shot], t: 0, duration }
    if (duration <= 0) this.applyShot(SHOTS[shot])
  }

  private applyShot(s: Shot): void {
    this.camera.target.copyFrom(s.target)
    this.camera.alpha = s.alpha
    this.camera.beta = s.beta
    this.camera.radius = s.radius
    this.move = null
  }

  private update(dt: number): void {
    const step = Math.min(dt, 0.1)
    this.frameTimes.push(this.engine.getDeltaTime())
    if (this.frameTimes.length > 240) this.frameTimes.shift()
    if (this.move) {
      const m = this.move
      m.t += m.duration > 0 ? step / m.duration : 1
      const e = ease(Math.min(1, m.t))
      this.camera.target = Vector3.Lerp(m.from.target, m.to.target, e)
      this.camera.alpha = m.from.alpha + (m.to.alpha - m.from.alpha) * e
      this.camera.beta = m.from.beta + (m.to.beta - m.from.beta) * e
      this.camera.radius = m.from.radius + (m.to.radius - m.from.radius) * e
      if (m.t >= 1) this.move = null
    }
    const hinge = this.set.doorHinge
    if (hinge) {
      this.doorAngle += (this.doorTarget - this.doorAngle) * Math.min(1, step * 5)
      // 0 = closed, 1 = open at about 120 degrees
      hinge.rotationQuaternion = null
      hinge.rotation.y = this.doorAngle * (120 * Math.PI / 180)
    }
  }

  stats(): { fps: number; frameMs: number; p95Ms: number; drawCalls: number; meshes: number; vertices: number } {
    const sorted = [...this.frameTimes].sort((a, b) => a - b)
    const p95 = sorted[Math.floor(sorted.length * 0.95)] ?? 0
    return {
      fps: Math.round(this.engine.getFps()),
      frameMs: Math.round((sorted.reduce((a, b) => a + b, 0) / Math.max(1, sorted.length)) * 10) / 10,
      p95Ms: Math.round(p95 * 10) / 10,
      drawCalls: this.instrumentation.drawCallsCounter.current,
      meshes: this.scene.getActiveMeshes().length,
      vertices: this.scene.getTotalVertices(),
    }
  }

  dispose(): void {
    this.engine.stopRenderLoop()
    this.scene.dispose()
    this.engine.dispose()
  }
}
