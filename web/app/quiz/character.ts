// One Quiz Showdown cast member in a Babylon scene: the exported model (web/public/assets/quiz/characters/<id>.glb)
// and its face sidecar (<id>.face.json, written by art/quiz/build_character.py). It owns everything that makes the
// character feel alive: the twelve expressions and the speech shapes blended over time, the head pose of each
// expression, eyes that turn towards a target with the lids following them, blinking at about 17 a minute at rest and
// 26 while talking, and arms relaxed down from the export's A-pose. The body's motion (idle, the hands on the podium,
// reactions and gestures) is body.ts, layered under the face. Used by the character lab and by the studio.
import type { Scene } from '@babylonjs/core/scene'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { Quaternion, Vector3 } from '@babylonjs/core/Maths/math.vector'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { MorphTarget } from '@babylonjs/core/Morph/morphTarget'
import type { AnimationGroup } from '@babylonjs/core/Animations/animationGroup'
import '@babylonjs/loaders/glTF'
import { Body, type Performance } from './body'

export type FaceSheet = {
  id: string
  name: string
  face_keys: string[]
  expressions: Record<string, Record<string, number>>
  visemes: Record<string, string>
  speech: Record<string, Record<string, Record<string, number>>>
  poses?: Record<string, { look?: [number, number], tilt?: number, nod?: number }>
  eyes: Record<'l' | 'r', { node: string, centre: number[], forward: number[] }>
  measure: Record<string, unknown>
}

const EYE_LIMIT = (22 * Math.PI) / 180 // furthest the eyes turn from straight ahead
const LID_FOLLOW = (16 * Math.PI) / 180 // eye pitch at which the lids have fully followed (eyeLookUp/Down at 1)
const DEG = Math.PI / 180
export const MOUTH_CLOSE_MAX = 0.6 // mouthClose is a corrective: above this it stretches the chin, so the game never drives it higher
const EXPRESSION_MS = 380
const VISEME_MS = 90 // blend into each mouth shape while talking
const TALK_CYCLE = ['AA', 'EE', 'PP', 'OO', 'AA', 'FF', 'EE', 'AA', 'PP', 'OO']

function easeInOut(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2
}

export class QuizCharacter {
  /** Parent of the whole model: move and turn this to place the character on the set. */
  readonly root: TransformNode
  sheet: FaceSheet | null = null
  meshes: AbstractMesh[] = []
  /** The character's facing in the scene (horizontal, unit length), measured from the head joint to the eyes. */
  forward = new Vector3(0, 0, 1)
  headNode: TransformNode | null = null
  testAction: AnimationGroup | null = null
  /** The body's motion; null until loaded. */
  body: Body | null = null
  blinking = true
  /** True while a speech shape is showing: blinks come more often when talking. */
  talking = false
  expression = 'neutral'
  private targets = new Map<string, MorphTarget>()
  private fromWeights = new Map<string, number>()
  private toWeights = new Map<string, number>()
  private blendStart = 0
  private blendMs = EXPRESSION_MS
  private talkUntil = 0
  private talkExpression = 'neutral'
  private nextViseme = 0
  private visemeIndex = 0
  private eyes: { node: TransformNode, rest: Quaternion, forward: Vector3 }[] = []
  private headRest: Quaternion | null = null
  private gaze: [number, number] | null = null // [towards the character's left, up] in degrees
  private lookTarget: Vector3 | null = null // null: the camera
  private lidFollow = { up: 0, down: 0 }
  private nextBlink = 2
  private blinkAt = -1
  /** While reading a question: far fewer blinks (a mean interval of about 9.5 s instead of 3.5 s). */
  reading = false
  private dart: [number, number] = [0, 0] // a small eye dart, [left, up] in degrees, held until the next one
  private nextDart = 0
  private lastUpdate = 0

  constructor(private readonly scene: Scene, readonly id: string) {
    this.root = new TransformNode(`${id}_place`, scene)
  }

