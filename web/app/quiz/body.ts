// Body motion for a Quiz Showdown cast member, layered under the face (character.ts): an idle (breath, weight shifts,
// a slow drift of the head, a listening nod about every 9 s), the contestants' hands resting on the podium (a reach
// solved at load), four reactions (buzz in, think, cheer, groan) and the host's presenting gestures (welcome, present,
// talk beats while she speaks).
//
// Every motion is a set of named channels in degrees (torso lean, head pitch, an arm's swing forward...). Each channel
// turns one or more joints about an axis fixed in the parent bone's space (so an arm swung forward and then out moves
// as a torso-relative swing, not about axes the first turn has already carried round), found from the rig at load by
// trying small turns and keeping the mix that moves a probe (a point above the joint, or the hand) the wanted way.
// So the motions hold for any MPFB character, whatever its bones' local axes and the glTF handedness flip.
//
// Timings are the research report's starting values (reports/Human rigging and prop animation.md, "For the
// contestants", items 6 to 8): the eyes move first, then the head, then the torso and the arms; 100 to 170 ms of
// anticipation, 20 to 40 % overshoot, the pose held 270 to 400 ms; "think" looks up and aside 10 to 15 degrees for 1 to
// 3 s; a new motion cross-fades in over 0.2 s.
import type { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { Quaternion, Vector3 } from '@babylonjs/core/Maths/math.vector'

export const CHANNELS = ['lean', 'side', 'turn', 'pitch', 'yaw', 'tilt',
  'lFwd', 'lOut', 'lBend', 'lShrug', 'lTwist', 'rFwd', 'rOut', 'rBend', 'rShrug', 'rTwist'] as const
/** lean: torso forward; side: torso towards the character's left; turn: torso twist to the left; pitch: chin down;
 * yaw: head turned to the left; tilt: top of the head to the left; xFwd: arm swung forward; xOut: arm swung out to
 * the side; xBend: elbow bent; xShrug: shoulder raised; xTwist: forearm and wrist turned about the forearm (the rig
 * has no twist bones, so the forearm takes 55 % and the wrist 45 %). All in degrees. */
export type Channel = typeof CHANNELS[number]
export type Pose = Partial<Record<Channel, number>>
export type Performance = 'buzz' | 'think' | 'cheer' | 'groan' | 'welcome' | 'present'

const DEG = Math.PI / 180
const FADE = 0.2 // seconds to cross-fade from one performance to the next

/** Which joints each channel turns, and each joint's share of the angle. */
const DRIVES: Record<Channel, [string, number][]> = {
  lean: [['spine_01', 0.25], ['spine_02', 0.35], ['spine_03', 0.4]],
  side: [['spine_01', 0.25], ['spine_02', 0.35], ['spine_03', 0.4]],
  turn: [['spine_01', 0.25], ['spine_02', 0.35], ['spine_03', 0.4]],
  pitch: [['neck_01', 0.4], ['head', 0.6]],
  yaw: [['neck_01', 0.4], ['head', 0.6]],
  tilt: [['neck_01', 0.4], ['head', 0.6]],
  lFwd: [['upperarm_l', 1]], lOut: [['upperarm_l', 1]], lBend: [['lowerarm_l', 1]], lShrug: [['clavicle_l', 1]],
  lTwist: [['lowerarm_l', 0.55], ['hand_l', 0.45]],
  rFwd: [['upperarm_r', 1]], rOut: [['upperarm_r', 1]], rBend: [['lowerarm_r', 1]], rShrug: [['clavicle_r', 1]],
  rTwist: [['lowerarm_r', 0.55], ['hand_r', 0.45]],
}

/** A track: [seconds, degrees] keys, eased between (smoothstep); `H` stands for the hold's end, set per performance. */
type Track = [number | 'H' | `H+${number}`, number][]
type Script = { tracks: Partial<Record<Channel, Track>>, gaze?: { look: [number, number], from: number, to: number | 'H' | `H+${number}` }, hold: number }

/** The performances, at full energy. `side` mirrors left and right (think's look aside, present's arm). */
/** Changes from rest that take an arm to a solved hand pose, with a little overshoot on the way in. */
function reachTracks(pose: Pose | undefined, rest: Pose, keys: { anticipate: number, arrive: number, settle: number }): Partial<Record<Channel, Track>> {
  const tracks: Partial<Record<Channel, Track>> = {}
  for (const [c, v] of Object.entries(pose ?? {}) as [Channel, number][]) {
    const d = v - (rest[c] ?? 0)
    tracks[c] = [[0, 0], [keys.anticipate, 0], [keys.arrive, d * 1.06], [keys.settle, d], ['H', d], ['H+0.55', 0]]
  }
  return tracks
}

function script(name: Performance, hold: number, side: 1 | -1, calm = false,
  hands: Partial<Record<'chin' | 'brow', Record<'l' | 'r', Pose>>> = {}, rest: Pose = {}): Script {
  const s = side
  switch (name) {
    case 'buzz': // locks in: a short lift of the right hand, then a firm tap on the podium; the head dips with it
      return { hold: 0.35, gaze: { look: [0, -24], from: 0, to: 0.7 }, tracks: {
        pitch: [[0, 0], [0.06, -4], [0.2, 12], [0.28, 9], ['H', 9], ['H+0.4', 0]],
        lean: [[0, 0], [0.1, -2], [0.24, 6], [0.32, 4.5], ['H', 4.5], ['H+0.45', 0]],
        rFwd: [[0, 0], [0.12, 10], [0.22, -2], [0.3, 0], ['H+0.4', 0]],
        rBend: [[0, 0], [0.12, 28], [0.22, -3], [0.3, 0], ['H+0.4', 0]],
        rShrug: [[0, 0], [0.12, 5], [0.24, -2], ['H', 0]],
      } }
    case 'think': // eyes up and aside first, the head follows, then the other hand comes up to the chin; held
      return { hold, gaze: { look: [14 * s, 13], from: 0, to: 'H+0.1' }, tracks: {
        yaw: [[0, 0], [0.12, 0], [0.5, 12 * s], ['H', 11 * s], ['H+0.45', 0]],
        pitch: [[0, 0], [0.12, 0], [0.5, -9], ['H', -8], ['H+0.45', 0]],
        tilt: [[0, 0], [0.2, 0], [0.6, 6 * s], ['H', 6 * s], ['H+0.45', 0]],
        lean: [[0, 0], [0.25, 0], [0.7, -2.5], ['H', -2.5], ['H+0.5', 0]],
        ...reachTracks(hands.chin?.[s > 0 ? 'r' : 'l'], rest, { anticipate: 0.15, arrive: 0.62, settle: 0.78 }),
      } }
    case 'cheer': // a small dip, then both arms up with the chin, held, and down again
      if (calm) { // the professor: one arm up on her outer side (s), the other hand stays on the podium
        const fwd: Channel = s > 0 ? 'lFwd' : 'rFwd'
        const out: Channel = s > 0 ? 'lOut' : 'rOut'
        const bend: Channel = s > 0 ? 'lBend' : 'rBend'
        return { hold: Math.max(0.7, hold), tracks: {
          pitch: [[0, 0], [0.08, 3], [0.26, -8], [0.36, -6], ['H', -6], ['H+0.5', 0]],
          yaw: [[0, 0], [0.3, 6 * s], ['H', 6 * s], ['H+0.5', 0]],
          // one arm raised high beside the head (a bent arm's forearm pointed at the camera and read as nothing)
          [fwd]: [[0, 0], [0.13, -6], [0.32, 142], [0.42, 128], ['H', 130], ['H+0.6', 0]],
          [out]: [[0, 0], [0.32, 30], [0.42, 24], ['H', 24], ['H+0.6', 0]],
          [bend]: [[0, 0], [0.13, 6], [0.32, -14], [0.4, -8], [0.55, -14], ['H', -10], ['H+0.6', 0]],
        } }
      }
      return { hold: Math.max(0.9, hold), tracks: {
        pitch: [[0, 0], [0.08, 3], [0.26, -13], [0.36, -10], ['H', -10], ['H+0.5', 0]],
        lean: [[0, 0], [0.12, 3], [0.3, -6], [0.4, -4.5], ['H', -4.5], ['H+0.55', 0]],
        lFwd: [[0, 0], [0.13, -6], [0.32, 150], [0.42, 136], ['H', 138], ['H+0.6', 0]],
        rFwd: [[0, 0], [0.13, -6], [0.32, 150], [0.42, 136], ['H', 138], ['H+0.6', 0]],
        lOut: [[0, 0], [0.32, 54], [0.42, 46], ['H', 46], ['H+0.6', 0]],
        rOut: [[0, 0], [0.32, 54], [0.42, 46], ['H', 46], ['H+0.6', 0]],
        lBend: [[0, 0], [0.13, 10], [0.32, -26], [0.42, -18], [0.6, -24], ['H', -20], ['H+0.6', 0]],
        rBend: [[0, 0], [0.13, 10], [0.32, -26], [0.42, -18], [0.6, -24], ['H', -20], ['H+0.6', 0]],
      } }
    case 'groan': // the chin drops, the shoulders sag, a hand goes to the forehead, a slow shake of the head
      return { hold: Math.max(1.3, hold), gaze: { look: [0, -20], from: 0, to: 'H' }, tracks: {
        ...reachTracks(hands.brow?.[s > 0 ? 'l' : 'r'], rest, { anticipate: 0.1, arrive: 0.42, settle: 0.54 }),
        pitch: [[0, 0], [0.1, -3], [0.36, 18], [0.46, 15], ['H', 15], ['H+0.6', 0]],
        yaw: [[0, 0], [0.46, 0], [0.62, 7], [0.78, -7], [0.94, 5], [1.1, -3], [1.24, 0]],
        lean: [[0, 0], [0.36, 5.5], [0.46, 5], ['H', 5], ['H+0.6', 0]],
        lShrug: [[0, 0], [0.1, 4], [0.36, -6], ['H', -6], ['H+0.6', 0]],
        rShrug: [[0, 0], [0.1, 4], [0.36, -6], ['H', -6], ['H+0.6', 0]],
      } }
    case 'welcome': // both arms open to the audience at waist height, a lift of the chin
      return { hold: 1.2, tracks: {
        pitch: [[0, 0], [0.1, 2], [0.35, -5], ['H', -4], ['H+0.6', 0]],
        lFwd: [[0, 0], [0.12, -4], [0.4, 26], [0.5, 22], ['H', 22], ['H+0.7', 0]],
        rFwd: [[0, 0], [0.12, -4], [0.4, 26], [0.5, 22], ['H', 22], ['H+0.7', 0]],
        lOut: [[0, 0], [0.4, 46], [0.5, 40], ['H', 40], ['H+0.7', 0]],
        rOut: [[0, 0], [0.4, 46], [0.5, 40], ['H', 40], ['H+0.7', 0]],
        lBend: [[0, 0], [0.4, 30], ['H', 26], ['H+0.7', 0]],
        rBend: [[0, 0], [0.4, 30], ['H', 26], ['H+0.7', 0]],
        // palms turned up (for this rig the left forearm supinates with negative twist, the right with positive)
        lTwist: [[0, 0], [0.4, -70], ['H', -70], ['H+0.7', 0]],
        rTwist: [[0, 0], [0.4, 70], ['H', 70], ['H+0.7', 0]],
      } }
    case 'present': { // an open hand towards something on one side (s: 1 the character's left), head and torso with it
      const fwd: Channel = s > 0 ? 'lFwd' : 'rFwd'
      const out: Channel = s > 0 ? 'lOut' : 'rOut'
      const bend: Channel = s > 0 ? 'lBend' : 'rBend'
      const twist: Channel = s > 0 ? 'lTwist' : 'rTwist'
      return { hold, tracks: {
        [twist]: [[0, 0], [0.45, s > 0 ? -75 : 75], ['H', s > 0 ? -75 : 75], ['H+0.7', 0]], // the palm turned up
        yaw: [[0, 0], [0.3, 12 * s], ['H', 12 * s], ['H+0.5', 0]],
        turn: [[0, 0], [0.12, -2 * s], [0.42, 9 * s], ['H', 8 * s], ['H+0.6', 0]],
        [fwd]: [[0, 0], [0.14, -5], [0.45, 34], [0.55, 30], ['H', 30], ['H+0.7', 0]],
        [out]: [[0, 0], [0.45, 62], [0.55, 56], ['H', 56], ['H+0.7', 0]],
        [bend]: [[0, 0], [0.45, 20], ['H', 16], ['H+0.7', 0]],
      } }
    }
  }
}

function smooth(t: number): number {
  const x = Math.min(1, Math.max(0, t))
  return x * x * (3 - 2 * x)
}

function keyTime(at: Track[number][0], holdEnd: number): number {
  if (typeof at === 'number') return at
  return at === 'H' ? holdEnd : holdEnd + Number(at.slice(2))
}

function sample(track: Track, t: number, holdEnd: number): number {
  let prevT = keyTime(track[0]![0], holdEnd)
  let prevV = track[0]![1]
  if (t <= prevT) return prevV
  for (const [at, value] of track.slice(1)) {
    const kt = Math.max(prevT, keyTime(at, holdEnd))
    if (t <= kt) return kt === prevT ? value : prevV + (value - prevV) * smooth((t - prevT) / (kt - prevT))
    prevT = kt
    prevV = value
  }
  return prevV
}

type Joint = { node: TransformNode, base: Quaternion, drives: { channel: Channel, axis: Vector3, share: number }[] }
type Swing = { joint: Joint, rest: Vector3, f: Vector3, o: Vector3, u: Vector3, phi0: number, theta0: number, sense: 1 | -1 }
type Running = { name: Performance, script: Script, start: number, end: number, holdEnd: number, energy: number, fadeFrom?: number }

export class Body {
  /** Channels added every frame under everything else: the hands on the podium, for a contestant. */
  rest: Pose = {}
  /** How big the performances are (1 for Pip and the host, smaller for the calm professor). */
  energy = 1
  /** Talk beats in the arms while speaking (the host); contestants keep their hands on the podium and talk with
   * the head only. */
  talkArms = true
  /** Hand-to-face arm poses, when solved (contestants; see solveHandPoses). */
  handPoses: Partial<Record<'chin' | 'brow', Record<'l' | 'r', Pose>>> = {}
  /** The last performance started, and when (for tests and the page). */
  last: { name: Performance, at: number } | null = null
  private joints = new Map<string, Joint>()
  private running: Running[] = []
  private phase = Math.random() * 100
  private nextNod = 6 + Math.random() * 6
  private nodAt = -10
  private talk = 0 // 0 to 1: how far the talk beats have faded in
  private readonly turnBy = new Quaternion()
  private inward: Record<'l' | 'r', Vector3> = { l: Vector3.Zero(), r: Vector3.Zero() }
  private swings = new Map<'l' | 'r', Swing>()

  /** Finds each joint's axes from the rig in its rest pose. `forward` is the character's facing at that moment. */
  constructor(nodes: TransformNode[], forward: Vector3) {
    const byName = new Map(nodes.map((n) => [n.name, n]))
    const up = Vector3.Up()
    const left = Vector3.Cross(forward, up).normalize() // the character's left (Babylon's left-handed axes)
    const spineTop = byName.get('spine_03') ?? byName.get('spine_02')
    const outward = (side: 'l' | 'r') => {
      const hand = byName.get(`hand_${side}`)
      if (!hand || !spineTop) return side === 'l' ? left : left.scale(-1)
      return Vector3.Dot(hand.getAbsolutePosition().subtract(spineTop.getAbsolutePosition()), left) >= 0 ? left : left.scale(-1)
    }
    this.inward = { l: outward('l').scale(-1), r: outward('r').scale(-1) }
    for (const channel of CHANNELS) {
      for (const [name, share] of DRIVES[channel]) {
        const node = byName.get(name)
        if (!node) continue
        node.rotationQuaternion ??= Quaternion.FromEulerVector(node.rotation)
        let joint = this.joints.get(name)
        if (!joint) {
          joint = { node, base: node.rotationQuaternion.clone(), drives: [] }
          this.joints.set(name, joint)
        }
        const arm = channel[0] === 'l' || channel[0] === 'r' ? channel[0] as 'l' | 'r' : null
        if (arm && (channel.endsWith('Fwd') || channel.endsWith('Out'))) continue // the upper arm aims (below)
        if (arm && channel.endsWith('Twist')) {
          // about the bone's own length (towards the hand from the forearm, the middle finger from the hand), in the
          // parent's space; the twist is applied before the joint's other turns, so the rest direction is the one
          const child = byName.get(name.startsWith('lowerarm') ? `hand_${arm}` : `middle_01_${arm}`)
          const parent = node.parent as TransformNode | null
          const along = child && parent
            ? Vector3.TransformNormal(child.getAbsolutePosition().subtract(node.getAbsolutePosition()), parent.getWorldMatrix().clone().invert())
            : Vector3.Right()
          joint.drives.unshift({ channel, axis: along.lengthSquared() > 1e-12 ? along.normalize() : Vector3.Right(), share })
          continue
        }
        let probe: () => Vector3
        let wanted: Vector3
        if (arm && channel.endsWith('Shrug')) {
          const upper = byName.get(`upperarm_${arm}`)!
          probe = () => upper.getAbsolutePosition().clone() // (a live vector otherwise: the change would read as none)
          wanted = up
        } else if (arm) {
          // the upper arm's swings watch the elbow (the hand would also answer to the upper arm's own twist, since the
          // rest pose bends the elbow); the elbow's bend watches the hand
          const probeNode = byName.get(channel.endsWith('Bend') ? `hand_${arm}` : `lowerarm_${arm}`)!
          probe = () => probeNode.getAbsolutePosition().clone()
          wanted = channel.endsWith('Out') ? outward(arm) : forward
        } else {
          const reach = channel === 'turn' || channel === 'yaw' ? forward.scale(0.25) : up.scale(0.25)
          const local = Vector3.TransformCoordinates(node.getAbsolutePosition().add(reach), node.getWorldMatrix().clone().invert())
          probe = () => Vector3.TransformCoordinates(local, node.getWorldMatrix())
          wanted = channel === 'lean' || channel === 'pitch' ? forward : left
        }
        joint.drives.push({ channel, axis: this.axisFor(node, probe, wanted), share })
      }
    }
    for (const side of ['l', 'r'] as const) this.setUpSwing(side, byName, forward, outward(side))
  }

  /** The upper arm aims rather than turning about two fixed axes (which rolls an arm already swung forward instead of
   * opening it): xFwd raises its direction from hanging towards forward and on up over the head, xOut leans that
   * direction out to the side, both from the rest direction's own angles; the shortest turn takes the rest
   * direction there, in the shoulder's (parent's) space, so it follows the torso. The sense of a turn about a
   * computed axis is checked on the rig once (the glTF import mirrors the model). */
  private setUpSwing(side: 'l' | 'r', byName: Map<string, TransformNode>, forward: Vector3, outward: Vector3): void {
    const joint = this.joints.get(`upperarm_${side}`)
    const lower = byName.get(`lowerarm_${side}`)
    const parent = joint?.node.parent as TransformNode | null
    if (!joint || !lower || !parent) return
    const inv = parent.getWorldMatrix().clone().invert()
    const toParent = (v: Vector3) => Vector3.TransformNormal(v, inv).normalize()
    const elbowDir = () => {
      joint.node.computeWorldMatrix(true)
      lower.computeWorldMatrix(true)
      return toParent(lower.getAbsolutePosition().subtract(joint.node.getAbsolutePosition()))
    }
    const rest = elbowDir()
    const f = toParent(forward)
    const o = toParent(outward)
    const u = toParent(Vector3.Up())
    const swing: Swing = { joint, rest, f, o, u, phi0: Math.atan2(Vector3.Dot(rest, f), -Vector3.Dot(rest, u)),
      theta0: Math.asin(Math.max(-1, Math.min(1, Vector3.Dot(rest, o)))), sense: 1 as 1 | -1 }
    const target = this.aim(swing, 25, 10)
    let best = -Infinity
    for (const sense of [1, -1] as const) {
      swing.sense = sense
      joint.node.rotationQuaternion = this.swingTurn(swing, target).multiply(joint.base)
      const close = Vector3.Dot(elbowDir(), target)
      if (close > best) {
        best = close
        this.swings.set(side, { ...swing })
      }
    }
    joint.node.rotationQuaternion = joint.base.clone()
    joint.node.computeWorldMatrix(true)
  }

  /** The upper arm's direction (parent space) for xFwd and xOut degrees past its rest angles. */
  private aim(w: Swing, fwd: number, out: number): Vector3 {
    const phi = w.phi0 + fwd * DEG
    const theta = w.theta0 + out * DEG
    return w.f.scale(Math.sin(phi) * Math.cos(theta)).add(w.o.scale(Math.sin(theta))).add(w.u.scale(-Math.cos(phi) * Math.cos(theta))).normalize()
  }

  /** The shortest turn (parent space) from the rest direction to `to`. */
  private swingTurn(w: Swing, to: Vector3): Quaternion {
    const axis = Vector3.Cross(w.rest, to)
    const sin = axis.length()
    if (sin < 1e-6) return Quaternion.Identity()
    const angle = Math.atan2(sin, Vector3.Dot(w.rest, to))
    return Quaternion.RotationAxis(axis.scale(1 / sin), angle * w.sense)
  }

  /** The axis in the parent's space whose small turn moves the probe furthest the wanted way: the gradient over the
   * three axes. (Turns compose as turn.multiply(base), the same way they are applied every frame.) */
  private axisFor(node: TransformNode, probe: () => Vector3, wanted: Vector3): Vector3 {
    const q0 = node.rotationQuaternion!.clone()
    const refresh = () => {
      node.computeWorldMatrix(true)
      for (const n of node.getDescendants(false)) (n as TransformNode).computeWorldMatrix?.(true)
    }
    refresh()
    const p0 = probe()
    const g = [Vector3.Right(), Vector3.Up(), Vector3.Forward()].map((e) => {
      node.rotationQuaternion = Quaternion.RotationAxis(e, 0.02).multiply(q0)
      refresh()
      return Vector3.Dot(probe().subtract(p0), wanted)
    })
    node.rotationQuaternion = q0
    refresh()
    const axis = new Vector3(g[0]!, g[1]!, g[2]!)
    return axis.lengthSquared() > 1e-12 ? axis.normalize() : Vector3.Right()
  }

  /** The base rotation of a joint (the head's comes from the face's expression pose and changes with it). */
  setBase(name: string, rotation: Quaternion): void {
    const joint = this.joints.get(name)
    if (joint) joint.base.copyFrom(rotation)
  }

  /** Where an arm starts (the shoulder joint, world space) and how long it is to the wrist, straight. */
  arm(side: 'l' | 'r'): { shoulder: Vector3, length: number } | null {
    const upper = this.joints.get(`upperarm_${side}`)
    const lower = this.joints.get(`lowerarm_${side}`)
    const hand = this.joints.get(`hand_${side}`)
    if (!upper || !lower || !hand) return null
    const [a, b, c] = [upper, lower, hand].map((j) => j.node.getAbsolutePosition().clone())
    return { shoulder: a!, length: Vector3.Distance(a!, b!) + Vector3.Distance(b!, c!) }
  }

  /** Solves the arms so each hand comes to its point (world space, the character where it stands now): swing,
   * spread and elbow, by a coordinate search on the real skeleton. The result becomes part of `rest`. */
  reach(targets: Partial<Record<'l' | 'r', Vector3>>): Record<'l' | 'r', number> {
    const errors = { l: 0, r: 0 }
    for (const side of ['l', 'r'] as const) {
      const target = targets[side]
      const upper = this.joints.get(`upperarm_${side}`)
      const lower = this.joints.get(`lowerarm_${side}`)
      const hand = upper?.node.getDescendants(false).find((n) => n.name === `hand_${side}`) as TransformNode | undefined
      if (!target || !upper || !lower || !hand) continue
      const names = [`${side}Fwd`, `${side}Out`, `${side}Bend`] as Channel[]
      const found = this.search(side, target, [[-10, 110], [-25, 45], [0, 140]],
        [[30, 0, 60], [10, 15, 90], [55, -10, 40], [20, 30, 110]])
      const value = found.values
      const best = found.error ** 2
      names.forEach((c, i) => { this.rest[c] = value[i] })
      errors[side] = Math.sqrt(best)
      // then turn the forearm until the palm faces down: index knuckle level with the little finger's and, since the
      // glTF import mirrors the model (right- to left-handed axes), on the outer side of the hand in the scene
      const index = hand.getDescendants(false).find((n) => n.name === `index_01_${side}`) as TransformNode | undefined
      const pinky = hand.getDescendants(false).find((n) => n.name === `pinky_01_${side}`) as TransformNode | undefined
      const twist = `${side}Twist` as Channel
      if (index && pinky) {
        const inward = this.inward[side]
        let bestTwist = 0
        let bestScore = -Infinity
        for (let a = -150; a <= 150; a += 5) {
          this.apply({ ...this.rest, [twist]: a }, [`lowerarm_${side}`, `hand_${side}`])
          lower.node.computeWorldMatrix(true)
          for (const n of lower.node.getDescendants(false)) (n as TransformNode).computeWorldMatrix?.(true)
          const across = index.getAbsolutePosition().subtract(pinky.getAbsolutePosition()).normalize()
          const score = -Vector3.Dot(across, inward)
          if (score > bestScore) {
            bestScore = score
            bestTwist = a
          }
        }
        this.rest[twist] = bestTwist
      }
    }
    this.apply(this.rest)
    return errors
  }

  /** The swing, spread and elbow (degrees) that bring a hand's wrist closest to `target` (world space), by a
   * coordinate search from a few starting poses on the real skeleton, the other channels at `rest`. The joints are
   * left at rest afterwards. */
  private search(side: 'l' | 'r', target: Vector3, limits: [number, number][], starts: number[][]): { values: number[], error: number } {
    const upper = this.joints.get(`upperarm_${side}`)!
    const lower = this.joints.get(`lowerarm_${side}`)!
    const hand = upper.node.getDescendants(false).find((n) => n.name === `hand_${side}`) as TransformNode
    const names = [`${side}Fwd`, `${side}Out`, `${side}Bend`] as Channel[]
    let value = [...starts[0]!]
    const error = () => {
      const pose: Pose = { ...this.rest }
      names.forEach((c, i) => { pose[c] = value[i] })
      this.apply(pose, ['upperarm_' + side, 'lowerarm_' + side])
      upper.node.computeWorldMatrix(true)
      lower.node.computeWorldMatrix(true)
      hand.computeWorldMatrix(true)
      return Vector3.DistanceSquared(hand.getAbsolutePosition(), target)
    }
    // a coarse grid over the ranges first (10 degrees), whose best point joins the starting poses: swing, spread
    // and bend are coupled, so a search from a fixed start can settle on a limit
    let gridBest = Infinity
    let gridValue = value
    for (let a = limits[0]![0]; a <= limits[0]![1]; a += 10) {
      for (let b = limits[1]![0]; b <= limits[1]![1]; b += 10) {
        for (let c = limits[2]![0]; c <= limits[2]![1]; c += 10) {
          value = [a, b, c]
          const e = error()
          if (e < gridBest) {
            gridBest = e
            gridValue = [...value]
          }
        }
      }
    }
    let best = Infinity
    let bestValue = value
    for (const start of [gridValue, ...starts]) {
      value = [...start]
      let e0 = error()
      for (let step = 16; step > 0.25; step /= 2) {
        for (let improved = true, guard = 0; improved && guard < 40; guard++) {
          improved = false
          for (let i = 0; i < 3; i++) {
            for (const d of [step, -step]) {
              const keep = value[i]!
              value[i] = Math.min(limits[i]![1], Math.max(limits[i]![0], keep + d))
              const e = error()
              if (e < e0 - 1e-9) {
                e0 = e
                improved = true
              } else {
                value[i] = keep
              }
            }
          }
        }
      }
      if (e0 < best) {
        best = e0
        bestValue = [...value]
      }
    }
    this.apply(this.rest, ['upperarm_' + side, 'lowerarm_' + side])
    return { values: bestValue, error: Math.sqrt(best) }
  }

  /** Arm poses that bring a hand to the face, read in silhouette at podium distance (ART_DIRECTION section 6): the
   * chin (think) and the forehead (groan), for each hand, found once like the podium reach. `head` is the head
   * joint (at the base of the skull) where the character stands now. Returns each wrist's distance from its point. */
  solveHandPoses(head: Vector3, forward: Vector3): Record<string, number> {
    const up = Vector3.Up()
    const left = Vector3.Cross(forward, up).normalize()
    // wrist points (starting values, tuned by eye in the pictures): under the chin with the fist below it, and
    // in front of the brow with the palm against it
    // (measured on Pip: the head joint 5.5 cm under the eyes and 19 cm above the shoulders, the chin about 6 cm under
    // the joint and 9 cm in front of it; the wrist sits a hand's length below what the hand touches)
    const at = { chin: head.add(forward.scale(0.06)).add(up.scale(-0.12)), brow: head.add(forward.scale(0.16)).add(up.scale(0.02)) }
    const errors: Record<string, number> = {}
    for (const [name, point] of Object.entries(at) as ['chin' | 'brow', Vector3][]) {
      const poses = {} as Record<'l' | 'r', Pose>
      for (const side of ['l', 'r'] as const) {
        // on the hand's own side of the face (the jaw, the brow above the eye): the arm has no roll of its own, so its
        // elbow cannot fold the hand in under the middle of the chin
        const target = point.add(left.scale((side === 'l' ? 1 : -1) * (name === 'chin' ? 0.1 : 0.07)))
        // within plausible ranges: for the chin the elbow stays below the shoulder and comes across the chest; for
        // the brow it rises to about shoulder height
        const found = name === 'chin'
          ? this.search(side, target, [[20, 100], [-65, 20], [60, 150]], [[60, -30, 130], [45, -45, 140], [75, -20, 120], [85, -50, 145]])
          : this.search(side, target, [[40, 140], [-55, 40], [60, 150]], [[100, -20, 130], [90, 0, 140], [120, -35, 120], [70, -40, 145]])
        poses[side] = { [`${side}Fwd`]: found.values[0], [`${side}Out`]: found.values[1], [`${side}Bend`]: found.values[2] }
        errors[`${name}_${side}`] = Math.round(found.error * 1000) / 1000
      }
      this.handPoses[name] = poses
    }
    this.apply(this.rest)
    return errors
  }

  /** Starts a performance. `hold` is how long the held part lasts (think, present); `side` 1 is the character's left. */
  perform(name: Performance, options: { hold?: number, side?: 1 | -1, energy?: number } = {}): void {
    const now = performance.now() / 1000
    const energy = options.energy ?? this.energy
    const s = script(name, options.hold ?? 1, options.side ?? 1, energy < 0.8, this.handPoses, this.rest)
    // the hold starts when the build-up ends (the last timed key before an 'H' key in any track) and lasts s.hold
    let buildEnd = 0
    for (const track of Object.values(s.tracks)) {
      const h = track!.findIndex(([at]) => typeof at !== 'number')
      if (h > 0) buildEnd = Math.max(buildEnd, track![h - 1]![0] as number)
    }
    const holdEnd = buildEnd + s.hold
    const end = Math.max(...Object.values(s.tracks).map((t) => keyTime(t![t!.length - 1]![0], holdEnd)))
    for (const r of this.running) r.fadeFrom ??= now // whatever runs fades out as this fades in
    this.running.push({ name, script: s, start: now, end: now + end, holdEnd, energy: energy < 0.8 && ['cheer', 'think', 'groan'].includes(name) ? 1 : energy })
    this.last = { name, at: now }
  }

  /** A listening nod now (unless a performance is playing or a nod is under way). */
  nod(): void {
    const now = performance.now() / 1000
    if (!this.running.length && now - this.nodAt > 1) this.nodAt = now
  }

  /** Whether a performance is still playing (by name, or any). */
  busy(name?: Performance): boolean {
    return this.running.some((r) => !name || r.name === name)
  }

  /** The gaze a performance asks for ([left, up] in degrees from straight ahead), or null. */
  gaze(): [number, number] | null {
    const now = performance.now() / 1000
    for (let i = this.running.length - 1; i >= 0; i--) {
      const r = this.running[i]!
      const g = r.script.gaze
      if (!g || r.fadeFrom !== undefined) continue
      const t = now - r.start
      if (t >= g.from && t <= keyTime(g.to, r.holdEnd)) return g.look
    }
    return null
  }

  /** Once a frame: idle + rest + performances (+ talk beats when `talking`), onto the joints. */
  update(talking: boolean, dt: number): void {
    const now = performance.now() / 1000
    const t = now + this.phase
    const pose: Pose = { ...this.rest }
    const add = (c: Channel, v: number) => { pose[c] = (pose[c] ?? 0) + v }
    // idle: breath every 4.2 s (chest and shoulders), weight shifts over about 11 s, a slow drift of the head
    const breath = Math.sin((2 * Math.PI * t) / 4.2)
    add('lean', 0.7 * breath)
    add('lShrug', 1.2 * Math.sin((2 * Math.PI * t) / 4.2 + 0.5))
    add('rShrug', 1.2 * Math.sin((2 * Math.PI * t) / 4.2 + 0.5))
    add('side', 1.4 * Math.sin((2 * Math.PI * t) / 11 + 1.3))
    add('turn', 1.0 * Math.sin((2 * Math.PI * t) / 13.7 + 0.4))
    add('yaw', 2.5 * Math.sin((2 * Math.PI * t) / 7.3 + 2.1) + 1.2 * Math.sin((2 * Math.PI * t) / 3.1))
    add('pitch', 1.2 * Math.sin((2 * Math.PI * t) / 5.1 + 0.7))
    add('tilt', 1.5 * Math.sin((2 * Math.PI * t) / 9.7 + 2.9))
    // a listening nod about every 9 s, when nothing else is playing
    if (now > this.nextNod && !this.running.length) {
      this.nodAt = now
      this.nextNod = now + 7 + Math.random() * 4
    }
    const n = (now - this.nodAt) / 0.7
    if (n >= 0 && n <= 1) add('pitch', 6 * Math.sin(n * Math.PI))
    // talk beats: small lifts of the forearms and the head while speaking (the host's hands, mostly)
    this.talk = Math.min(1, Math.max(0, this.talk + (talking ? dt : -dt) / 0.25))
    if (this.talk > 0) {
      const k = this.talk
      if (this.talkArms) {
        add('lBend', k * (14 + 9 * Math.sin(2 * Math.PI * 1.3 * t)))
        add('rBend', k * (16 + 10 * Math.sin(2 * Math.PI * 1.1 * t + 1.7)))
        add('lFwd', k * (8 + 4 * Math.sin(2 * Math.PI * 0.7 * t)))
        add('rFwd', k * (9 + 5 * Math.sin(2 * Math.PI * 0.9 * t + 0.6)))
      }
      add('pitch', k * 2.5 * Math.sin(2 * Math.PI * 1.6 * t))
    }
    // performances, each with its cross-fade
    this.running = this.running.filter((r) => now < r.end && (r.fadeFrom === undefined || now < r.fadeFrom + FADE))
    for (const r of this.running) {
      const weight = r.fadeFrom === undefined ? 1 : 1 - smooth((now - r.fadeFrom) / FADE)
      const fadeIn = this.running.length > 1 && r.fadeFrom === undefined ? smooth((now - r.start) / FADE) : 1
      const local = now - r.start
      for (const [c, track] of Object.entries(r.script.tracks) as [Channel, Track][]) {
        add(c, sample(track, local, r.holdEnd) * r.energy * weight * fadeIn)
      }
    }
    this.apply(pose)
  }

  /** Sets the joints (all, or the named ones) to base + the pose's turns. */
  private apply(pose: Pose, only?: string[]): void {
    for (const [name, joint] of this.joints) {
      if (only && !only.includes(name)) continue
      const q = joint.node.rotationQuaternion!
      q.copyFrom(joint.base)
      for (const d of joint.drives) {
        const angle = pose[d.channel]
        if (!angle) continue
        Quaternion.RotationAxisToRef(d.axis, angle * d.share * DEG, this.turnBy)
        this.turnBy.multiplyToRef(q, q) // about the parent's axes: later turns do not inherit earlier ones' frames
      }
    }
    for (const [side, w] of this.swings) {
      if (only && !only.includes(`upperarm_${side}`)) continue
      const fwd = pose[`${side}Fwd`] ?? 0
      const out = pose[`${side}Out`] ?? 0
      if (!fwd && !out) continue
      this.swingTurn(w, this.aim(w, fwd, out)).multiplyToRef(w.joint.node.rotationQuaternion!, w.joint.node.rotationQuaternion!)
    }
  }
}
