// The Fridge Wars cast on the set: each character loaded once (merged at export), its clips from Blender
// (art/kitchen/clips.py) played as animation groups, face states eased on the face's morph targets, a blink every few
// seconds and a slow breath, head turns on top of the clip, a cartoon mouth while a character's line is on screen,
// and a squash-and-stretch take on a strong reaction. The characters cast the key light's shadows but receive none,
// so no shadow-map smudges gather on their faces.
//
// The animation rules that hold here: clips cross-fade
// by ramping each group's weight by dt / fadeSeconds (never enableBlending, whose speed depends on the frame rate);
// every hand-written motion runs on delta time with exponential smoothing; code writes to the TransformNodes linked to
// the bones, after the animations, as final = animated base * offset, from a stored base so nothing drifts when a
// clip pauses or fades out.
import type { Scene } from '@babylonjs/core/scene'
import { Quaternion, Vector3 } from '@babylonjs/core/Maths/math.vector'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import type { AnimationGroup } from '@babylonjs/core/Animations/animationGroup'
import type { MorphTarget } from '@babylonjs/core/Morph/morphTarget'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import '@babylonjs/core/Animations/animatable'
import '@babylonjs/core/Morph/morphTargetManager'
import { NO_SHADOW } from './cast'
import { springUnder, type Spring } from './springs'

export const STATES = ['neutral', 'happy', 'curious', 'confident', 'suspicious', 'disappointed', 'surprised',
  'excited', 'frustrated', 'thinking'] as const
export type FaceState = (typeof STATES)[number]

export interface Placement {
  position: Vector3
  yaw: number
}

export class CastMember {
  readonly root: TransformNode
  readonly nodes = new Map<string, TransformNode>()
  readonly meshes: AbstractMesh[] = []
  private groups = new Map<string, AnimationGroup>()
  /** The clip being faded in (weight rising to 1) and every clip still fading out, with its weight now. */
  private playing: AnimationGroup | null = null
  private weights = new Map<AnimationGroup, number>()
  private fadeSeconds = 0.25
  private targets = new Map<string, MorphTarget>()
  private face: FaceState = 'neutral'
  private faceWeight = 0
  private faceGoal = new Map<string, number>()
  private blink = { next: 1 + Math.random() * 3, t: -1 }
  private breathT = Math.random() * 4
  /** The animated pose of the nodes code turns, and what code last wrote to them (see afterAnimations). */
  private base = new Map<string, Quaternion>()
  private written = new Map<string, Quaternion>()
  /** The mouth while a line is on screen: seconds left, the shape held now and for how long. */
  private talk = { left: 0, shape: '', hold: 0 }
  private mouth = new Map<string, number>()
  /** The take: a spring on the root's vertical scale (stretch above 0, squash below), volume kept. */
  private take: Spring = { x: 0, v: 0 }
  /** Extra head rotation on top of the clip (radians: yaw left-right, pitch down, roll), eased by the caller. */
  headYaw = 0
  headPitch = 0
  headRoll = 0
  /** What the character holds, from its file: prop_knife, prop_fork... each under a hand's socket bone. */
  readonly props = new Map<string, AbstractMesh>()
  /** How far the upper lids are held open at rest (the face's eyeWide keys), so a lid covers at most about 15 percent
   * of the iris; judged in close-ups. */
  lidOpen = 0
  /** A point to look at (the camera, another judge), or null: the head turns towards it, on top of the clip. */
  aim: Vector3 | null = null
  private aimYaw = 0
  private aimPitch = 0
  private chewLeft = 0
  private keyGoal = new Map<string, number>()
  private keyNow = new Map<string, number>()
  /** Scales every take (1 normally; lower when the player asks for less motion). */
  motionScale = 1

  private constructor(readonly who: string, scene: Scene) {
    this.root = new TransformNode(`cast_${who}`, scene)
  }

