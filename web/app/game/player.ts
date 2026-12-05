// First-person detective: collision capsule, mouse and keyboard look, smooth walking, gravity, restrained head bob.
import type { Scene } from '@babylonjs/core/scene'
import { UniversalCamera } from '@babylonjs/core/Cameras/universalCamera'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Ray } from '@babylonjs/core/Culling/ray'
import '@babylonjs/core/Collisions/collisionCoordinator' // side effect: enables moveWithCollisions
import { approach } from './motion'
import type { GameSettings } from './settings'

const EYE_HEIGHT = 1.65
const RADIUS = 0.3
const SPEED = { careful: 0.8, walk: 1.6, sprint: 2.9 } // metres per second
const ACCELERATE = 10
const DECELERATE = 14
const GRAVITY = -9.81
const TURN_SPEED = 2.2 // radians per second with the arrow keys
const PITCH_LIMIT = 1.35

export class Player {
  readonly body: Mesh
  readonly head: TransformNode
  readonly camera: UniversalCamera
  enabled = true
  private yaw = 0
  private pitch = 0
  private velocity = new Vector3()
  private fall = 0
  private keys = new Set<string>()
  private bobPhase = 0
  private crouch = 0 // metres the eyes are lowered (kneeling to examine something low)
  private lean = 0 // metres the head moves forward while kneeling (leaning in to look closely)
  private strideDistance = 0
  onStep: ((speed: number) => void) | null = null

  constructor(private readonly scene: Scene, private readonly canvas: HTMLCanvasElement,
              private settings: GameSettings, spawn: Vector3, facing: number) {
    // An invisible capsule the engine moves with collision and sliding along walls and furniture.
    this.body = new Mesh('player', scene)
    this.body.position.copyFrom(spawn)
    this.body.ellipsoid = new Vector3(RADIUS, EYE_HEIGHT / 2 + 0.05, RADIUS)
    this.body.ellipsoidOffset = new Vector3(0, EYE_HEIGHT / 2 + 0.05, 0)
    this.body.isPickable = false
    this.head = new TransformNode('head', scene)
    this.head.parent = this.body
    this.head.position.y = EYE_HEIGHT
    this.camera = new UniversalCamera('eye', Vector3.Zero(), scene)
    this.camera.parent = this.head
    this.camera.inputs.clear() // we drive the camera ourselves
    this.camera.minZ = 0.04
    this.camera.maxZ = 60
    this.camera.fov = (72 * Math.PI) / 180
    this.yaw = facing
    scene.activeCamera = this.camera
    scene.collisionsEnabled = true
    this.listen()
  }

  setSettings(settings: GameSettings) {
    this.settings = settings
  }

  get position(): Vector3 {
    return this.body.position
  }

  get forward(): Vector3 {
    return this.camera.getDirection(Vector3.Forward())
  }

  /**
   * Kneels (lowers the eyes by `metres`, eased) and leans the head `lean` metres forward; with 0 and 0, stands up
   * again. Only the view moves, not the body, so leaning in never walks the detective into anything.
   */
  setCrouch(metres: number, lean = 0) {
    this.crouch = metres
    this.lean = lean
  }

  /** Where the player is looking: yaw (turn) and pitch (positive looks down), in radians. */
  get view() {
    return { yaw: this.yaw, pitch: this.pitch }
  }

  /** Look in a direction, e.g. to restore a saved view. */
  face(yaw: number, pitch = 0) {
    this.yaw = yaw
    this.pitch = pitch
  }

  private listen() {
    const down = (e: KeyboardEvent) => {
      if (['KeyW', 'KeyA', 'KeyS', 'KeyD', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'ShiftLeft', 'ShiftRight',
        'ControlLeft', 'ControlRight', 'PageUp', 'PageDown'].includes(e.code)) {
        this.keys.add(e.code)
        if (this.enabled) e.preventDefault()
      }
    }
    const up = (e: KeyboardEvent) => this.keys.delete(e.code)
    const move = (e: MouseEvent) => {
      if (!this.enabled || document.pointerLockElement !== this.canvas) return
      const k = 0.0022 * this.settings.sensitivity
      this.yaw += e.movementX * k
      this.pitch += e.movementY * k * (this.settings.invertY ? -1 : 1)
      this.pitch = Math.max(-PITCH_LIMIT, Math.min(PITCH_LIMIT, this.pitch))
    }
    const blur = () => this.keys.clear()
    window.addEventListener('keydown', down)
    window.addEventListener('keyup', up)
    window.addEventListener('mousemove', move)
    window.addEventListener('blur', blur)
    this.scene.onDisposeObservable.add(() => {
      window.removeEventListener('keydown', down)
      window.removeEventListener('keyup', up)
      window.removeEventListener('mousemove', move)
      window.removeEventListener('blur', blur)
    })
  }

