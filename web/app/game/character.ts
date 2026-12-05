// A suspect in the house: a rigged MakeHuman character with retargeted motion capture, blended animation layers,
// head-and-neck look-at, blinking, mood expressions and viseme lip movement while speaking.
import type { Scene } from '@babylonjs/core/scene'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { AnimationGroup } from '@babylonjs/core/Animations/animationGroup'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { MorphTarget } from '@babylonjs/core/Morph/morphTarget'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import { Matrix, Quaternion, Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import '@babylonjs/core/Animations/animatable'
import '@babylonjs/loaders/glTF'
import { approach } from './motion'
import { Detail, splitCopies } from './detail'

export type Clip = 'idle' | 'listen' | 'walk' | 'talk' | 'turn_left' | 'turn_right' | 'reach' | 'rom' // rom: the range-of-motion test, never played in a case
export type Mood = 'neutral' | 'wary' | 'nervous' | 'warm' | 'hostile' | 'frightened'

const WALK_SPEED = 0.82 // average of the walk's own speed curve; used only if the curve is missing
const TURN_SPEED = 2.4 // top speed, radians per second, when turning on the spot
const TURN_ACCEL = 8 // how quickly the turn speeds up and settles (per second)
const BREATHS_PER_MINUTE = 13
const EYE_RANGE = (28 * Math.PI) / 180 // the eyes take the last part of a look, up to this angle
const LOOK_RANGE = 6 // metres
const MAX_LOOK = (65 * Math.PI) / 180 // furthest the head turns left or right of the body
const MAX_NOD = (35 * Math.PI) / 180 // furthest it nods up or down

/** Mood expressions, as ARKit-style face unit weights (the same names the Blender build keeps). */
const EXPRESSIONS: Record<Mood, Record<string, number>> = {
  neutral: {},
  warm: { mouthSmileLeft: 0.35, mouthSmileRight: 0.35, cheekSquintLeft: 0.15, cheekSquintRight: 0.15 },
  wary: { browDownLeft: 0.25, browDownRight: 0.2, eyeSquintLeft: 0.2, eyeSquintRight: 0.2 },
  nervous: { browInnerUp: 0.45, mouthPressLeft: 0.3, mouthPressRight: 0.3, eyeWideLeft: 0.15, eyeWideRight: 0.15 },
  hostile: { browDownLeft: 0.7, browDownRight: 0.6, eyeSquintLeft: 0.45, eyeSquintRight: 0.4, noseSneerLeft: 0.25, mouthPressLeft: 0.4, mouthPressRight: 0.4 },
  frightened: { browInnerUp: 0.85, eyeWideLeft: 0.7, eyeWideRight: 0.7, mouthStretchLeft: 0.35, mouthStretchRight: 0.35, jawOpen: 0.12 },
}

/**
 * How far each mouth shape goes while speaking: the viseme's weight, the jaw, and the lip shapes the visemes lack
 * (mouthClose presses the lips together for B, M and P; mouthFunnel rounds them for O and U).
 */
const SPEECH: Record<string, { viseme: number; jaw: number; close?: number; funnel?: number }> = {
  // The open vowels' own shapes stretch the lips and bare the lower teeth: kept low, with the jaw doing the opening.
  viseme_aa: { viseme: 0.32, jaw: 0.2 },
  viseme_E: { viseme: 0.32, jaw: 0.13 },
  viseme_I: { viseme: 0.35, jaw: 0.07 },
  viseme_O: { viseme: 0.38, jaw: 0.12, funnel: 0.4 },
  viseme_U: { viseme: 0.38, jaw: 0.05, funnel: 0.5 },
  viseme_PP: { viseme: 0.55, jaw: 0, close: 0.3 },
  viseme_FF: { viseme: 0.5, jaw: 0.04 },
  default: { viseme: 0.4, jaw: 0.06 },
}
/** The jaw never opens further than this while he speaks: ordinary speech uses about a quarter of the jaw's range. */
const MAX_SPEECH_JAW = 0.25

/**
 * Hair and lash cards. glTF's cut-out at alpha 0.5 broke the lashes into black specks and left a hard ragged
 * hairline: cut lower (0.35) and blend what is left, with a depth pre-pass so the cards still hide what is behind
 * them in the right order. Lashes are a soft dark grey, not black.
 */
function softCards(material: PBRMaterial) {
  material.transparencyMode = PBRMaterial.PBRMATERIAL_ALPHATESTANDBLEND
  // The hair's front row fades to nothing through its vertex alpha (skin_paint._fade_hairline): cut low enough
  // that the fade shows, rather than ending in a hard line at the cut.
  material.alphaCutOff = /eyelash/i.test(material.name) ? 0.35 : 0.1
  material.useAlphaFromAlbedoTexture = true
  material.needDepthPrePass = true
  if (/eyelash/i.test(material.name)) material.albedoColor = new Color3(0.42, 0.4, 0.38)
}

/** Letters to Meta/Oculus visemes: a rough grapheme reading is enough for believable lip movement. */
function visemesFor(word: string): string[] {
  const out: string[] = []
  const w = word.toLowerCase().replace(/[^a-z']/g, '')
  for (let i = 0; i < w.length; i++) {
    const two = w.slice(i, i + 2)
    if (two === 'th') { out.push('viseme_TH'); i++; continue }
    if (two === 'ch' || two === 'sh') { out.push('viseme_CH'); i++; continue }
    const c = w[i]!
    if ('a'.includes(c)) out.push('viseme_aa')
    else if ('e'.includes(c)) out.push('viseme_E')
    else if ('iy'.includes(c)) out.push('viseme_I')
    else if ('o'.includes(c)) out.push('viseme_O')
    else if ('uw'.includes(c)) out.push('viseme_U')
    else if ('mbp'.includes(c)) out.push('viseme_PP')
    else if ('fv'.includes(c)) out.push('viseme_FF')
    else if ('tdl'.includes(c)) out.push('viseme_DD')
    else if ('n'.includes(c)) out.push('viseme_nn')
    else if ('kgqcx'.includes(c)) out.push('viseme_kk')
    else if ('szj'.includes(c)) out.push('viseme_SS')
    else if ('r'.includes(c)) out.push('viseme_RR')
  }
  return out
}

export class Character {
  readonly root: TransformNode
  private readonly clips = new Map<Clip, AnimationGroup>()
  private readonly weights = new Map<Clip, number>()
  private targets = new Map<string, MorphTarget[]>()
  private head: TransformNode | null = null
  private neck: TransformNode | null = null
  /** From this character's root down to the head, parents first: refreshed before reading the head's pose. */
  private headChain: TransformNode[] = []
  private faceForwardLocal = new Vector3(0, 0, 1)
  private desired: Clip = 'idle'
  private yaw = 0
  private targetYaw: number | null = null
  private path: Vector3[] = []
  private lookTarget: (() => Vector3 | null) | null = null
  private lookAmount = 0
  private mood: Mood = 'neutral'
  private faceWeights = new Map<string, number>()
  private nextBlink = 2
  private blink = 0
  private speech: { viseme: string; until: number }[] = []
  private speechClock = 0
  /** A mouth shape held for review pictures (debug only); null when speech drives the mouth. */
  private heldViseme: string | null = null
  /** Seconds the talking body language lasts after the last viseme, so short pauses between words do not drop it. */
  private talkHold = 0
  readonly meshes: AbstractMesh[]
  /** The lighter copies of the parts, drawn in their place from further away (detail.ts); nothing here drives them. */
  copies: AbstractMesh[] = []
  /**
   * Which version is drawn. Paired at load, so a copy is never drawn on its own; without the game's selector
   * (detail.ts installDetail) the full parts are always drawn. The lighter copy from 3.4 m, full again within 3.0 m:
   * always full in a conversation (2.6 m at most).
   */
  readonly detail = new Detail(() => this.position, 3.4, 3.0)

  private forwardOffset = 0 // the model's own facing, so yaw 0 means "facing +Z" in the room
  private turnVelocity = 0
  /** Root-motion speed through the walk cycle (metres per second per sampled frame), from motion_curves.py. */
  private walkSpeeds: number[] | null = null
  private faceUpLocal = new Vector3(0, 1, 0)
  private chest: TransformNode | null = null
  private waist: TransformNode | null = null
  /** Where the head is turned to (world direction), following the wanted direction smoothly. */
  private gazeDir: Vector3 | null = null
  /** A brief look away from the person being watched: seconds left, and the offset (yaw, pitch in radians). */
  private glance = { next: 3, left: 0, yaw: 0, pitch: 0 }
  private turned: { node: TransformNode; before: Quaternion; after: Quaternion }[] = []
  private lastTurn = 0 // the look's last turn about the vertical (radians, unclamped), to keep it on one side
  private appliedTurn = 0 // the turn the neck is making now (radians, within MAX_LOOK)
  private time = 0
  private reaction = 0 // seconds left of a surprised reaction
  private restartClip: Clip | null = null
  private constructor(readonly id: string, readonly name: string, meshes: AbstractMesh[], groups: AnimationGroup[],
                      private readonly scene: Scene) {
    this.meshes = meshes
    // The glTF __root__ carries the handedness conversion; position and turn a parent node instead.
    this.root = new TransformNode(`character-${id}`, scene)
    meshes[0]!.parent = this.root
    for (const group of groups) {
      group.stop()
      group.reset()
    }
    for (const mesh of meshes) {
      const manager = mesh.morphTargetManager
      if (!manager) continue
      for (let i = 0; i < manager.numTargets; i++) {
        const target = manager.getTarget(i)
        const list = this.targets.get(target.name) ?? []
        list.push(target)
        this.targets.set(target.name, list)
      }
    }
    const nodes = meshes[0]!.getDescendants(false).filter((n): n is TransformNode => n instanceof TransformNode)
    this.head = nodes.find((n) => n.name === 'head') ?? null
    this.neck = nodes.find((n) => n.name === 'neck_01') ?? null
    this.chest = nodes.find((n) => n.name === 'spine_03') ?? null
    this.waist = nodes.find((n) => n.name === 'spine_01') ?? null
    for (let node = this.head as TransformNode | null; node; node = node.parent as TransformNode | null) this.headChain.unshift(node)
    this.calibrate()
    for (const group of groups) {
      const clip = group.name as Clip
      this.clips.set(clip, group)
      // The glTF loader adds a key at time 0 copying the first one (at 1/30 s); playing from there held each loop
      // still for a key's time. Play from the first real key; the clips end on their first pose, so loops are seamless.
      const first = Math.min(...group.targetedAnimations.map((t) => {
        const keys = t.animation.getKeys()
        return keys.length > 1 && keys[0]!.frame === 0 ? keys[1]!.frame : keys[0]!.frame
      }))
      if (first > group.from && first < group.to) group.normalize(first, group.to)
      group.start(true, 1, group.from, group.to)
      group.setWeightForAllAnimatables(0)
      this.weights.set(clip, 0)
      if (clip === 'rom') group.pause() // the range-of-motion test plays only when a review holds it
    }
  }

  /**
   * In the bind pose, the face points from the head joint towards the eyes. That gives the model's facing (so yaw 0
   * can mean +Z in the room) and the face direction in the head's own frame (for look-at), whatever the rig's axes are.
   * Both come from the skin's bind data (the eye mesh's own vertices and the head bone's inverse bind matrix), never
   * from the animated pose: in a forward-leaning pose the head joint can sit in front of the bind-pose eyes.
   *
   * Bone nodes do not get fresh world matrices every frame (the skeleton reads their local values), so the chain is
   * computed parents first before any world-space reading. Directions are moved between frames with the full world
   * matrices, not decomposed rotations: the glTF root mirrors Z, which a rotation alone cannot express.
   */
  private calibrate() {
    const eyes = this.meshes.find((m) => m.name.includes('low-poly') || m.name.includes('high-poly'))
    const bone = eyes?.skeleton?.bones.find((b) => b.name === 'head')
    if (!eyes || !bone) return
    const toBone = bone.getAbsoluteInverseBindMatrix()
    const headBind = toBone.clone().invert().getTranslation()
    const forward = eyes.getBoundingInfo().boundingBox.center.subtract(headBind) // in the skin's bind space
    this.root.computeWorldMatrix(true)
    this.meshes[0]!.computeWorldMatrix(true)
    eyes.computeWorldMatrix(true)
    const inRoom = Vector3.TransformNormal(forward, eyes.getWorldMatrix())
    if (Math.hypot(inRoom.x, inRoom.z) < 1e-4) return
    this.forwardOffset = Math.atan2(inRoom.x, inRoom.z)
    // The face looks level in the bind pose; "eyes minus head joint" also rises 23.5 degrees (the joint is at the base
    // of the skull), so only its horizontal part is the face direction. Unflattened, every gaze ended 23.5 degrees low.
    const level = new Vector3(forward.x, 0, forward.z)
    this.faceForwardLocal = Vector3.TransformNormal(level, toBone).normalize()
    this.faceUpLocal = Vector3.TransformNormal(new Vector3(0, 1, 0), toBone).normalize()
  }

  private refreshHeadChain() {
    for (const node of this.headChain) node.computeWorldMatrix(true)
  }

  /** Turns a node by a world-space rotation about its own pivot: local' = local * (P * add * P^-1), P = parent world. */
  private turnInWorld(node: TransformNode, add: Quaternion) {
    const parent = (node.parent as TransformNode).getWorldMatrix().clone().setTranslationFromFloats(0, 0, 0)
    const rotation = new Matrix()
    add.toRotationMatrix(rotation)
    const inParent = parent.multiply(rotation).multiply(parent.clone().invert())
    const local = new Matrix()
    const before = (node.rotationQuaternion ?? Quaternion.FromEulerVector(node.rotation)).clone()
    before.toRotationMatrix(local)
    node.rotationQuaternion = Quaternion.FromRotationMatrix(local.multiply(inParent))
    node.computeWorldMatrix(true)
    const turned = this.turned.find((t) => t.node === node)
    if (turned) turned.after = node.rotationQuaternion.clone()
    else this.turned.push({ node, before, after: node.rotationQuaternion.clone() })
  }

  /**
   * Takes back last frame's procedural turns (breathing, look) where no animation has posed the bone since: a paused
   * or finished clip leaves the bone as it was, and turning it again every frame would add up, faster at higher frame
   * rates.
   */
  private undoTurns() {
    for (const { node, before, after } of this.turned) {
      if (node.rotationQuaternion?.equalsWithEpsilon(after, 1e-6)) node.rotationQuaternion.copyFrom(before)
    }
    this.turned = []
  }

  static async load(scene: Scene, id: string, name: string, position: Vector3, yaw: number): Promise<Character> {
    const result = await ImportMeshAsync(`/assets/mansion/characters/${id}.glb`, scene)
    for (const mesh of result.meshes) {
      mesh.isPickable = false
      mesh.receiveShadows = true
      // Skinned meshes keep their rest-pose bounds in Babylon.js, so a bending or walking figure could be culled at
      // the edge of the view; he is always in the room, so skip the frustum test for his meshes.
      mesh.alwaysSelectAsActiveMesh = true
      if (mesh.material && 'maxSimultaneousLights' in mesh.material) (mesh.material as any).maxSimultaneousLights = 6
      if (mesh.material instanceof PBRMaterial && /short|hair|bob|braid|ponytail|eyelash/i.test(mesh.material.name)) softCards(mesh.material)
    }
    // The parts this class drives (look, face, calibration) are the full ones; the lighter copies share their skeleton
    // and materials and are handed to detail.ts.
    const { parts, copies } = splitCopies(result.meshes)
    const character = new Character(id, name, parts, result.animationGroups, scene)
    character.copies = copies
    character.detail.pair(parts, copies)
    try {
      const motion = await fetch(`/assets/mansion/characters/${id}.motion.json`).then((r) => (r.ok ? r.json() : null))
      // Locked feet (the build pins each planted foot for one constant speed): move at exactly that speed.
      character.walkSpeeds = motion?.walk?.stance ? [motion.walk.stance] : motion?.walk?.speed ?? null
      // The distance the planted foot covers per cycle, measured in the build (motion_curves.py): the walk plays at
      // speedRatio = groundSpeed / (D / cycleSeconds), the 3d-animation skill's rule (1 at the authored speed).
      if (motion?.walk?.D && motion?.walk?.cycle) character.walkAuthored = motion.walk.D / motion.walk.cycle
    } catch {
      character.walkSpeeds = null // falls back to the average speed
    }
    character.root.position.copyFrom(position)
    character.yaw = yaw
    character.applyYaw()
    character.weights.set('idle', 1)
    character.clips.get('idle')?.setWeightForAllAnimatables(1)
    return character
  }

  private applyYaw() {
    this.root.rotationQuaternion = Quaternion.FromEulerAngles(0, this.yaw - this.forwardOffset, 0)
  }

  get position(): Vector3 {
    return this.root.position
  }

  /** Bounding meshes the player can aim at to talk. */
  get pickMeshes(): AbstractMesh[] {
    return this.meshes.filter((m) => m.getTotalVertices() > 1000)
  }

  setMood(mood: Mood) {
    this.mood = mood
  }

  lookAt(target: (() => Vector3 | null) | null) {
    this.lookTarget = target
  }

  /** Turn on the spot to face a point. */
  face(point: Vector3) {
    const d = point.subtract(this.root.position)
    this.targetYaw = Math.atan2(d.x, d.z)
  }

  private walkSpeedNow(): number {
    const group = this.clips.get('walk')
    const frame = group?.animatables[0]?.masterFrame
    if (!this.walkSpeeds || !group || frame === undefined) return WALK_SPEED
    const length = Math.max(1e-3, group.to - group.from)
    const phase = (((frame - group.from) / length) % 1 + 1) % 1
    // The clip plays from its first key to the copy of it that closes the loop, so phase k shows curve entry k.
    const n = this.walkSpeeds.length
    const at = (phase * n) % n
    const i = Math.floor(at)
    const next = this.walkSpeeds[(i + 1) % this.walkSpeeds.length]!
    return this.walkSpeeds[i]! + (next - this.walkSpeeds[i]!) * (at - i)
  }

  /** A review hold is on (holdClip): no clip changes until resume(). */
  private held = false
  /** The walk's authored ground speed (D / cycle seconds), if the build measured it. */
  walkAuthored: number | null = null
  /** The speed the person is moved along the ground while walking (their authored speed unless set). */
  walkGround: number | null = null

  /** The walk's playback rate now (1 at the authored speed). */
  walkSpeedRatio(): number {
    return this.clips.get('walk')?.speedRatio ?? 1
  }

  /** For reviews: holds any clip `seconds` after its first key, at full weight, the others off and paused. */
  holdClip(clip: Clip, seconds: number) {
    const held = this.clips.get(clip)
    if (!held) return false
    for (const [name, group] of this.clips) {
      this.weights.set(name, name === clip ? 1 : 0)
      group.setWeightForAllAnimatables(name === clip ? 1 : 0)
      if (name !== clip) group.pause()
    }
    this.desired = clip
    this.held = true
    if (!held.isPlaying) held.play(true)
    const fps = held.targetedAnimations[0]?.animation.framePerSecond ?? 60 // the glTF loader's frames are 1/60 s
    held.goToFrame(Math.min(held.to, held.from + seconds * fps))
    held.pause()
    return true
  }

  /** Starts a clip again from its first frame on the next update (used by the lab for reproducible reviews). */
  restart(clip: Clip) {
    this.restartClip = clip
  }

  /**
   * For reviews: holds the walk at `phase` (0 to 1 of the stride) at full weight, with every other layer off and the
   * animations paused, so a stride can be inspected frame by frame. `resume()` lets everything run again.
   */
  holdWalk(phase: number) {
    for (const [name, group] of this.clips) {
      this.weights.set(name, name === 'walk' ? 1 : 0)
      group.setWeightForAllAnimatables(name === 'walk' ? 1 : 0)
    }
    this.desired = 'walk'
    const walk = this.clips.get('walk')!
    walk.goToFrame(walk.from + phase * (walk.to - walk.from))
    walk.pause()
  }

  resume() {
    this.held = false
    for (const group of this.clips.values()) if (!group.isPlaying) group.play(true)
  }

  /** Length of a clip in seconds (the glTF loader keys animations at 60 frames per second). */
  clipSeconds(clip: Clip): number {
    const group = this.clips.get(clip)
    return group ? (group.to - group.from) / 60 : 0
  }

  /** The intended facing, radians (0 = +Z). bodyFacing() measures where the body really faces. */
  get yawAngle(): number {
    return this.yaw
  }

  /** Puts him somewhere at once (no walking), facing a direction. */
  place(position: Vector3, yaw: number) {
    this.path = []
    this.targetYaw = null
    this.turnVelocity = 0
    this.root.position.copyFrom(position)
    this.yaw = yaw
    this.applyYaw()
  }

  /**
   * A short reaction carried by face and head (there is no full-body startle clip yet): 'surprised' widens the eyes,
   * lifts the brows and drops the jaw for a moment; it fades by itself.
   */
  react(kind: 'surprised') {
    if (kind === 'surprised') this.reaction = 1.2
  }

  /** Walk along a list of points (the game moves the root; the walk cycle runs in place). */
  walkTo(points: Vector3[]) {
    this.path = points.map((p) => p.clone())
  }

  get walking(): boolean {
    return this.path.length > 0
  }

  /** The points still ahead on the current walk. */
  get route(): Vector3[] {
    return this.path.map((p) => p.clone())
  }

  play(clip: Clip) {
    if (this.held) return // a review hold (holdClip) keeps its pose until resume()
    // One-off actions start from their first frame (see update()); the looping layers fade in wherever they are.
    if (clip !== this.desired && clip === 'reach') this.restartClip = clip
    this.desired = clip
  }

  /** Queue lip movement for one streamed word (about 85 ms per viseme, a short pause between words). */
  speakWord(word: string) {
    const start = Math.max(this.speechClock, this.speech.at(-1)?.until ?? 0)
    let t = start
    for (const viseme of visemesFor(word)) {
      t += 0.085
      this.speech.push({ viseme, until: t })
    }
    // A rest between words long enough for the lips to meet (the mouth closes over about 120 ms).
    this.speech.push({ viseme: 'viseme_sil', until: t + 0.13 })
  }

  /** For review pictures: hold one mouth shape ('viseme_sil' is the closed mouth), or null to let speech drive it. */
  holdViseme(viseme: string | null) {
    this.heldViseme = viseme
  }

  stopSpeaking() {
    this.speech = []
    this.talkHold = 0
  }

  get speaking(): boolean {
    return this.speech.length > 0
  }

  private setTarget(name: string, value: number) {
    for (const target of this.targets.get(name) ?? []) target.influence = value
  }

  update(dt: number) {
    // Locomotion and turning (root motion is applied here; the clips run in place).
    let clip = this.desired
    if (this.path.length) {
      const next = this.path[0]!
      const to = next.subtract(this.root.position)
      to.y = 0
      const distance = to.length()
      if (distance < 0.08) {
        this.path.shift()
      } else {
        this.targetYaw = Math.atan2(to.x, to.z)
        // Moves exactly as fast as the planted foot travels backwards in the stride at this moment, so it stays put
        // (scaled by how far the walk has blended in, so starting from a standstill does not skate either).
        const ground = this.walkGround ?? this.walkSpeedNow()
        const walkGroup = this.clips.get('walk')
        if (walkGroup && this.walkAuthored) walkGroup.speedRatio = ground / this.walkAuthored
        const speed = ground * Math.max(0.15, this.weights.get('walk') ?? 0)
        this.root.position.addInPlace(to.normalize().scale(Math.min(distance, speed * dt)))
        clip = 'walk'
      }
    }
    if (this.targetYaw !== null) {
      let delta = this.targetYaw - this.yaw
      delta = Math.atan2(Math.sin(delta), Math.cos(delta))
      if (Math.abs(delta) < 0.02) {
        this.targetYaw = this.path.length ? this.targetYaw : null
      } else {
        // Eases in and out: the turn gathers speed, then slows as it lines up, instead of a constant spin.
        const wanted = Math.max(-TURN_SPEED, Math.min(TURN_SPEED, delta * 3.2))
        this.turnVelocity = approach(this.turnVelocity, wanted, TURN_ACCEL, dt)
        const step = this.turnVelocity * dt
        this.yaw += Math.abs(step) > Math.abs(delta) ? delta : step
        this.applyYaw()
        if (clip !== 'walk' && Math.abs(delta) > 0.6) clip = delta > 0 ? 'turn_right' : 'turn_left'
      }
    } else {
      this.turnVelocity = approach(this.turnVelocity, 0, TURN_ACCEL, dt)
    }
    this.talkHold = this.speaking ? 0.8 : Math.max(0, this.talkHold - dt)
    if (this.talkHold > 0 && clip !== 'walk') clip = 'talk'
    // Angry: the same gestures, delivered faster.
    const talk = this.clips.get('talk')
    if (talk) talk.speedRatio = this.mood === 'hostile' ? 1.3 : 1

    // A one-off action starts from its first frame: the group is restarted (goToFrame was ignored by Babylon for a
    // layer that had never had weight), then the weights below apply to it in this same frame.
    if (this.restartClip) {
      const group = this.clips.get(this.restartClip)
      if (group) {
        group.stop()
        group.start(true, group.speedRatio || 1, group.from, group.to)
      }
      this.restartClip = null
    }

    // Cross-fade animation layers (weights sum to 1). A review hold keeps its weights.
    if (this.held) clip = this.desired
    let total = 0
    for (const [name, group] of this.clips) {
      const w = approach(this.weights.get(name) ?? 0, name === clip ? 1 : 0, 5, dt)
      this.weights.set(name, w)
      total += w
      if (w < 0.001 && group.isPlaying) group.setWeightForAllAnimatables(0)
    }
    for (const [name, group] of this.clips) group.setWeightForAllAnimatables((this.weights.get(name) ?? 0) / Math.max(total, 1e-3))

    // Face: mood expression, blinking, visemes.
    this.speechClock += dt
    while (this.speech.length && this.speech[0]!.until < this.speechClock) this.speech.shift()
    if (!this.speech.length) this.speechClock = 0
    const current = this.heldViseme ?? this.speech[0]?.viseme
    this.nextBlink -= dt
    if (this.nextBlink <= 0 && !this.heldViseme) { // no blink while a mouth shape is held for a review picture
      this.blink = 0.16
      // About 17 blinks a minute at rest and 26 while talking (means of 3.5 s and 2.3 s).
      this.nextBlink = this.speaking ? 1.3 + Math.random() * 2 : 1.8 + Math.random() * 3.4
    }
    this.blink = Math.max(0, this.blink - dt)
    const blinkValue = this.blink > 0 ? Math.sin((1 - this.blink / 0.16) * Math.PI) : 0
    const goal = new Map<string, number>(Object.entries(EXPRESSIONS[this.mood]))
    if (this.reaction > 0) {
      // Surprise: quick onset, slower release.
      this.reaction = Math.max(0, this.reaction - dt)
      const k = Math.min(1, this.reaction / 0.9)
      for (const [name, value] of [['eyeWideLeft', 0.9], ['eyeWideRight', 0.9], ['browInnerUp', 0.8], ['browOuterUpLeft', 0.7],
        ['browOuterUpRight', 0.7], ['jawOpen', 0.25]] as const) goal.set(name, Math.max(goal.get(name) ?? 0, value * k))
    }
    goal.set('eyeBlinkLeft', Math.max(goal.get('eyeBlinkLeft') ?? 0, blinkValue))
    goal.set('eyeBlinkRight', Math.max(goal.get('eyeBlinkRight') ?? 0, blinkValue))
    if (current && current !== 'viseme_sil') {
      // Speech is kept small: at conversation distance a full viseme with the jaw dropped reads as a grimace.
      const shape = SPEECH[current] ?? SPEECH.default!
      goal.set(current, shape.viseme)
      goal.set('jawOpen', Math.max(goal.get('jawOpen') ?? 0, shape.jaw))
      if (shape.close) goal.set('mouthClose', shape.close)
      if (shape.funnel) goal.set('mouthFunnel', shape.funnel)
    }
    if (this.speaking || this.heldViseme) goal.set('jawOpen', Math.min(goal.get('jawOpen') ?? 0, MAX_SPEECH_JAW))
    const names = new Set([...this.faceWeights.keys(), ...goal.keys()])
    for (const name of names) {
      const from = this.faceWeights.get(name) ?? 0
      const to = goal.get(name) ?? 0
      const speech = name.startsWith('viseme') || name === 'jawOpen' || name === 'mouthClose' || name === 'mouthFunnel'
      // The mouth opens in about 60 ms and closes in about 120 ms (to 90 percent).
      const speed = speech ? (to > from ? 38 : 19) : name.startsWith('eyeBlink') ? 40 : 4
      const value = approach(from, to, speed, dt)
      this.faceWeights.set(name, value)
      this.setTarget(name, value)
    }
  }

  /**
   * Runs after the animations have posed the skeleton. Adds breathing to the chest, turns neck and head toward the
   * look target (smoothly, within what a neck can do), and lets the eyes take the rest of the angle. Every so often
   * he glances away and back, more often when nervous, rarely when angry.
   */
  lateUpdate(dt: number) {
    if (!this.head || !this.neck) return
    this.time += dt
    this.undoTurns()
    this.refreshHeadChain() // the pose the animations just set, this frame
    const up = Vector3.TransformNormal(this.faceUpLocal, this.head.getWorldMatrix()).normalize()
    let face = Vector3.TransformNormal(this.faceForwardLocal, this.head.getWorldMatrix()).normalize()
    const right = Vector3.Cross(up, face).normalize()

    // Breathing: the chest rises a little on each breath (a degree or so), on top of the captured motion.
    if (this.chest) {
      const breath = Math.sin((this.time * BREATHS_PER_MINUTE * 2 * Math.PI) / 60) * 0.012
      this.turnInWorld(this.chest, Quaternion.RotationAxis(right, -breath))
      this.refreshHeadChain()
      face = Vector3.TransformNormal(this.faceForwardLocal, this.head.getWorldMatrix()).normalize()
    }

    const target = this.lookTarget?.()
    let want = 0
    let wanted: Vector3 | null = null
    if (target) {
      const toTarget = target.subtract(this.head.getAbsolutePosition())
      if (toTarget.length() < LOOK_RANGE) {
        wanted = this.withGlance(toTarget.normalize(), up, dt)
        const angle = Math.acos(Math.min(1, Math.max(-1, Vector3.Dot(face, wanted))))
        // Walking, a glance (head and eyes part of the way), not a turn to face whoever is passed.
        if (angle < MAX_LOOK * 1.6) want = this.walking ? 0.4 : 1
      }
    }
    this.lookAmount = approach(this.lookAmount, want, 3, dt)
    if (wanted && want) {
      this.gazeDir = this.gazeDir ? Vector3.Lerp(this.gazeDir, wanted, 1 - Math.exp(-6 * dt)).normalize() : wanted.clone()
    }
    if (this.lookAmount < 0.01 || !this.gazeDir) {
      this.lookEyes(0, 0)
      return
    }
    const rotation = this.lookRotation(face, this.gazeDir, dt)
    // Neck takes 40% and the head the rest (it inherits the neck's share), on top of the animated pose.
    this.turnInWorld(this.neck, Quaternion.Slerp(Quaternion.Identity(), rotation, 0.4 * this.lookAmount))
    this.head.computeWorldMatrix(true)
    this.turnInWorld(this.head, Quaternion.Slerp(Quaternion.Identity(), rotation, 0.6 * this.lookAmount))

    // Eyes: whatever angle is left between the face and the wanted direction.
    const eyesTo = wanted ?? this.gazeDir
    const nowFace = Vector3.TransformNormal(this.faceForwardLocal, this.head.getWorldMatrix()).normalize()
    const nowUp = Vector3.TransformNormal(this.faceUpLocal, this.head.getWorldMatrix()).normalize()
    const nowRight = Vector3.Cross(nowUp, nowFace).normalize()
    const side = Math.atan2(Vector3.Dot(eyesTo, nowRight), Vector3.Dot(eyesTo, nowFace))
    const lift = Math.atan2(Vector3.Dot(eyesTo, nowUp), Vector3.Dot(eyesTo, nowFace))
    this.lookEyes(side * this.lookAmount, lift * this.lookAmount)
  }

  /**
   * The turn that points the face along `gaze` the way a neck does it: a turn about the world's up (at most MAX_LOOK),
   * then a nod about the head's own right axis (at most MAX_NOD), never a roll towards the shoulder.
   */
  private lookRotation(face: Vector3, gaze: Vector3, dt: number): Quaternion {
    const up = new Vector3(0, 1, 0)
    const faceFlat = new Vector3(face.x, 0, face.z).normalize()
    const gazeFlat = new Vector3(gaze.x, 0, gaze.z).normalize()
    let turn = Math.atan2(Vector3.Dot(Vector3.Cross(faceFlat, gazeFlat), up), Vector3.Dot(faceFlat, gazeFlat))
    // With the person behind him the turn passes 180 degrees and atan2 flips sign: stay on the side he was turning to,
    // or the head snaps from one shoulder to the other in a single frame (25 degrees seen while he bent to the fire).
    const behind = 2.5 // radians (about 143 degrees): further round than this, keep the side
    if (Math.abs(turn) > behind && this.lastTurn !== 0 && Math.sign(turn) !== Math.sign(this.lastTurn)) turn -= Math.sign(turn) * 2 * Math.PI
    this.lastTurn = Math.max(-Math.PI, Math.min(Math.PI, turn))
    // The turn the neck makes eases towards what is wanted, so even a change of side is a turn, never a jump.
    this.appliedTurn = approach(this.appliedTurn, Math.max(-MAX_LOOK, Math.min(MAX_LOOK, turn)), 10, dt)
    turn = this.appliedTurn
    const yaw = Quaternion.RotationAxis(up, turn)
    const turned = face.applyRotationQuaternion(yaw)
    const nod = Math.max(-MAX_NOD, Math.min(MAX_NOD, Math.asin(Math.max(-1, Math.min(1, gaze.y))) - Math.asin(Math.max(-1, Math.min(1, turned.y)))))
    const right = Vector3.Cross(up, turned).normalize()
    return Quaternion.RotationAxis(right, -nod).multiply(yaw)
  }

  /** Offsets the look direction while a glance away is under way, and schedules the next one by mood. */
  private withGlance(direction: Vector3, up: Vector3, dt: number): Vector3 {
    const g = this.glance
    g.next -= dt
    if (g.left > 0) g.left -= dt
    else if (g.next <= 0) {
      const [low, high] = this.mood === 'nervous' || this.mood === 'frightened' ? [1.8, 3.5]
        : this.mood === 'hostile' ? [7, 11] : this.mood === 'wary' ? [3, 6] : [4, 8]
      g.next = low + Math.random() * (high - low)
      g.left = 0.6 + Math.random() * 0.7
      const down = Math.random() < (this.mood === 'nervous' ? 0.6 : 0.3)
      g.yaw = down ? (Math.random() - 0.5) * 0.2 : (Math.random() < 0.5 ? -1 : 1) * (0.25 + Math.random() * 0.2)
      g.pitch = down ? -(0.18 + Math.random() * 0.12) : (Math.random() - 0.5) * 0.08
    }
    if (g.left <= 0) return direction
    const turned = direction.applyRotationQuaternion(Quaternion.RotationAxis(up, g.yaw))
    const right = Vector3.Cross(up, turned).normalize()
    return turned.applyRotationQuaternion(Quaternion.RotationAxis(right, -g.pitch)).normalize()
  }

  /** Eye direction through the ARKit eye shapes: side > 0 looks to his right, lift > 0 looks up (radians). */
  private lookEyes(side: number, lift: number) {
    const h = Math.max(-1, Math.min(1, side / EYE_RANGE))
    const v = Math.max(-1, Math.min(1, lift / EYE_RANGE))
    this.setTarget('eyeLookOutRight', Math.max(0, h))
    this.setTarget('eyeLookInLeft', Math.max(0, h))
    this.setTarget('eyeLookOutLeft', Math.max(0, -h))
    this.setTarget('eyeLookInRight', Math.max(0, -h))
    this.setTarget('eyeLookUpLeft', Math.max(0, v))
    this.setTarget('eyeLookUpRight', Math.max(0, v))
    this.setTarget('eyeLookDownLeft', Math.max(0, -v) * 0.8)
    this.setTarget('eyeLookDownRight', Math.max(0, -v) * 0.8)
  }

  /**
   * Points for framing him in a shot, world space: the top of his head (the head joint sits about 17 cm below the
   * crown on this rig) and his waist (where the coat's fronts end).
   */
  framePoints(): { crown: Vector3; waist: Vector3 } | null {
    if (!this.head || !this.waist) return null
    this.refreshHeadChain()
    this.waist.computeWorldMatrix(true)
    return { crown: this.head.getAbsolutePosition().add(new Vector3(0, 0.17, 0)), waist: this.waist.getAbsolutePosition().clone() }
  }

  /** For playtests: degrees between where the face points (head, from the bind data) and the look target. */
  debugGaze(): number | null {
    const target = this.lookTarget?.()
    if (!this.head || !target) return null
    this.refreshHeadChain()
    const face = Vector3.TransformNormal(this.faceForwardLocal, this.head.getWorldMatrix()).normalize()
    const to = target.subtract(this.head.getAbsolutePosition()).normalize()
    return Math.round((Math.acos(Math.min(1, Math.max(-1, Vector3.Dot(face, to)))) * 180) / Math.PI)
  }

  private rotationBetween(from: Vector3, to: Vector3): Quaternion {
    const a = from.normalizeToNew()
    const b = to.normalizeToNew()
    const axis = Vector3.Cross(a, b)
    const dot = Vector3.Dot(a, b)
    if (axis.length() < 1e-6) return Quaternion.Identity()
    return Quaternion.RotationAxis(axis.normalize(), Math.acos(Math.min(1, Math.max(-1, dot))))
  }

  debugState() {
    const weights: Record<string, number> = {}
    for (const [k, v] of this.weights) if (v > 0.01) weights[k] = Math.round(v * 100) / 100
    const face: Record<string, number> = {}
    for (const [k, v] of this.faceWeights) if (v > 0.05) face[k] = Math.round(v * 100) / 100
    return { id: this.id, position: this.root.position.asArray().map((n) => Math.round(n * 100) / 100), yaw: this.yaw,
      bodyFacing: this.bodyFacing(),
      clip: [...this.weights.entries()].sort((a, b) => b[1] - a[1])[0]?.[0], weights, face, look: this.lookAmount,
      speaking: this.speaking, morphTargets: this.targets.size, groups: [...this.clips.keys()] }
  }

  /**
   * Which way the body actually faces, in radians (0 = +Z), measured from the hip joints in this frame's pose: right
   * hip minus left hip is his right; forward is up x right. Independent of the facing calibration, so tests can check it.
   */
  bodyFacing(): number {
    const nodes = this.root.getDescendants(false).filter((n): n is TransformNode => n instanceof TransformNode)
    const l = nodes.find((n) => n.name === 'thigh_l')
    const r = nodes.find((n) => n.name === 'thigh_r')
    if (!l || !r) return Number.NaN
    const order: TransformNode[] = []
    for (let node = l as TransformNode | null; node; node = node.parent as TransformNode | null) order.unshift(node)
    for (const node of order) node.computeWorldMatrix(true)
    r.computeWorldMatrix(true)
    const side = r.absolutePosition.subtract(l.absolutePosition)
    const forward = Vector3.Cross(side, new Vector3(0, 1, 0)) // Babylon is left-handed: right x up points forward
    return Math.atan2(forward.x, forward.z)
  }

  /**
   * For playtests: heights above the floor, in metres, of the lower ball-of-foot joint (on the floor it sits at about
   * 0.01) and of the head joint, in the pose of this frame.
   */
  debugBody() {
    const order: TransformNode[] = []
    const visit = (node: TransformNode) => {
      order.push(node)
      for (const child of node.getChildren()) if (child instanceof TransformNode) visit(child)
    }
    visit(this.root)
    for (const node of order) node.computeWorldMatrix(true)
    const height = (name: string) => order.find((n) => n.name === name)?.absolutePosition.y ?? Number.NaN
    return { feet: Math.round(Math.min(height('ball_l'), height('ball_r')) * 1000) / 1000,
      head: Math.round(height('head') * 100) / 100 }
  }
}

export function moodFromView(mood: string): Mood {
  if (mood.includes('frightened')) return 'frightened'
  if (mood.includes('hostile')) return 'hostile'
  if (mood.includes('nervous')) return 'nervous'
  if (mood.includes('warm')) return 'warm'
  if (mood.includes('wary')) return 'wary'
  return 'neutral'
}

export const _internal = { visemesFor }