  static async load(scene: Scene, who: string, url: string, at: Placement, shadows: ShadowGenerator):
  Promise<CastMember> {
    const member = new CastMember(who, scene)
    const result = await ImportMeshAsync(url, scene)
    result.meshes[0]!.parent = member.root
    for (const node of result.transformNodes) member.nodes.set(node.name, node)
    for (const group of result.animationGroups) {
      group.stop()
      member.groups.set(group.name, group)
    }
    for (const mesh of result.meshes) {
      if (mesh.getTotalVertices() === 0) continue
      if (mesh.name.startsWith('prop_')) {           // hidden until the show puts it in the hand
        member.props.set(mesh.name.slice('prop_'.length), mesh)
        mesh.setEnabled(false)
      }
      mesh.isPickable = false
      mesh.receiveShadows = false              // no shadow-map smudges on faces: the light alone shapes them
      if (!NO_SHADOW.test(mesh.name)) shadows.addShadowCaster(mesh, false)
      if (mesh.skeleton) mesh.alwaysSelectAsActiveMesh = true
      member.meshes.push(mesh)
      const manager = mesh.morphTargetManager
      if (!manager) continue
      for (let i = 0; i < manager.numTargets; i++) member.targets.set(manager.getTarget(i).name, manager.getTarget(i))
    }
    member.root.position.copyFrom(at.position)
    member.root.rotation.y = at.yaw
    member.play('idle', 0)
    scene.onAfterAnimationsObservable.add(() => member.afterAnimations())
    return member
  }

  /** Cross-fade to a clip from Blender on a loop (the idle if there is no such clip). Both clips play during the
   * fade; their weights are ramped in update() by dt / fadeSeconds, so a fade takes the same time at any frame rate. */
  play(name: string, fadeSeconds = 0.25, once = false): void {
    const group = this.groups.get(name) ?? this.groups.get('idle') ?? null
    if (!group || group === this.playing) return
    if (!group.isPlaying) group.start(true, 1.0)
    else if (once) group.goToFrame(group.from)
    if (once) {
      // played once: when it comes round to its start (its last pose is the idle's), cross-fade back to the idle
      group.onAnimationGroupLoopObservable.addOnce(() => {
        if (this.playing === group) this.play('idle', 0.3)
      })
    }
    if (!this.weights.has(group)) this.weights.set(group, 0)
    this.playing = group
    this.fadeSeconds = fadeSeconds
    if (fadeSeconds <= 0) {
      for (const g of this.weights.keys()) if (g !== group) g.stop()
      this.weights.clear()
      this.weights.set(group, 1)
    }
    for (const [g, w] of this.weights) g.setWeightForAllAnimatables(w)
  }

  get clip(): string {
    return this.playing?.name ?? ''
  }

  /** The mouth shape held now ('' at rest), for tests. */
  get mouthShape(): string {
    return this.talk.shape
  }

  /** The node of a bone or socket from Blender (a socket carries what the character holds). */
  node(name: string): TransformNode | null {
    return this.nodes.get(name) ?? null
  }

  /** Ease towards one of the ten face states (neutral eases every state out). */
  setFace(state: FaceState, weight = 1): void {
    this.face = state
    this.faceWeight = weight
  }

  /** A short chew after a bite: the mouth closing and opening quickly for `seconds`. */
  chew(seconds: number): void {
    this.chewLeft = seconds
  }

  /** Extra face keys eased towards these weights (a pressed mouth...); every other extra key eases back to 0. */
  setKeys(goals: Record<string, number>): void {
    for (const name of this.keyGoal.keys()) this.keyGoal.set(name, 0)
    for (const [name, w] of Object.entries(goals)) this.keyGoal.set(name, w)
  }

  /** Move the mouth for a line on screen: about `seconds` of cartoon talk, then rest. */
  say(seconds: number): void {
    this.talk.left = Math.max(this.talk.left, seconds)
  }

  /** A squash-and-stretch take on a reaction: +1 springs up into a stretch, -1 settles into a squash. */
  react(amount: number): void {
    this.take.v += TAKE.impulse * amount * this.motionScale
  }

  /** The world position of a bone (a hand, the head), for props that follow it. */
  at(bone: string): Vector3 {
    const node = this.nodes.get(bone)
    return node ? node.getAbsolutePosition().clone() : this.root.position.clone()
  }