  async load(): Promise<void> {
    const base = `/assets/quiz/characters/${this.id}`
    const [result, sheet] = await Promise.all([
      ImportMeshAsync(`${base}.glb`, this.scene),
      fetch(`${base}.face.json`).then((r) => r.json() as Promise<FaceSheet>),
    ])
    this.sheet = sheet
    this.meshes = result.meshes
    result.meshes[0]!.parent = this.root // the glTF __root__ (handedness conversion) under the placing node
    // the face test action (every shape in turn) would fight the expressions: it plays only on request
    this.testAction = result.animationGroups.find((g) => g.name === 'face_test') ?? null
    for (const group of result.animationGroups) group.stop()
    for (const mesh of result.meshes) {
      mesh.isPickable = false
      // skinned meshes keep their rest bounding box, so a posed character could be culled at the frame's edge
      mesh.alwaysSelectAsActiveMesh = true
      const manager = mesh.morphTargetManager
      if (!manager) continue
      for (let i = 0; i < manager.numTargets; i++) {
        const target = manager.getTarget(i)
        this.targets.set(target.name, target)
      }
    }
    const nodes = result.transformNodes
    this.headNode = nodes.find((n) => n.name === 'head') ?? null
    if (this.headNode) {
      this.headNode.rotationQuaternion ??= Quaternion.FromEulerVector(this.headNode.rotation)
      this.headRest = this.headNode.rotationQuaternion.clone()
    }
    for (const side of ['l', 'r'] as const) {
      const eye = result.meshes.find((m) => m.name.startsWith(sheet.eyes[side].node)) as AbstractMesh | undefined
      if (!eye) continue
      const f = sheet.eyes[side].forward // Blender axes: x left, y back, z up -> glTF: x, z, -y
      eye.rotationQuaternion ??= Quaternion.FromEulerVector(eye.rotation)
      this.eyes.push({ node: eye, rest: eye.rotationQuaternion.clone(), forward: new Vector3(f[0]!, f[2]!, -f[1]!) })
    }
    this.measureForward()
    this.relaxArms(nodes)
    this.applyWeights('neutral', sheet.expressions.neutral ?? {}, true)
    this.body = new Body(nodes, this.forward)
  }

  /** Rests the hands on the top of a podium (a drum at `centre` on the floor, top `height` high and `radius` across,
   * in front of the character where it stands now): each wrist a little inside the shoulders, as far ahead as a
   * comfortably bent arm reaches (80 % of its length from the shoulder) and never short of just inside the rim.
   * Returns how far each hand is from its point (metres), for tests. */
  restHandsOn(centre: Vector3, radius: number, height: number): Record<'l' | 'r', number> {
    if (!this.body) return { l: Infinity, r: Infinity }
    const f = this.measureForward()
    const left = Vector3.Cross(f, Vector3.Up()).normalize()
    const here = this.root.position.clone()
    const rim = Math.hypot(centre.x - here.x, centre.z - here.z) - radius + 0.05
    const wrist = height + 0.025
    const at = (side: 'l' | 'r') => {
      const arm = this.body!.arm(side)
      const sideways = left.scale(side === 'l' ? 0.16 : -0.16)
      let ahead = rim
      if (arm) {
        const drop = arm.shoulder.y - wrist
        const fromShoulder = Vector3.Dot(arm.shoulder.subtract(here), f) // the shoulder's own place ahead of the feet
        const reach = Math.sqrt(Math.max(0, (0.8 * arm.length) ** 2 - drop * drop - 0.02 ** 2))
        ahead = Math.max(rim, fromShoulder + reach)
      }
      return here.add(f.scale(ahead)).add(sideways).add(new Vector3(0, wrist, 0))
    }
    const errors = this.body.reach({ l: at('l'), r: at('r') })
    // and the hand-to-face poses for think and groan, from this same stance
    this.handPoseErrors = this.body.solveHandPoses(this.headNode!.getAbsolutePosition().clone(), f)
    return errors
  }

  /** How far each hand-to-face pose's wrist ended from its point (metres), for tests. */
  handPoseErrors: Record<string, number> = {}

