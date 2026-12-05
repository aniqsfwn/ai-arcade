// Doors and drawers the detective works by hand. Heavy and quiet, as befits the house; everything runs on the frame's
// delta time. Starting values from the research report ("Props and object motion for Midnight Mansion" and "Springs
// for anything interruptible"), judged on screen:
// - door: the handle turns 35 degrees in 0.12 s, then the leaf swings: a spring (0.9 Hz, damping 0.78) follows a goal
//   eased from shut to open over 0.45 s, so the heavy leaf starts slowly, is 95 percent open after 0.8 s, swings
//   1.7 degrees past and settles (simulated: research timings 0.7 to 1.1 s and 1 to 2 degrees); the handle returns
//   during the first third of the swing; a door shuts against its frame and stops there. Reversing mid-swing keeps
//   the leaf's speed.
// - locked door: the handle turns a little and stops, the leaf gives two small pushes against the bolt (1.5 degrees
//   at 9 Hz over a quarter of a second).
// - drawer: sticks for the first 15 percent of the time (5 percent of the travel), slides out and eases to its stop in
//   0.6 s, knocks back 1 percent and settles; loose things inside lag behind by a frame or two.
import type { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { Vector3 } from '@babylonjs/core/Maths/math.vector'

export type MechanismSound = 'latch' | 'creak' | 'shut' | 'locked' | 'slide' | 'stop'

const DOOR = {
  handle: (35 * Math.PI) / 180, handleIn: 0.12, handleHold: 0.18, handleOut: 0.22,
  freq: 0.9, zeta: 0.78, ease: 0.45,
  locked: { handle: (14 * Math.PI) / 180, push: (1.5 * Math.PI) / 180, hz: 9, seconds: 0.25 },
}
const DRAWER = { seconds: 0.6, stick: 0.15, stickTravel: 0.05, contact: 0.8, rebound: 0.01, lag: 0.03, maxLag: 0.03 }

/** One step of an under-damped spring towards `goal` (closed form: stable at any frame time). */
function spring(s: { x: number; v: number }, goal: number, freqHz: number, zeta: number, dt: number) {
  const w = 2 * Math.PI * freqHz
  const a = w * zeta
  const al = w * Math.sqrt(1 - zeta * zeta)
  const x0 = s.x - goal
  const v0 = s.v
  const e = Math.exp(-a * dt)
  const c = Math.cos(al * dt)
  const sn = Math.sin(al * dt)
  s.x = goal + e * (x0 * c + ((v0 + a * x0) / al) * sn)
  s.v = e * (v0 * c - ((a * v0 + w * w * x0) / al) * sn)
}

const easeOut = (t: number) => 1 - (1 - t) * (1 - t) * (1 - t)
const smooth = (t: number) => t * t * (3 - 2 * t)
const clamp01 = (t: number) => Math.min(1, Math.max(0, t))

/** A door on a hinge: `pivot` turns about y; `handles` turn about their own x axis (lever handles, both faces). */
export class HingedDoor {
  private readonly leaf = { x: 0, v: 0 }
  /** Where the leaf is going (0 shut, 1 open), and the eased goal the spring follows there. */
  private target = 0
  private goal = 0
  private easeFrom = 0
  private easeT = Number.POSITIVE_INFINITY
  private pending: number | null = null
  private handleT = Number.POSITIVE_INFINITY
  private lockedT = Number.POSITIVE_INFINITY
  private movedLast = false

  constructor(readonly pivot: TransformNode, private readonly handles: TransformNode[], private readonly openAngle: number,
              private readonly sound: (kind: MechanismSound) => void = () => {}) {}

  /** Where it is going (true: open). */
  get open() {
    return (this.pending ?? this.target) === 1
  }

  /** 0 shut to 1 open (a little more during the overshoot). */
  get openness() {
    return this.leaf.x
  }

  get angle() {
    return this.pivot.rotation.y
  }

  /** Open or close it; `animate` false puts it there at once (restoring a saved game). */
  set(open: boolean, animate = true) {
    const goal = open ? 1 : 0
    if (!animate) {
      this.leaf.x = goal
      this.leaf.v = 0
      this.target = this.goal = goal
      this.easeT = Number.POSITIVE_INFINITY
      this.pending = null
      this.handleT = Number.POSITIVE_INFINITY
      this.pose()
      return
    }
    if (open && this.leaf.x < 0.02 && Math.abs(this.leaf.v) < 0.01) {
      // From shut: the handle turns first and the leaf follows once the latch is free.
      this.pending = 1
      this.handleT = 0
      this.sound('latch')
    } else {
      this.pending = null
      this.head(goal)
      if (open) this.sound('creak')
    }
  }

  /** Starts easing the goal from where it is now towards `target`. */
  private head(target: number) {
    this.target = target
    this.easeFrom = this.goal
    this.easeT = 0
  }

  /** Tried while locked: the handle stops short and the leaf gives against the bolt. */
  rattle() {
    this.lockedT = 0
    this.sound('locked')
  }

  /** Advances the motion; returns true while anything moved this frame. */
  update(dt: number): boolean {
    let moving = false
    if (this.handleT < DOOR.handleIn + DOOR.handleHold + DOOR.handleOut) {
      this.handleT += dt
      moving = true
      if (this.pending !== null && this.handleT >= DOOR.handleIn) {
        this.head(this.pending)
        this.pending = null
        this.sound('creak')
      }
    }
    if (this.lockedT < DOOR.locked.seconds) {
      this.lockedT += dt
      moving = true
    }
    if (this.easeT < DOOR.ease) {
      this.easeT = Math.min(DOOR.ease, this.easeT + dt)
      this.goal = this.easeFrom + (this.target - this.easeFrom) * smooth(this.easeT / DOOR.ease)
    }
    if (Math.abs(this.leaf.x - this.goal) > 1e-4 || Math.abs(this.leaf.v) > 1e-4 || this.goal !== this.target) {
      const wasOpen = this.leaf.x > 0
      spring(this.leaf, this.goal, DOOR.freq, DOOR.zeta, dt)
      if (this.leaf.x <= 0 && this.target === 0) {
        // The frame stops a closing door dead: no swing through it, and the latch catches.
        if (wasOpen) this.sound('shut')
        this.leaf.x = 0
        this.leaf.v = 0
        this.goal = 0
        this.easeT = Number.POSITIVE_INFINITY
      }
      moving = true
    } else {
      this.leaf.x = this.goal
      this.leaf.v = 0
    }
    if (moving || this.movedLast) this.pose()
    const moved = moving || this.movedLast
    this.movedLast = moving
    return moved
  }

  private pose() {
    let push = 0
    let handle = 0
    if (this.lockedT < DOOR.locked.seconds) {
      const t = this.lockedT
      push = DOOR.locked.push * Math.max(0, Math.sin(2 * Math.PI * DOOR.locked.hz * t)) * (1 - t / DOOR.locked.seconds)
      handle = DOOR.locked.handle * Math.sin(Math.PI * clamp01(t / DOOR.locked.seconds))
    }
    const t = this.handleT
    if (t < DOOR.handleIn) handle = DOOR.handle * easeOut(t / DOOR.handleIn)
    else if (t < DOOR.handleIn + DOOR.handleHold) handle = DOOR.handle
    else if (t < DOOR.handleIn + DOOR.handleHold + DOOR.handleOut) {
      handle = DOOR.handle * (1 - smooth((t - DOOR.handleIn - DOOR.handleHold) / DOOR.handleOut))
    }
    this.pivot.rotation.y = this.openAngle * this.leaf.x + Math.sign(this.openAngle) * push
    for (const lever of this.handles) lever.rotation.x = handle
  }
}

/** A drawer sliding along `axis` (world direction it opens in) by `travel` metres; `contents` ride in it. */
export class Drawer {
  private from = 0
  private to = 0
  private t = Number.POSITIVE_INFINITY
  private amount = 0 // 0 shut to 1 open
  private carried = 0 // where the loose contents are along the travel (metres), lagging the drawer
  private stopped = true
  private readonly closed: Vector3
  private readonly contentsHome: Vector3 | null
  /** The travel direction in the drawer's own space, for its contents (the drawer is not rotated: the same axis). */
  private readonly contentsAxis: Vector3

  constructor(readonly node: TransformNode, private readonly axis: Vector3, private readonly travel: number,
              private readonly contents: TransformNode | null = null,
              private readonly sound: (kind: MechanismSound) => void = () => {}) {
    this.closed = node.position.clone()
    this.contentsHome = contents?.position.clone() ?? null
    this.contentsAxis = axis
  }

  get open() {
    return this.to === 1
  }

  /** 0 shut to 1 open. */
  get openness() {
    return this.amount
  }

  set(open: boolean, animate = true) {
    const to = open ? 1 : 0
    if (!animate) {
      this.from = this.to = this.amount = to
      this.t = Number.POSITIVE_INFINITY
      this.carried = to * this.travel
      this.pose()
      return
    }
    this.from = this.amount
    this.to = to
    this.t = 0
    this.stopped = false
    this.sound('slide')
  }

  update(dt: number): boolean {
    const lagging = Math.abs(this.carried - this.amount * this.travel) > 1e-4
    if (this.t >= DRAWER.seconds && !lagging) return false
    if (this.t < DRAWER.seconds) {
      this.t = Math.min(DRAWER.seconds, this.t + dt)
      const u = this.t / DRAWER.seconds
      this.amount = this.from + (this.to - this.from) * this.curve(u)
      if (!this.stopped && u >= DRAWER.contact) {
        this.stopped = true
        this.sound('stop')
      }
    }
    // The loose things inside follow the drawer a frame or two late (a 30 ms half-life), never more than 3 cm.
    const want = this.amount * this.travel
    this.carried += (want - this.carried) * (1 - Math.exp((-Math.LN2 * dt) / DRAWER.lag))
    this.carried = Math.min(want + DRAWER.maxLag, Math.max(want - DRAWER.maxLag, this.carried))
    this.pose()
    return true
  }

  /** Share of the way from start to end at time share `u`: stick, slide to the stop, knock back a little, settle. */
  private curve(u: number): number {
    if (u < DRAWER.stick) return DRAWER.stickTravel * (u / DRAWER.stick) ** 2
    if (u < DRAWER.contact) {
      const k = (u - DRAWER.stick) / (DRAWER.contact - DRAWER.stick)
      return DRAWER.stickTravel + (1 - DRAWER.stickTravel) * (1 - (1 - k) * (1 - k))
    }
    return 1 - DRAWER.rebound * Math.sin(Math.PI * (u - DRAWER.contact) / (1 - DRAWER.contact))
  }

  private pose() {
    const along = this.amount * this.travel
    this.node.position.copyFrom(this.closed.add(this.axis.scale(along)))
    if (this.contents && this.contentsHome) {
      // Contents are children of the drawer: offset them back along the drawer's travel by how far they lag.
      const lag = this.carried - along
      this.contents.position.copyFrom(this.contentsHome.add(this.contentsAxis.scale(lag)))
    }
  }
}
