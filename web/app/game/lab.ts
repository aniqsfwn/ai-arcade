// The character lab: the production character (same model, skeleton, clips, retarget output and Character class as
// the game) on a measured floor, with fixed review cameras, so posture, turns, walking, gaze, faces and hands can be
// checked from every side at full size. Development only (pages/lab/character.vue is hidden unless dev tools are on).
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { UniversalCamera } from '@babylonjs/core/Cameras/universalCamera'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { Character, type Clip, type Mood } from './character'
import { CharacterDebug } from './debugOverlay'
import { clampDelta } from './motion'

/** Review cameras: [position, target], for a 1.75 m character standing at the origin facing +Z. */
export const VIEWS = {
  front: [[0, 1.0, 3.4], [0, 0.9, 0]],
  side: [[3.4, 1.0, 0], [0, 0.9, 0]],
  back: [[0, 1.0, -3.4], [0, 0.9, 0]],
  three_quarter_front: [[2.4, 1.15, 2.4], [0, 0.9, 0]],
  three_quarter_back: [[2.4, 1.15, -2.4], [0, 0.9, 0]],
  waist_up: [[0.2, 1.4, 1.55], [0, 1.3, 0]],
  head: [[0.12, 1.62, 0.62], [0, 1.6, 0]],
  head_side: [[0.62, 1.6, 0.08], [0, 1.6, 0]],
  hands: [[0.25, 0.95, 0.85], [0, 0.88, 0]],
  wide: [[4.5, 1.6, 4.5], [0, 0.9, 0]],
} as const satisfies Record<string, readonly [readonly number[], readonly number[]]>
export type View = keyof typeof VIEWS

export class CharacterLab {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: UniversalCamera
  character!: Character
  private debug: CharacterDebug | null = null
  private look: Vector3 | null = null
  private lookAtCamera = false // follow the live camera, whichever view is set later
  private follow = false
  ready = false

  constructor(private readonly canvas: HTMLCanvasElement) {
    this.engine = new Engine(canvas, true, { stencil: true, preserveDrawingBuffer: true }, true)
    this.scene = new Scene(this.engine)
    this.scene.clearColor = new Color4(0.16, 0.17, 0.19, 1)
    this.scene.imageProcessingConfiguration.toneMappingEnabled = true
    this.scene.imageProcessingConfiguration.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES
    this.camera = new UniversalCamera('lab', new Vector3(0, 1, 3.4), this.scene)
    this.camera.fov = 0.75
    this.camera.minZ = 0.02
    const sky = new HemisphericLight('sky', new Vector3(0, 1, 0.2), this.scene)
    sky.intensity = 0.65
    sky.groundColor = new Color3(0.25, 0.22, 0.2)
    const key = new DirectionalLight('key', new Vector3(-0.5, -0.7, -0.6), this.scene)
    key.intensity = 1.6
    const rim = new DirectionalLight('rim', new Vector3(0.6, -0.3, 0.8), this.scene)
    rim.intensity = 0.7
    this.floor()
  }

  /** A floor with 10 cm squares and a heavier line every metre. */
  private floor() {
    const ground = CreateGround('floor', { width: 12, height: 12 }, this.scene)
    const texture = new DynamicTexture('grid', 1200, this.scene, true)
    const g = texture.getContext() as CanvasRenderingContext2D
    g.fillStyle = '#5b5852'
    g.fillRect(0, 0, 1200, 1200)
    for (let i = 0; i <= 120; i++) {
      g.strokeStyle = i % 10 === 0 ? 'rgba(20,20,20,0.75)' : 'rgba(30,30,30,0.25)'
      g.lineWidth = i % 10 === 0 ? 3 : 1
      g.beginPath(); g.moveTo(i * 10, 0); g.lineTo(i * 10, 1200); g.stroke()
      g.beginPath(); g.moveTo(0, i * 10); g.lineTo(1200, i * 10); g.stroke()
    }
    texture.update()
    const material = new StandardMaterial('floor', this.scene)
    material.diffuseTexture = texture
    material.specularColor = new Color3(0, 0, 0)
    ground.material = material
  }

  async start() {
    this.character = await Character.load(this.scene, 'graves', 'Arthur Graves', Vector3.Zero(), 0)
    this.character.lookAt(() => (this.lookAtCamera ? this.camera.position : this.look))
    this.scene.onAfterAnimationsObservable.add(() => this.character.lateUpdate(clampDelta(this.engine.getDeltaTime() / 1000)))
    this.setView('front')
    await this.scene.whenReadyAsync()
    this.engine.runRenderLoop(() => {
      const dt = clampDelta(this.engine.getDeltaTime() / 1000)
      this.character.update(dt)
      if (this.follow) {
        const p = this.character.root.position
        this.camera.setTarget(new Vector3(p.x, 0.9, p.z))
      }
      this.scene.render()
    })
    window.addEventListener('resize', this.resize)
    this.ready = true
  }

  private resize = () => this.engine.resize()

  setView(view: View, follow = false) {
    const [position, target] = VIEWS[view]
    this.camera.position.set(position[0]!, position[1]!, position[2]!)
    this.camera.setTarget(new Vector3(target[0]!, target[1]!, target[2]!))
    this.follow = follow
  }

  /** Puts him back at the origin, facing the front camera, standing idle and neutral. */
  reset() {
    this.character.resume()
    this.character.place(Vector3.Zero(), 0)
    this.character.play('idle')
    this.character.setMood('neutral')
    this.character.stopSpeaking()
    this.look = null
    this.lookAtCamera = false
  }