  /** A body performance: buzz, think, cheer, groan (contestants), welcome, present (the host). */
  perform(name: Performance, options: { hold?: number, side?: 1 | -1, towards?: Vector3 } = {}): void {
    let side = options.side
    if (!side && name === 'cheer') { // a one-armed cheer uses the arm on the side away from the stage centre
      const left = Vector3.Cross(this.forward, Vector3.Up()).normalize()
      side = Vector3.Dot(this.root.position.scale(-1), left) >= 0 ? -1 : 1
    }
    if (!side && options.towards) {
      const left = Vector3.Cross(this.forward, Vector3.Up()).normalize()
      side = Vector3.Dot(options.towards.subtract(this.root.position), left) >= 0 ? 1 : -1
    }
    this.body?.perform(name, { hold: options.hold, side: side ?? (Math.random() < 0.5 ? 1 : -1) })
  }

  /** The facing in the scene, from the head joint towards the eyes (call again after moving the root). */
  measureForward(): Vector3 {
    this.root.computeWorldMatrix(true)
    for (const node of this.root.getDescendants(false)) (node as TransformNode).computeWorldMatrix?.(true) // parents first
    const head = this.headNode!.getAbsolutePosition()
    const eyes = this.eyes.map((e) => e.node.getAbsolutePosition())
    const mid = eyes[0]!.add(eyes[1]!).scale(0.5)
    this.forward = mid.subtract(head)
    this.forward.y = 0
    this.forward.normalize()
    return this.forward
  }

  /** Stands the character at `position` on the floor, facing `facing` (a horizontal direction). */
  place(position: Vector3, facing: Vector3): void {
    const f = this.measureForward()
    const want = facing.clone()
    want.y = 0
    want.normalize()
    const turn = Math.atan2(want.x, want.z) - Math.atan2(f.x, f.z)
    this.root.rotation.y += turn
    this.root.position.copyFrom(position)
    this.measureForward()
  }

  private turning: { from: number, to: number, start: number, ms: number } | null = null

  /** Turns the whole character (about the vertical) to face a point over `seconds`, e.g. the host to the camera. */
  turnTo(point: Vector3, seconds = 0.8): void {
    const f = this.measureForward()
    const want = point.subtract(this.headPosition())
    want.y = 0
    if (want.lengthSquared() < 1e-6) return
    let delta = Math.atan2(want.x, want.z) - Math.atan2(f.x, f.z)
    delta = Math.atan2(Math.sin(delta), Math.cos(delta)) // the short way round
    this.turning = { from: this.root.rotation.y, to: this.root.rotation.y + delta, start: performance.now(), ms: seconds * 1000 }
    if (Math.abs(delta) > 17 * DEG) this.blinkNow() // head turns over about 17 degrees carry a blink (Evinger et al. 1994)
  }

  headPosition(): Vector3 {
    this.headNode!.computeWorldMatrix(true)
    return this.headNode!.getAbsolutePosition().clone()
  }

  /** Brings the arms down from the export's A-pose. The axis that lowers each hand is found from the rig itself. */
  private relaxArms(nodes: TransformNode[]): void {
    const find = (name: string) => nodes.find((n) => n.name === name)
    for (const side of ['l', 'r']) {
      const upper = find(`upperarm_${side}`)
      const hand = find(`hand_${side}`)
      if (!upper || !hand) continue
      upper.rotationQuaternion ??= Quaternion.FromEulerVector(upper.rotation)
      const rest = upper.rotationQuaternion.clone()
      let best: Quaternion | null = null
      let bestY = Infinity
      for (const axis of [Vector3.Right(), Vector3.Left(), Vector3.Forward(), Vector3.Backward()]) {
        upper.rotationQuaternion = rest.multiply(Quaternion.RotationAxis(axis, (40 * Math.PI) / 180))
        upper.computeWorldMatrix(true)
        hand.computeWorldMatrix(true)
        const p = hand.getAbsolutePosition()
        const away = Math.abs(Vector3.Dot(p.subtract(upper.getAbsolutePosition()), this.forward))
        const score = p.y + away * 0.5
        if (score < bestY) {
          bestY = score
          best = upper.rotationQuaternion.clone()
        }
      }
      upper.rotationQuaternion = best ?? rest
    }
  }