  private isGrounded(): boolean {
    const origin = this.body.position.add(new Vector3(0, 0.25, 0))
    const hit = this.scene.pickWithRay(new Ray(origin, Vector3.Down(), 0.4), (m) => m.checkCollisions && m !== this.body)
    return Boolean(hit?.hit)
  }

  update(dt: number) {
    const keys = this.keys
    if (this.enabled) {
      // Arrow keys turn and look, so the game is playable without a mouse.
      if (keys.has('ArrowLeft')) this.yaw -= TURN_SPEED * dt
      if (keys.has('ArrowRight')) this.yaw += TURN_SPEED * dt
      if (keys.has('PageUp')) this.pitch = Math.max(-PITCH_LIMIT, this.pitch - TURN_SPEED * 0.6 * dt)
      if (keys.has('PageDown')) this.pitch = Math.min(PITCH_LIMIT, this.pitch + TURN_SPEED * 0.6 * dt)
    }
    this.body.rotation.y = this.yaw
    this.head.rotation.x = this.pitch

    let forward = 0
    let strafe = 0
    if (this.enabled) {
      forward = (keys.has('KeyW') || keys.has('ArrowUp') ? 1 : 0) - (keys.has('KeyS') || keys.has('ArrowDown') ? 1 : 0)
      strafe = (keys.has('KeyD') ? 1 : 0) - (keys.has('KeyA') ? 1 : 0)
    }
    const pace = keys.has('ShiftLeft') || keys.has('ShiftRight') ? SPEED.sprint
      : keys.has('ControlLeft') || keys.has('ControlRight') ? SPEED.careful : SPEED.walk
    const length = Math.hypot(forward, strafe) || 1
    const sin = Math.sin(this.yaw)
    const cos = Math.cos(this.yaw)
    const targetX = ((forward * sin + strafe * cos) / length) * pace
    const targetZ = ((forward * cos - strafe * sin) / length) * pace
    const moving = forward !== 0 || strafe !== 0
    const lambda = moving ? ACCELERATE : DECELERATE
    this.velocity.x = approach(this.velocity.x, moving ? targetX : 0, lambda, dt)
    this.velocity.z = approach(this.velocity.z, moving ? targetZ : 0, lambda, dt)

    this.fall = this.isGrounded() ? Math.max(this.fall, -0.5) : this.fall + GRAVITY * dt
    const before = this.body.position.clone()
    this.body.moveWithCollisions(new Vector3(this.velocity.x * dt, this.fall * dt, this.velocity.z * dt))
    const travelled = Math.hypot(this.body.position.x - before.x, this.body.position.z - before.z)
    if (this.body.position.y - before.y > -0.0001 && this.fall < 0) this.fall = -0.5

    // Head bob only while walking, small enough not to cause nausea; none with reduced motion.
    const speed = travelled / Math.max(dt, 1e-4)
    if (speed > 0.2 && !this.settings.reduceMotion) {
      this.bobPhase += speed * dt * 2.4
      this.head.position.y = EYE_HEIGHT - this.crouch + Math.sin(this.bobPhase * 2) * 0.012
      this.head.position.x = Math.cos(this.bobPhase) * 0.006
    } else {
      this.head.position.y = approach(this.head.position.y, EYE_HEIGHT - this.crouch, 4, dt)
      this.head.position.x = approach(this.head.position.x, 0, 8, dt)
    }
    this.head.position.z = approach(this.head.position.z, this.lean, 4, dt)
    this.strideDistance += travelled
    if (this.strideDistance > 0.72) {
      this.strideDistance = 0
      this.onStep?.(speed)
    }
  }
}