  /** Plays a clip from its first frame, so every review of it starts at the same moment. */
  play(clip: Clip) {
    this.character.resume()
    this.character.restart(clip)
    this.character.play(clip)
  }

  /** Holds the walk at a phase of the stride (0 to 1) for frame-by-frame review. */
  holdWalk(phase: number) {
    this.character.place(Vector3.Zero(), 0)
    this.character.holdWalk(phase)
  }

  mood(mood: Mood) {
    this.character.setMood(mood)
  }

  /** Where he looks: the front camera's eye, a direction (his left, right, up, down), or nothing. */
  lookAt(where: 'camera' | 'left' | 'right' | 'up' | 'down' | 'none') {
    const p = this.character.root.position
    const at: Record<string, Vector3 | null> = {
      camera: this.camera.position.clone(), none: null,
      left: p.add(new Vector3(-2.2, 1.55, 1.6)), right: p.add(new Vector3(2.2, 1.55, 1.6)),
      up: p.add(new Vector3(0, 3.2, 2)), down: p.add(new Vector3(0, 0.1, 1.2)),
    }
    this.look = at[where] ?? null
    this.lookAtCamera = where === 'camera'
  }

  /** Turns on the spot to face `degrees` from +Z (clockwise seen from above is to his right). */
  turn(degrees: number) {
    const p = this.character.root.position
    const a = (degrees * Math.PI) / 180
    this.character.face(p.add(new Vector3(Math.sin(a) * 3, 0, Math.cos(a) * 3)))
  }

  walk(from: [number, number], to: [number, number]) {
    const start = new Vector3(from[0], 0, from[1])
    this.character.resume()
    this.character.place(start, Math.atan2(to[0] - from[0], to[1] - from[1]))
    this.character.restart('walk') // every walk starts at the same point of the stride
    this.character.play('idle')
    this.character.walkTo([new Vector3(to[0], 0, to[1])])
  }

  speak(text: string) {
    for (const word of text.split(/\s+/)) if (word) this.character.speakWord(word)
  }

  react() {
    this.character.react('surprised')
  }

  setDebug(on: boolean) {
    if (on && !this.debug) this.debug = new CharacterDebug(this.scene, this.character)
    if (!on && this.debug) {
      this.debug.dispose()
      this.debug = null
    }
  }

  /**
   * For the walk review: samples both balls of the feet for `seconds` and returns, for every sample while a ball of the
   * foot is on the floor (below 1.5 cm), how far it has slid since that contact began, in centimetres.
   */
  async footSlide(seconds: number): Promise<number[]> {
    const nodes = this.character.root.getDescendants(false) as import('@babylonjs/core/Meshes/transformNode').TransformNode[]
    const feet = ['ball_l', 'ball_r'].map((n) => nodes.find((x) => x.name === n)!)
    const contacts: number[] = []
    const open: (Vector3 | null)[] = [null, null]
    const end = performance.now() + seconds * 1000
    while (performance.now() < end) {
      await new Promise((resolve) => requestAnimationFrame(resolve))
      this.character.debugBody() // fresh world matrices for the whole skeleton
      feet.forEach((foot, i) => {
        const p = foot.absolutePosition.clone()
        if (p.y < 0.015) { // on the floor: the ball of the foot rests at about 0.009 m
          if (!open[i]) open[i] = p
          else contacts.push(Math.hypot(p.x - open[i]!.x, p.z - open[i]!.z) * 100)
        } else open[i] = null
      })
    }
    return contacts
  }

  /**
   * For gaze tests, computed here from the skin's own data rather than from the character's stored face direction:
   * the angle in degrees between where the face points (bind-pose eyes minus head joint, horizontal part, carried by
   * the head bone's current world matrix) and `point`, plus the face's elevation (degrees above level).
   */
  faceCheck(point: Vector3) {
    const eyes = this.character.meshes.find((m) => m.name.includes('low-poly'))!
    const bone = eyes.skeleton!.bones.find((b) => b.name === 'head')!
    const bindHead = bone.getAbsoluteInverseBindMatrix().clone().invert().getTranslation()
    const toEyes = eyes.getBoundingInfo().boundingBox.center.subtract(bindHead)
    const level = new Vector3(toEyes.x, 0, toEyes.z)
    this.character.debugBody() // fresh world matrices
    const head = (this.character.root.getDescendants(false) as import('@babylonjs/core/Meshes/transformNode').TransformNode[]).find((n) => n.name === 'head')!
    const face = Vector3.TransformNormal(Vector3.TransformNormal(level, bone.getAbsoluteInverseBindMatrix()), head.getWorldMatrix()).normalize()
    const to = point.subtract(head.absolutePosition).normalize()
    const angle = (Math.acos(Math.max(-1, Math.min(1, Vector3.Dot(face, to)))) * 180) / Math.PI
    return { angle: Math.round(angle * 10) / 10, elevation: Math.round((Math.asin(face.y) * 180) / Math.PI * 10) / 10,
      side: Math.round((Math.atan2(face.x, face.z) * 180) / Math.PI) }
  }

  /** The point a lookAt() direction names (for tests). */
  lookPoint(where: 'camera' | 'left' | 'right' | 'up' | 'down'): Vector3 {
    this.lookAt(where)
    return where === 'camera' ? this.camera.position.clone() : this.look!.clone()
  }

  state() {
    return { ...this.character.debugState(), body: this.character.debugBody(), walking: this.character.walking }
  }

  dispose() {
    window.removeEventListener('resize', this.resize)
    this.debug?.dispose()
    this.engine.dispose()
  }
}