  /** Where the eyes look: 'camera' follows the active camera, a point is held, 'pose' keeps the expression's gaze. */
  lookAtPoint(target: Vector3 | 'camera'): void {
    this.gaze = null
    this.lookTarget = target === 'camera' ? null : target.clone()
  }

  /** Plays the exported test action that shows every face shape in turn. */
  playTest(): void {
    this.toWeights.clear()
    this.testAction?.start(false)
  }

  /** An expression with a speech mouth shape over it (PP, FF, EE, OO, AA): brows, lids and cheeks stay. */
  setSpeech(expression: string, viseme: string, instant = false): void {
    const weights = this.sheet?.speech[expression]?.[viseme]
    if (!weights) throw new Error(`no speech shape ${viseme} for ${expression}`)
    this.talking = true
    this.applyWeights(`${expression}+${viseme}`, weights, instant)
  }

  setExpression(name: string, instant = false): void {
    const weights = this.sheet?.expressions[name]
    if (!weights) throw new Error(`no expression ${name}`)
    this.talking = false
    this.applyWeights(name, weights, instant)
  }

  /** Gaze and head pose of an expression (from the face sidecar): eyes aimed, head rolled and tipped. */
  private applyPose(name: string): void {
    const pose = this.sheet?.poses?.[name.split('+')[0]!] ?? {}
    this.gaze = pose.look ?? null
    if (this.gaze) this.lookTarget = null
    const head = this.headNode
    if (!head || !this.headRest) return
    head.rotationQuaternion = this.headRest.clone()
    const left = Vector3.Cross(this.forward, Vector3.Up()).normalize() // the character's left (left-handed axes)
    // as in the Blender renders: tilt rolls the top of the head towards the character's left; nod tips the face up
    if (pose.tilt) this.turnNode(head, new Vector3(0, 0.2, 0), left, pose.tilt * DEG)
    if (pose.nod) this.turnNode(head, new Vector3(0, 0.2, 0), this.forward.scale(-1), pose.nod * DEG)
    this.body?.setBase('head', head.rotationQuaternion!)
  }

  /** Turns a node by angle about whichever of its local axes moves a probe point (offset above the node, in
   * world space) most in the wanted direction: the rig's own axes, found by trying them. */
  private turnNode(node: TransformNode, probeOffset: Vector3, wanted: Vector3, angle: number): void {
    const start = node.rotationQuaternion!.clone()
    const probe = () => {
      node.computeWorldMatrix(true)
      return Vector3.TransformCoordinates(probeOffset, node.getWorldMatrix().clone().setTranslation(Vector3.Zero()))
        .add(node.getAbsolutePosition())
    }
    const before = probe()
    let best = start
    let score = -Infinity
    for (const axis of [Vector3.Right(), Vector3.Left(), Vector3.Up(), Vector3.Down(), Vector3.Forward(), Vector3.Backward()]) {
      node.rotationQuaternion = start.multiply(Quaternion.RotationAxis(axis, Math.abs(angle)))
      const moved = Vector3.Dot(probe().subtract(before), wanted) * Math.sign(angle)
      if (moved > score) {
        score = moved
        best = node.rotationQuaternion.clone()
      }
    }
    node.rotationQuaternion = best
    node.computeWorldMatrix(true)
  }

  private applyWeights(name: string, weights: Record<string, number>, instant: boolean, ms = EXPRESSION_MS): void {
    this.testAction?.stop()
    if (name.split('+')[0] !== this.expression.split('+')[0] || !name.includes('+')) this.applyPose(name)
    this.expression = name
    this.fromWeights.clear()
    for (const [key, target] of this.targets) this.fromWeights.set(key, target.influence)
    this.toWeights = new Map(Object.entries(weights))
    this.blendStart = instant ? -1e9 : performance.now()
    this.blendMs = ms
  }