  update(rawDt: number, reduceMotion: boolean): void {
    const dt = Math.min(rawDt, 1 / 15)
    this.updateWeights(dt)
    const k = 1 - Math.exp(-(reduceMotion ? 20 : 8) * dt)
    for (const name of STATES) {
      if (name === 'neutral') continue
      const goal = name === this.face ? this.faceWeight : 0
      const target = this.targets.get(name)
      if (!target) continue
      const now = this.faceGoal.get(name) ?? 0
      const next = now + (goal - now) * k
      this.faceGoal.set(name, next)
      target.influence = next
    }
    this.blink.next -= dt
    if (this.blink.next <= 0) {
      this.blink.t = 0
      this.blink.next = 2.5 + Math.random() * 3
    }
    let w = 0
    if (this.blink.t >= 0) {
      this.blink.t += dt
      w = this.blink.t < 0.07 ? this.blink.t / 0.07 : Math.max(0, 1 - (this.blink.t - 0.07) / 0.12)
      if (this.blink.t > 0.2) this.blink.t = -1
    }
    for (const side of ['eyeBlinkLeft', 'eyeBlinkRight']) {
      const target = this.targets.get(side)
      if (target) target.influence = w
    }
    // the lids held open at rest, closing with the blink
    for (const side of ['eyeWideLeft', 'eyeWideRight']) {
      const target = this.targets.get(side)
      if (target) target.influence = this.lidOpen * (1 - w)
    }
    for (const [name, goal] of this.keyGoal) {
      const target = this.targets.get(name)
      const now = this.keyNow.get(name) ?? 0
      const next = now + (goal - now) * k
      this.keyNow.set(name, next)
      if (target) target.influence = next
    }
    this.updateMouth(dt)
    this.updateAim(dt)
    springUnder(this.take, 0, TAKE.hz, reduceMotion ? 1 : TAKE.zeta, dt)
    const sy = 1 + Math.max(-TAKE.most, Math.min(TAKE.most, this.take.x))
    const side = 1 / Math.sqrt(sy)
    this.root.scaling.set(side, sy, side)
    this.breathT += dt
  }

  /** Turn the head towards `aim` by feedback on where the eyes look now (the eye bone's +y is the gaze, as built),
   * so the rig's axis conventions never matter: each frame the head turn moves a share of the remaining error, on
   * delta time, within a natural range. With no aim the turn eases back to the clip's own. */
  private updateAim(dt: number): void {
    const k = 1 - Math.exp(-6 * dt)
    const eye = this.nodes.get('eye.L')
    if (!this.aim || !eye) {
      this.aimYaw += (0 - this.aimYaw) * k
      this.aimPitch += (0 - this.aimPitch) * k
      return
    }
    const gaze = Vector3.TransformNormal(Vector3.Up(), eye.getWorldMatrix()).normalize()
    const want = this.aim.subtract(eye.getAbsolutePosition()).normalize()
    const yawErr = Math.atan2(want.x, want.z) - Math.atan2(gaze.x, gaze.z)
    const wrapped = Math.atan2(Math.sin(yawErr), Math.cos(yawErr))
    const pitchErr = Math.asin(Math.max(-1, Math.min(1, gaze.y))) - Math.asin(Math.max(-1, Math.min(1, want.y)))
    this.aimYaw = Math.max(-1.0, Math.min(1.0, this.aimYaw + AIM.yaw * wrapped * k))
    this.aimPitch = Math.max(-0.45, Math.min(0.45, this.aimPitch + AIM.pitch * pitchErr * k))
  }

  /** Where the eyes look and how far off the aim they are (degrees), for tests. */
  get gazeError(): number | null {
    const eye = this.nodes.get('eye.L')
    if (!this.aim || !eye) return null
    const gaze = Vector3.TransformNormal(Vector3.Up(), eye.getWorldMatrix()).normalize()
    const want = this.aim.subtract(eye.getAbsolutePosition()).normalize()
    return Math.round(Math.acos(Math.max(-1, Math.min(1, Vector3.Dot(gaze, want)))) * 180 / Math.PI)
  }

  /** The clip being played rises to weight 1 and every other falls, keeping the sum at 1; a clip at 0 stops. */
  private updateWeights(dt: number): void {
    const target = this.playing
    if (!target || this.weights.size < 2) return
    const rise = this.fadeSeconds > 0 ? dt / this.fadeSeconds : 1
    const now = Math.min(1, (this.weights.get(target) ?? 0) + rise)
    const others = [...this.weights].filter(([g]) => g !== target)
    const before = others.reduce((sum, [, w]) => sum + w, 0)
    this.weights.set(target, now)
    for (const [g, w] of others) {
      const next = before > 0 ? (w / before) * (1 - now) : 0
      if (next <= 1e-3) {
        g.stop()
        this.weights.delete(g)
      } else {
        this.weights.set(g, next)
      }
    }
    for (const [g, weight] of this.weights) g.setWeightForAllAnimatables(weight)
  }