  /** Talks for a while: mouth shapes cycle over the expression (brows, lids and cheeks stay), then the plain
   * expression comes back. The cast's lines are captions, so this is the look of talking, not lip sync. */
  talkFor(seconds: number, expression = this.expression.split('+')[0]!): void {
    if (!this.sheet?.speech[expression]) expression = 'neutral'
    this.talkExpression = expression
    this.talkUntil = performance.now() + seconds * 1000
    this.nextViseme = 0
    this.talking = true
  }

  /** Starts a blink now (unless one is under way). */
  blinkNow(): void {
    if (this.blinkAt < 0) this.blinkAt = performance.now() / 1000
  }

  /** Ends the talking now (the voice finished before the estimate). */
  stopTalking(): void {
    if (this.talkUntil > 0) this.talkUntil = performance.now()
  }

  /** Someone else finished a sentence: listeners blink at the end of the speaker's sentences and now and then nod. */
  listen(): void {
    this.blinkNow()
    if (Math.random() < 0.5) this.body?.nod()
  }

  /** A new expression, ending any talking. */
  express(name: string): void {
    this.talkUntil = 0
    this.setExpression(name)
  }

  /** For tests: the morph influences currently applied. */
  influences(): Record<string, number> {
    return Object.fromEntries([...this.targets].map(([k, t]) => [k, Math.round(t.influence * 1000) / 1000]))
  }

  get morphTargets(): number {
    return this.targets.size
  }