  /** About six cartoon mouth shapes (the face's five visemes and rest), each held 80 to 140 ms with a fast blend
   * between, open shapes most often and a closed one now and then; at the end of the line the mouth rests. */
  private updateMouth(dt: number): void {
    if (this.chewLeft > 0) {
      // chewing: closed and half open in turn, about seven times a second
      this.chewLeft -= dt
      this.talk.hold -= dt
      if (this.talk.hold <= 0) {
        this.talk.shape = this.talk.shape === 'viseme_BMP' ? 'viseme_AH' : 'viseme_BMP'
        this.talk.hold = 0.14
      }
      if (this.chewLeft <= 0) this.talk.shape = ''
    } else if (this.talk.left > 0) {
      this.talk.left -= dt
      this.talk.hold -= dt
      if (this.talk.hold <= 0) {
        const choices = MOUTH.filter((m) => m !== this.talk.shape)
        this.talk.shape = this.talk.left > 0 ? choices[Math.floor(Math.random() * choices.length)]! : ''
        this.talk.hold = 0.08 + Math.random() * 0.06
      }
    } else {
      this.talk.shape = ''
    }
    const k = 1 - Math.exp(-28 * dt)               // a blend of about 40 ms
    for (const shape of new Set(MOUTH)) {
      const goal = shape === this.talk.shape ? (MOUTH_WEIGHT[shape] ?? 1) * (this.chewLeft > 0 ? 0.55 : 1) : 0
      const next = (this.mouth.get(shape) ?? 0) + (goal - (this.mouth.get(shape) ?? 0)) * k
      this.mouth.set(shape, next)
      const target = this.targets.get(shape)
      if (target) target.influence = next
      // the face's correctives for a feeling and a talk shape together, weighted by the product of the two
      // (art/kitchen/face_rig.py; faceKeys.ts)
      for (const state of ['happy', 'frustrated']) {
        const corrective = this.targets.get(`corr_${state}_${shape.slice('viseme_'.length)}`)
        if (corrective) corrective.influence = (this.faceGoal.get(state) ?? 0) * next
      }
    }
  }

  /** After the clips have posed the bones: a slow breath in the spine and the head turn the show asks for, written
   * as final = animated base * offset. The base is what the animation wrote this frame; if a node still holds what
   * code wrote last frame, no clip wrote it, and the stored base is used again, so the offset never compounds. */
  private afterAnimations(): void {
    const breath = Quaternion.RotationAxis(new Vector3(1, 0, 0), 0.012 * Math.sin(this.breathT * Math.PI * 0.5))
    this.offset('spine', breath)
    const yaw = this.headYaw + this.aimYaw
    const pitch = this.headPitch + this.aimPitch
    const turn = yaw || pitch || this.headRoll ? Quaternion.RotationYawPitchRoll(yaw, pitch, this.headRoll) : null
    this.offset('head', turn)
  }

  private offset(name: string, offset: Quaternion | null): void {
    const node = this.nodes.get(name)
    if (!node?.rotationQuaternion) return
    const now = node.rotationQuaternion
    const wrote = this.written.get(name)
    if (!wrote || !now.equals(wrote) || !this.base.has(name)) this.base.set(name, now.clone())
    const final = offset ? this.base.get(name)!.multiply(offset) : this.base.get(name)!.clone()
    node.rotationQuaternion = final
    this.written.set(name, final.clone())
  }
}

/** The take's spring (starting values, not sourced; Fridge Wars' range is 15 to 25 percent squash and an
 * under-damped spring at 3 to 5 Hz with a damping ratio of 0.25 to 0.5): judged in the saved pictures. */
const TAKE = { hz: 3.5, zeta: 0.35, impulse: 7.6, most: 0.25 }
/** Which way a head turn moves the gaze (measured in the engine: the sign of the head's yaw and pitch against the
 * world's); the aim feedback multiplies its correction by these. */
const AIM = { yaw: 1, pitch: 1 }
/** The talking mouth: open shapes twice as often as the closed one; the wide-open and the round shapes at full weight
 * (a cartoon mouth exaggerates those two), the others a little less (judged in var/kitchen/shots/mouth-chef.png). */
const MOUTH = ['viseme_AH', 'viseme_EE', 'viseme_OO', 'viseme_AH', 'viseme_OO', 'viseme_BMP', 'viseme_FV']
const MOUTH_WEIGHT: Record<string, number> = { viseme_AH: 1, viseme_EE: 0.85, viseme_OO: 1, viseme_BMP: 1,
  viseme_FV: 0.85 }