  /** Once a frame, before rendering: face weights, blinks, eyes and lids. */
  update(cameraPosition: Vector3): void {
    if (!this.headNode) return
    const now = performance.now()
    const dt = this.lastUpdate ? Math.min(1 / 15, (now - this.lastUpdate) / 1000) : 0 // clamp tab-switch hitches
    this.lastUpdate = now
    if (this.turning) {
      const t = this.turning.ms <= 0 ? 1 : Math.min(1, (now - this.turning.start) / this.turning.ms)
      this.root.rotation.y = this.turning.from + (this.turning.to - this.turning.from) * (t * t * (3 - 2 * t))
      if (t >= 1) {
        this.turning = null
        this.measureForward()
      }
    }
    if (this.talkUntil > 0) {
      if (now >= this.talkUntil) {
        this.talkUntil = 0
        this.setExpression(this.talkExpression)
      } else if (now >= this.nextViseme) {
        const viseme = TALK_CYCLE[this.visemeIndex++ % TALK_CYCLE.length]!
        const weights = this.sheet?.speech[this.talkExpression]?.[viseme]
        if (weights) this.applyWeights(`${this.talkExpression}+${viseme}`, weights, false, VISEME_MS)
        this.nextViseme = now + 100 + Math.random() * 70
      }
    }
    const t = Math.min(1, (now - this.blendStart) / this.blendMs)
    const k = easeInOut(t)
    let blink = 0
    const seconds = now / 1000
    if (this.blinking) {
      if (seconds > this.nextBlink && this.blinkAt < 0) this.blinkAt = seconds
      if (this.blinkAt >= 0) {
        // close in 60 ms, stay closed 40 ms, open in 120 ms (starting values, not sourced; the skill's faces.md)
        const e = seconds - this.blinkAt
        blink = e < 0.06 ? e / 0.06 : e < 0.1 ? 1 : e < 0.22 ? 1 - easeInOut((e - 0.1) / 0.12) : 0
        if (e >= 0.22) {
          this.blinkAt = -1
          // about 17 blinks a minute at rest, 26 talking, about 6 reading (Bentivoglio et al. 1997: mean intervals
          // 3.5 s, 2.3 s and, for reading, 6 to 13 s); one in seven is a double blink
          this.nextBlink = Math.random() < 0.15 ? seconds + 0.12
            : seconds + (this.talking ? 1.4 + Math.random() * 1.8 : this.reading ? 6 + Math.random() * 7 : 2.3 + Math.random() * 2.4)
        }
      }
    }
    for (const [key, target] of this.targets) {
      if (this.testAction?.isPlaying) break
      const from = this.fromWeights.get(key) ?? 0
      const to = this.toWeights.get(key) ?? 0
      let value = from + (to - from) * k
      if (key === 'eyeBlinkLeft' || key === 'eyeBlinkRight') value = Math.max(value, blink)
      if (key.startsWith('eyeLookUp')) value = Math.max(value, this.lidFollow.up)
      if (key.startsWith('eyeLookDown')) value = Math.max(value, this.lidFollow.down)
      if (key === 'mouthClose') value = Math.min(value, MOUTH_CLOSE_MAX)
      target.influence = value
    }
    this.body?.update(this.talkUntil > 0, dt)
    const head = this.headNode.getAbsolutePosition().add(new Vector3(0, 0.07, 0))
    let lookTarget: Vector3
    const gaze = this.body?.gaze() ?? this.gaze // a performance's gaze leads its head (eyes first)
    if (gaze) {
      const [yaw, pitch] = gaze
      const left = Vector3.Cross(this.forward, Vector3.Up()).normalize() // yaw turns towards the character's left
      const dir = this.forward.scale(Math.cos(yaw * DEG)).add(left.scale(Math.sin(yaw * DEG)))
      dir.y = Math.tan(pitch * DEG)
      lookTarget = head.add(dir.normalize().scale(3))
    } else {
      lookTarget = this.lookTarget ?? cameraPosition
    }
    // small eye darts every 0.8 to 2.5 s, 2 to 5 degrees, no easing (starting values, not sourced): eyes held dead
    // still on a point read as lifeless
    if (!this.blinking) this.dart = [0, 0] // pictures and tests that hold the face still hold the eyes still too
    else if (seconds > this.nextDart) {
      const side = Math.random() < 0.5 ? -1 : 1
      this.dart = [side * (2 + Math.random() * 3), (Math.random() - 0.5) * 4]
      this.nextDart = seconds + 0.8 + Math.random() * 1.7
    }
    {
      const to = lookTarget.subtract(head)
      const dist = to.length()
      const across = Vector3.Cross(to, Vector3.Up()).normalize()
      const upward = Vector3.Cross(across, to).normalize()
      lookTarget = lookTarget.add(across.scale(dist * Math.tan(this.dart[0] * DEG))).add(upward.scale(dist * Math.tan(this.dart[1] * DEG)))
    }
    let elevation = 0
    for (const eye of this.eyes) {
      const parent = eye.node.parent as TransformNode
      const centre = eye.node.getAbsolutePosition()
      const wanted = lookTarget.subtract(centre).normalize()
      // into the parent's space; clamp to the eye's range around its rest direction
      const inv = parent.getWorldMatrix().clone().invert()
      const local = Vector3.TransformNormal(wanted, inv).normalize()
      const restDir = new Vector3()
      eye.forward.rotateByQuaternionToRef(eye.rest, restDir)
      restDir.normalize()
      const angle = Math.acos(Math.min(1, Math.max(-1, Vector3.Dot(restDir, local))))
      const axis = Vector3.Cross(restDir, local)
      if (axis.lengthSquared() < 1e-10) {
        eye.node.rotationQuaternion = eye.rest.clone()
        continue
      }
      const turn = Quaternion.RotationAxis(axis.normalize(), Math.min(angle, EYE_LIMIT))
      eye.node.rotationQuaternion = turn.multiply(eye.rest)
      // the head joint's local y runs up the head: the gaze's elevation against the rest direction
      elevation += (Math.asin(Math.max(-1, Math.min(1, local.y))) - Math.asin(Math.max(-1, Math.min(1, restDir.y)))) / 2
    }
    // the lids follow the eyes: up to the full eyeLookUp/Down shapes at LID_FOLLOW of pitch
    this.lidFollow.up = Math.max(0, Math.min(1, elevation / LID_FOLLOW))
    this.lidFollow.down = Math.max(0, Math.min(1, -elevation / LID_FOLLOW))
  }
}
