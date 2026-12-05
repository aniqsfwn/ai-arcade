// Fridge Wars in 3D (steps 1 and 2 of the playable round): the dressed studio, the fridge the player opens (the door on
// a spring, the fridge squashing a little when it is slammed), the food the player picks landing on the worktop (its
// model, or a simple stand-in in its colour), and the whole cast on their marks: Rocco at his station, Ida by the
// fridge, Juniper and Montague at the judges' table. During a round the stored events are played as a staged show
// (show.ts): each beat cuts the camera, starts a clip from Blender, sets faces and props. Every motion runs on delta
// time; the frame rate is capped at 60 (the cap holds on any refresh rate, as in Midnight Mansion's runtime).
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { ArcRotateCamera } from '@babylonjs/core/Cameras/arcRotateCamera'
import { Quaternion, Vector3 } from '@babylonjs/core/Maths/math.vector'
import { PointerEventTypes } from '@babylonjs/core/Events/pointerEvents'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import '@babylonjs/core/Culling/ray'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { InstancedMesh } from '@babylonjs/core/Meshes/instancedMesh'
import type { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import { FOOD_SIZE, FRIDGE_X, FRIDGE_Z, StudioSet, ease, lightAndLook, type Shot } from './studioSet'
import { castUrl } from './cast'
import { CastMember, type Placement } from './cast3d'
import { ITEM_LOOK, RISER, contactShadow } from './dressing'
import { Show, type Beat, type ShotName, type ShowEvent, type Who } from './show'
import { prefersReducedMotion, springUnder, type Spring } from './springs'

export type StudioShot = ShotName | 'fridge'

/** The food models there are (food.glb), by the catalogue's model name; the others stand in as simple shapes. */
const FOOD_MODELS = new Set(['tomato', 'carrot', 'egg', 'lemon', 'orange', 'peach', 'corn', 'cucumber'])
const BOARD = new Vector3(-0.62, 0.96, 0.06)        // the chopping board on the worktop (station.glb's socket)
const TOP = 0.937

// The cast's marks. Rocco: centred on the board (the clips put it straight in front of him, 0.55 m out), as close
// as the worktop lets his belly come. Ida: beside the fridge, turned to it. The judges: behind
// their table, facing where it faces.
/** The take for each feeling (+ stretches up, - squashes); the size is judged in the saved pictures. */
const TAKES: Partial<Record<string, number>> = { surprised: 1, excited: 1, happy: 0.75, disappointed: -0.8,
  frustrated: -0.7 }
/** The knife and the spoon popping into his hand (starting values, not sourced: Fridge Wars' props spring
 * at 3 to 5 Hz with a damping ratio of 0.25 to 0.5). */
const PROP_POP = { hz: 4, zeta: 0.4 }
// The judges stand on a riser behind their desk (dressing.RISER), so their chests and hands clear its top
// (0.86 m) from a level camera; the same height as clips.RISER, where Montague's tasting reaches the dish on the desk.
const DESK_TOP = 0.86
/** How far each character's upper lids are held open at rest (eyeWide), so a lid covers at most about 15 percent of
 * the iris (judged in the close-ups). */
const LIDS: Record<Who, number> = { chef: 0.3, inspector: 0.3, nutritionist: 0.5, critic: 0.6 }
const MARKS: Record<Who, (table: Vector3, tableYaw: number) => Placement> = {
  chef: () => ({ position: new Vector3(BOARD.x, 0, -0.68), yaw: 0 }),
  inspector: () => ({ position: new Vector3(FRIDGE_X - 0.62, 0, FRIDGE_Z + 0.75), yaw: 0.5 }),
  nutritionist: (t, yaw) => ({ position: behind(t, yaw, 0.45).add(new Vector3(0, RISER, 0)), yaw }),
  critic: (t, yaw) => ({ position: behind(t, yaw, -0.45).add(new Vector3(0, RISER, 0)), yaw }),
}
/** The tasting: the dish hops from the worktop to the desk in front of Montague, he dips his fork and
 * lifts it to his mouth (his clip `taste`, 1.2 s), chews, and reacts when the score comes up. Seconds from its start. */
const TASTE = { hop: 0.7, hopHeight: 0.45, clip: 0.55, bite: 0.55 + 0.67, chew: 0.9, forkOff: 0.55 + 1.2 }
function behind(table: Vector3, yaw: number, side: number): Vector3 {
  const local = new Vector3(side, 0, -0.62)
  const rotated = new Vector3(local.x * Math.cos(yaw) + local.z * Math.sin(yaw), 0,
    -local.x * Math.sin(yaw) + local.z * Math.cos(yaw))
  return new Vector3(table.x + rotated.x, 0, table.z + rotated.z)
}

const DOOR = { hz: 2.2, zeta: 0.55, openDeg: 120, peek: 0.04, restitution: 0.33, squash: 0.04 }
const POP = { hz: 3.2, zeta: 0.4, stagger: 0.06 }

interface Placed {
  node: InstancedMesh
  scale: Spring
  size: number
  goal: number
  delay: number
  slot: number
}

export interface StudioStats {
  fps: number
  frameMs: number
  p95Ms: number
  drawCalls: number
  activeMeshes: number
  cameraTriangles: number
  shadowTriangles: number
  triangles: number
  cpuFrameMs: number
  frameCap: number
}

export class KitchenStudio {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: ArcRotateCamera
  ready: Promise<void>
  onFridgeClick: (() => void) | null = null
  /** Called when a beat of the show starts (the page shows its caption). */
  onBeat: ((beat: Beat) => void) | null = null
  private readonly set: StudioSet
  private readonly inst: SceneInstrumentation
  private readonly reduceMotion = prefersReducedMotion()
  private readonly frameCap = 60
  private mustDraw = true
  private frameTimes: number[] = []
  private shots: Record<StudioShot, Shot> = {} as Record<StudioShot, Shot>
  private move: { from: Shot; to: Shot; t: number; duration: number } | null = null
  private door: Spring = { x: 0, v: 0 }
  private doorOpen = false
  private hovering = false
  private squash: Spring = { x: 0, v: 0 }
  private interiorHidden: boolean | null = null
  private worktop = new Map<string, Placed>()
  private wanted = new Map<string, string>()          // catalogue id -> model name
  private cast = new Map<Who, CastMember>()
  private looks = new Map<Who, { kind: string; t: number }>()
  /** The props from the cast's own files (each under a hand's socket bone) and the plate the dish sits on when nobody
   * holds it (a copy of Rocco's, on the worktop or the judges' desk). */
  private props: { held: Map<string, AbstractMesh>; freePlate: Mesh | null; fork: AbstractMesh | null } | null = null
  private propScale = new Map<string, Spring>()
  /** The dish's food rides on this node, under whichever plate shows it. */
  private dishNode: TransformNode | null = null
  /** Where the free plate is going: the worktop, or the desk after a hop. */
  private plateTrip: { from: Vector3; to: Vector3; t: number } | null = null
  private platePlace: 'board' | 'desk' = 'board'
  private tasting: { t: number; bitten: boolean; chewed: boolean } | null = null
  private castNames: Record<string, { name: string; role: string }> = {}
  private faces = new Map<Who, string>()
  private showSpeed = 1
  private dish: InstancedMesh[] = []
  private show: Show | null = null
  private shotName: StudioShot = 'wide'

  constructor(canvas: HTMLCanvasElement) {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true, antialias: true })
    this.engine.setHardwareScalingLevel(1 / Math.min(window.devicePixelRatio || 1, 1.5))
    this.scene = new Scene(this.engine)
    this.camera = new ArcRotateCamera('cam', Math.PI / 2, 1.2, 7, new Vector3(0, 1, 0), this.scene)
    this.camera.fov = 0.72
    this.camera.minZ = 0.03
    this.camera.maxZ = 60
    this.inst = new SceneInstrumentation(this.scene)
    this.inst.captureFrameTime = true
    const shadows = lightAndLook(this.scene, this.camera)
    this.set = new StudioSet(this.scene, shadows)
    this.ready = this.load(shadows)
    this.listen(canvas)
    let last = performance.now()
    let due = last
    this.engine.runRenderLoop(() => {
      const now = performance.now()
      const cap = this.frameCap
      if (cap && !this.mustDraw && now < due - 1) return
      const interval = cap ? 1000 / cap : 0
      due = cap && now - due < interval ? due + interval : now + interval
      this.mustDraw = false
      const raw = (now - last) / 1000
      last = now
      this.frameTimes.push(raw * 1000)
      if (this.frameTimes.length > 600) this.frameTimes.shift()
      this.update(Math.min(raw, 1 / 15))
      this.scene.render()
    })
  }

  private async load(shadows: ShadowGenerator): Promise<void> {
    await this.set.load()
    const { table, tableYaw } = this.set.dressing
    const who: Who[] = ['chef', 'inspector', 'nutritionist', 'critic']
    const members = await Promise.all(who.map((w) => CastMember.load(this.scene, w,
      castUrl('merged', w), MARKS[w](table, tableYaw),
      shadows)))
    who.forEach((w, i) => this.cast.set(w, members[i]!))
    for (const member of members) member.motionScale = this.reduceMotion ? 0.25 : 1
    who.forEach((w, i) => { members[i]!.lidOpen = LIDS[w] })
    // soft dark pools where the cast and the big pieces meet the floor
    for (const member of members) contactShadow(this.scene, member.root.position, 0.9, 0.7, member.root.rotation.y)
    contactShadow(this.scene, new Vector3(FRIDGE_X, 0, FRIDGE_Z + 0.08), 1.3, 1.2)
    contactShadow(this.scene, new Vector3(0, 0, 0.04), 6.3, 1.5)
    for (const material of this.scene.materials) {
      if (material instanceof PBRMaterial) material.maxSimultaneousLights = 8
    }
    for (const m of this.set.fridgeMeshes) m.isPickable = true
    this.makeProps()
    this.makeShots()
    this.placeScoreboards()
    this.cast.get('chef')!.setFace('happy', 0.35)
    this.applyShot(this.shots.wide)
    await this.scene.whenReadyAsync()
  }

  private makeShots(): void {
    const at = (w: Who, up: number) => this.cast.get(w)!.root.position.add(new Vector3(0, up, 0))
    const { table, tableYaw } = this.set.dressing
    const front = Math.atan2(Math.cos(tableYaw), Math.sin(tableYaw))   // the camera's alpha in front of the table
    this.shots = {
      // all four in sight, the station about two thirds of the width
      wide: { target: new Vector3(-0.35, 1.0, 0.45), alpha: Math.PI / 2 - 0.03, beta: 1.2, radius: 7.0 },
      station: { target: at('chef', 1.1).add(new Vector3(0.1, 0, 0.35)), alpha: Math.PI / 2 - 0.3, beta: 1.12,
        radius: 2.7 },
      inspector: { target: at('inspector', 1.25).add(new Vector3(0.35, 0, 0)), alpha: Math.PI / 2 - 0.55, beta: 1.3,
        radius: 2.6 },
      // Level, at the judges' eye height on their riser, both judges, the dish on the desk and the
      // scoreboard beside them (stood on its post facing this camera: placeScoreboards)
      judges: { target: new Vector3(table.x, 1.45, table.z).add(behind(Vector3.Zero(), tableYaw, 0).scale(0.45))
        .add(this.screenLeft(front).scale(0.55)), alpha: front + 0.1, beta: Math.PI / 2 - 0.02, radius: 4.3 },
      nutritionist: { target: at('nutritionist', 1.45), alpha: front - 0.15, beta: 1.3, radius: 1.9 },
      critic: { target: at('critic', 1.35), alpha: front + 0.15, beta: 1.3, radius: 1.9 },
      // the end of the round: fitted to the picture each time it is used (closingShot)
      closing: { target: new Vector3(-0.35, 1.0, 0.45), alpha: Math.PI / 2 - 0.03, beta: 1.42, radius: 8 },
      // picking: the open fridge on the right of the picture, the fridge panel on the left
      fridge: { target: new Vector3(FRIDGE_X + 1.0, 1.15, FRIDGE_Z + 0.45), alpha: Math.PI / 2 - 0.3, beta: 1.36,
        radius: 3.2 },
    }
  }

  /** The props come from the cast's files (built in Blender, each parented to its hand's socket bone and
   * placed against the grip in its clip). The page only shows and hides them. The free plate is a copy of Rocco's
   * plate, outside his hand: it keeps the file's mirror (a scaling of -1 in z) so its faces stay the right way out,
   * and the dish's node under either plate undoes it, so the food instances are not drawn inside out. */
  /** The direction that is screen-left for a camera at `alpha` looking at its target. */
  private screenLeft(alpha: number): Vector3 {
    const forward = new Vector3(-Math.cos(alpha), 0, -Math.sin(alpha))
    return Vector3.Cross(Vector3.Up(), forward).normalize().scale(-1)
  }

  /** The scoreboard stands beside the judges' desk on the camera's left, facing the judges' camera. */
  private placeScoreboards(): void {
    const shot = this.shots.judges
    const { table, tableYaw } = this.set.dressing
    const front = Math.atan2(Math.cos(tableYaw), Math.sin(tableYaw))
    const at = new Vector3(table.x, 0, table.z).add(behind(Vector3.Zero(), tableYaw, 0).scale(0.6))
      .add(this.screenLeft(front).scale(1.75))
    at.y = 1.8
    const eye = shot.target.add(new Vector3(Math.cos(shot.alpha) * Math.sin(shot.beta), Math.cos(shot.beta),
      Math.sin(shot.alpha) * Math.sin(shot.beta)).scale(shot.radius))
    const facing = eye.subtract(at)
    facing.y = 0
    this.set.dressing.placeScoreboard(at, facing.normalize())
  }

  private makeProps(): void {
    const chef = this.cast.get('chef')
    const critic = this.cast.get('critic')
    if (!chef) return
    const held = new Map(chef.props)
    const plate = held.get('plate')
    let freePlate: Mesh | null = null
    if (plate instanceof Mesh) {
      freePlate = plate.clone('plate_free', null, true)
      freePlate.rotationQuaternion = Quaternion.Identity()
      freePlate.scaling.set(1, 1, -1)
      freePlate.position.set(BOARD.x, TOP + 0.005, BOARD.z + 0.22)
      freePlate.setEnabled(false)
      freePlate.receiveShadows = true
      this.set.castShadow(freePlate)
    }
    this.dishNode = new TransformNode('dish', this.scene)
    this.dishNode.scaling.set(1, 1, -1)
    if (freePlate) this.dishNode.parent = freePlate
    this.props = { held, freePlate, fork: critic?.props.get('fork') ?? null }
  }

  private listen(canvas: HTMLCanvasElement): void {
    const isFridge = (mesh: AbstractMesh | null) => !!mesh && this.set.fridgeMeshes.includes(mesh as never)
    this.scene.onPointerObservable.add((info) => {
      if (this.show) return
      if (info.type === PointerEventTypes.POINTERTAP && isFridge(info.pickInfo?.pickedMesh ?? null)) {
        this.onFridgeClick?.()
      } else if (info.type === PointerEventTypes.POINTERMOVE) {
        const hit = this.scene.pick(this.scene.pointerX, this.scene.pointerY, (m) => isFridge(m))
        this.hovering = !!hit?.hit
        canvas.style.cursor = this.hovering ? 'pointer' : ''
      }
    })
  }

  setFridge(open: boolean): void {
    this.doorOpen = open
    this.goTo(open ? 'fridge' : 'wide', open ? 1.1 : 1.3)
  }

  goTo(shot: StudioShot, duration = 1.4): void {
    const to = this.shots[shot]
    if (!to) return
    this.shotName = shot
    const c = this.camera
    const from: Shot = { target: c.target.clone(), alpha: c.alpha, beta: c.beta, radius: c.radius }
    c.targetScreenOffset.set(0, 0)
    if (duration <= 0) this.applyShot(to)
    else this.move = { from, to, t: 0, duration }
  }

  private applyShot(s: Shot): void {
    this.camera.target.copyFrom(s.target)
    this.camera.alpha = s.alpha
    this.camera.beta = s.beta
    this.camera.radius = s.radius
    const halfWidth = s.radius * Math.tan(this.camera.fov / 2) * this.engine.getAspectRatio(this.camera)
    this.camera.targetScreenOffset.set((s.screenX ?? 0) * 2 * halfWidth, 0)
    this.move = null
  }

  /** The closing shot: all four people and the fridge inside the left 60 percent of the picture, their
   * middle a third of the way across (the result card takes the right third), the camera low and near enough that
   * the floor takes about a fifth of the picture. Fitted to the picture's current shape each time it is used. */
  private closingShot(): Shot {
    const fov = this.camera.fov
    const aspect = this.engine.getAspectRatio(this.camera)
    const t = Math.tan(fov / 2)
    const people = [...this.cast.values()].map((m) => m.root.position)
    const fridge = new Vector3(FRIDGE_X, 0, FRIDGE_Z)
    const feet = [...people, fridge]
    const tops = [...people.map((p) => p.add(new Vector3(0, 1.95, 0))), fridge.add(new Vector3(0, 1.95, 0))]
    const alpha = Math.PI / 2 - 0.03
    const beta = 1.42
    const project = (shot: Shot, p: Vector3) => {
      const dir = new Vector3(Math.cos(shot.alpha) * Math.sin(shot.beta), Math.cos(shot.beta),
        Math.sin(shot.alpha) * Math.sin(shot.beta))
      const eye = shot.target.add(dir.scale(shot.radius))
      const f = shot.target.subtract(eye).normalize()
      const r = Vector3.Cross(Vector3.Up(), f).normalize()
      const u = Vector3.Cross(f, r)
      const v = p.subtract(eye)
      const z = Vector3.Dot(v, f)
      return { x: Vector3.Dot(v, r) / (z * t * aspect), y: Vector3.Dot(v, u) / (z * t) }
    }
    const centre = feet.reduce((a, b) => a.add(b), Vector3.Zero()).scale(1 / feet.length)
    const shot: Shot = { target: new Vector3(centre.x, 1.0, centre.z), alpha, beta, radius: 8, screenX: -1 / 6 }
    for (let pass = 0; pass < 4; pass++) {
      // centre the group across the picture, then fit its width to 60 percent (with a margin for arms and the table)
      const xs = [...feet, ...tops].map((p) => project(shot, p).x)
      const mid = (Math.max(...xs) + Math.min(...xs)) / 2
      const forward = new Vector3(-Math.cos(alpha), 0, -Math.sin(alpha))
      const right = Vector3.Cross(Vector3.Up(), forward).normalize()
      shot.target.addInPlace(right.scale(mid * shot.radius * t * aspect))
      const span = Math.max(...xs) - Math.min(...xs) + 0.16
      shot.radius *= span / 1.2
      // the feet a fifth of the way up from the bottom edge, so the floor in front of them takes about a fifth
      const footY = Math.min(...feet.map((p) => project(shot, p).y))
      shot.target.y += (footY - (-1 + 0.4)) * shot.radius * t
    }
    return shot
  }

  setPicked(items: Record<string, string>): void {
    this.wanted = new Map(Object.entries(items))
    if (!this.doorOpen) this.syncWorktop()
  }

  /** Start the staged show from the round's events (call again with each new batch of events). */
  /** Fast forward: 2 plays the show's beats at twice their time, 1 at their reading time. */
  setShowSpeed(speed: number): void {
    this.showSpeed = speed
    if (this.show) this.show.speed = speed
  }

  playEvents(events: ShowEvent[], cast: Record<string, { name: string; role: string }>): void {
    this.castNames = cast
    if (!this.show) {
      this.show = new Show(cast, (beat) => this.perform(beat))
      this.show.speed = this.showSpeed
      this.hovering = false
    }
    this.show.push(events)
  }

  get showState(): { beat: string | null; finished: boolean; played: string[]; timeline: unknown[] } {
    return { beat: this.show?.beat?.key ?? null, finished: this.show?.finished ?? false,
      played: this.show?.played ?? [], timeline: this.show?.timeline ?? [] }
  }

  /** Back to picking: the show over, everyone at rest, the dish cleared. */
  resetShow(): void {
    this.show = null
    this.clearDish()
    this.set.dressing.showScore(null, 7)
    for (const [who, member] of this.cast) {
      member.play('idle')
      member.setFace('neutral')
      this.looks.delete(who)
    }
    this.faces.clear()
    this.cast.get('chef')?.setFace('happy', 0.35)
    this.goTo('wide', 1.2)
  }

  private perform(beat: Beat): void {
    // a cut, not a move: each beat opens on its own shot
    this.shotName = beat.shot
    this.applyShot(beat.shot === 'closing' ? this.closingShot() : this.shots[beat.shot])
    // the judges look ahead again until the next verdict; a new recipe puts the plate back on the worktop
    for (const w of ['critic', 'nutritionist'] as Who[]) this.cast.get(w)!.aim = null
    if (beat.stage === 'creating_recipe' && this.platePlace === 'desk') this.dishToBoard()
    // the tasting starts with the first judging beat that finds a dish (the working beat or the critic's line)
    if (beat.stage === 'judging' && this.dish.length && this.platePlace === 'board' && !this.tasting) {
      this.sendDishToDesk()
      this.tasting = { t: 0, bitten: false, chewed: false }
    }
    for (const [who, act] of Object.entries(beat.acts) as [Who, NonNullable<Beat['acts'][Who]>][]) {
      const member = this.cast.get(who)
      if (!member || !act) continue
      if (act.clip) member.play(act.clip)
      if (act.face) member.setFace(act.face, act.face === 'neutral' ? 0 : 0.9)
      // a new strong feeling gets a take: a stretch up for surprise and joy, a squash for disappointment
      if (act.face && act.face !== this.faces.get(who) && TAKES[act.face]) member.react(TAKES[act.face]!)
      if (act.face) this.faces.set(who, act.face)
      this.looks.set(who, { kind: act.look ?? 'none', t: 0 })
    }
    // the one whose line is on screen talks while it can be read (about 16 characters a second)
    const speaker = (Object.keys(this.castNames) as Who[]).find((w) => this.castNames[w]?.name === beat.caption.who)
    if (speaker) this.cast.get(speaker)?.say(Math.min(beat.seconds * 0.85, 0.5 + beat.caption.text.length / 16))
    if (beat.dish) this.serveDish(beat.dish)
    if (beat.score !== undefined) {
      this.set.dressing.showScore(beat.score, beat.pass ?? 7)
      this.reactToScore(beat.score)
    }
    this.onBeat?.(beat)
  }

  private serveDish(dish: NonNullable<Beat['dish']>): void {
    this.clearDish()
    this.dishToBoard()
    const plate = this.dishNode
    if (!plate) return
    dish.foods.slice(0, 5).forEach((food, i) => {
      const angle = (i / Math.max(1, Math.min(5, dish.foods.length))) * Math.PI * 2
      const at = new Vector3(Math.cos(angle) * 0.06, 0.02, Math.sin(angle) * 0.06)
      const node = FOOD_MODELS.has(food.model)
        ? this.set.placeInstance(food.model, at, angle, `dish_${i}`, 0, false)
        : this.set.standIns.place('round', categoryColour(food.category), at, 0.05, angle, `dish_${i}`)
      if (!node) return
      node.parent = plate
      node.scaling.setAll(FOOD_MODELS.has(food.model) ? 0.7 : 0.05)
      this.dish.push(node)
    })
  }

  private clearDish(): void {
    for (const node of this.dish) node.dispose()
    this.dish = []
  }

  private syncWorktop(): void {
    let delay = 0.35
    for (const [id, placed] of this.worktop) {
      if (!this.wanted.has(id) && placed.goal > 0) {
        placed.goal = 0
        placed.scale.v += 3
      }
    }
    for (const [id, model] of this.wanted) {
      const existing = this.worktop.get(id)
      if (existing && existing.goal > 0) continue
      existing?.node.dispose()
      const slot = this.freeSlot()
      // a row along the worktop beside the board, two deep
      const at = new Vector3(BOARD.x - 0.42 - (slot % 6) * 0.17, TOP, 0.18 - Math.floor(slot / 6) * 0.17)
      let node: InstancedMesh | null
      let size = 1
      if (FOOD_MODELS.has(model)) {
        const r = FOOD_SIZE[model]?.r ?? 0.045
        node = this.set.placeInstance(model, at.add(new Vector3(0, r * 0.8, 0)), slot * 1.3, `worktop_${id}`, 0,
          false)
      } else {
        const [shape, colour] = ITEM_LOOK[id] ?? ['round', '#C8B08A']
        size = shape === 'box' ? 0.12 : shape === 'bottle' ? 0.08 : 0.09
        node = this.set.standIns.place(shape, colour, at, size, slot * 0.7, `worktop_${id}`)
      }
      if (!node) continue
      node.scaling.setAll(0)
      this.worktop.set(id, { node, scale: { x: 0, v: 0 }, size, goal: 1, delay, slot })
      delay += POP.stagger
    }
  }

  private freeSlot(): number {
    const used = new Set([...this.worktop.values()].filter((p) => p.goal > 0).map((p) => p.slot))
    let slot = 0
    while (used.has(slot)) slot++
    return slot
  }

  resize(): void {
    this.engine.resize()
    this.mustDraw = true
  }

  private update(dt: number): void {
    const zeta = (z: number) => (this.reduceMotion ? 1 : z)
    if (this.move) {
      const m = this.move
      m.t += m.duration > 0 ? dt / m.duration : 1
      const e = ease(Math.min(1, m.t))
      this.camera.target = Vector3.Lerp(m.from.target, m.to.target, e)
      this.camera.alpha = m.from.alpha + (m.to.alpha - m.from.alpha) * e
      this.camera.beta = m.from.beta + (m.to.beta - m.from.beta) * e
      this.camera.radius = m.from.radius + (m.to.radius - m.from.radius) * e
      if (m.t >= 1) {
        this.move = null
        if (!this.doorOpen) this.syncWorktop()
      }
    }
    this.updateDoor(dt, zeta)
    for (const [id, placed] of this.worktop) {
      if (placed.delay > 0) {
        placed.delay -= dt
        continue
      }
      springUnder(placed.scale, placed.goal, POP.hz, zeta(POP.zeta), dt)
      if (placed.goal === 0 && placed.scale.x <= 0.02) {
        placed.node.dispose()
        this.worktop.delete(id)
        continue
      }
      placed.node.scaling.setAll(Math.max(0, placed.scale.x) * placed.size)
    }
    this.show?.update(dt)
    for (const [who, member] of this.cast) {
      member.update(dt, this.reduceMotion)
      const look = this.looks.get(who)
      if (look) {
        look.t += dt
        const t = look.t
        member.headYaw = look.kind === 'scan' ? 0.35 * Math.sin(t * 1.6)
          : look.kind === 'shake' ? 0.28 * Math.sin(t * 13) * Math.exp(-t * 2.2) : 0
        member.headPitch = look.kind === 'nod' ? 0.12 * Math.max(0, Math.sin(t * 5)) * Math.exp(-t * 0.8)
          : look.kind === 'down' ? 0.12 : 0
        member.headRoll = look.kind === 'tilt' ? 0.16 * Math.min(1, t / 0.35) : 0
      }
    }
    this.updateTasting(dt)
    this.updateProps(dt)
  }

  private updateDoor(dt: number, zeta: (z: number) => number): void {
    const goal = this.doorOpen ? 1 : this.hovering ? DOOR.peek : 0
    const before = this.door.v
    springUnder(this.door, goal, DOOR.hz, zeta(DOOR.zeta), dt)
    if (this.door.x < 0) {
      this.door.x = -this.door.x * DOOR.restitution
      this.door.v = -this.door.v * DOOR.restitution
      if (before < -0.8 && !this.reduceMotion) this.squash.v -= Math.min(2.5, -before) * DOOR.squash * 25
    }
    const shut = this.door.x < 0.003 && Math.abs(this.door.v) < 0.01
    if (this.set.fridgeFood.length && shut !== this.interiorHidden) {
      this.interiorHidden = shut
      for (const food of this.set.fridgeFood) food.setEnabled(!shut)
    }
    const hinge = this.set.doorHinge
    if (hinge) {
      hinge.rotationQuaternion = null
      hinge.rotation.y = this.door.x * (DOOR.openDeg * Math.PI / 180)
    }
    springUnder(this.squash, 0, 5, zeta(0.3), dt)
    const fridge = this.set.fridgeRoot
    if (fridge) {
      const sy = 1 + Math.max(-DOOR.squash, Math.min(DOOR.squash, this.squash.x))
      fridge.scaling.set(1 / Math.sqrt(sy), sy, 1 / Math.sqrt(sy) * (fridge.scaling.z < 0 ? -1 : 1))
    }
  }

  /** Rocco's knife shows while he chops, the spoon and the pan while he stirs, his plate while he presents, each
   * popping in and out on a spring; the dish moves to the plate that shows. Montague's fork shows while he tastes. */
  private updateProps(dt: number): void {
    const chef = this.cast.get('chef')
    if (!chef || !this.props) return
    const clip = chef.clip
    const zeta = this.reduceMotion ? 1 : PROP_POP.zeta
    const wantedFor: Record<string, boolean> = { knife: clip === 'chop', spoon: clip === 'stir', pan: clip === 'stir',
      plate: clip === 'present' && this.dish.length > 0 }
    for (const [name, prop] of this.props.held) {
      const spring = this.propScale.get(name) ?? { x: 0, v: 0 }
      this.propScale.set(name, spring)
      const wanted = wantedFor[name] ?? false
      springUnder(spring, wanted ? 1 : 0, PROP_POP.hz, zeta, dt)
      const size = Math.max(0, spring.x)
      prop.setEnabled(wanted || size > 0.02)
      prop.scaling.setAll(Math.max(size, 1e-3))
    }
    const fork = this.props.fork
    if (fork) {
      const spring = this.propScale.get('fork') ?? { x: 0, v: 0 }
      this.propScale.set('fork', spring)
      const wanted = !!this.tasting && this.tasting.t >= TASTE.clip - 0.1 && this.tasting.t < TASTE.forkOff
      springUnder(spring, wanted ? 1 : 0, PROP_POP.hz, zeta, dt)
      fork.setEnabled(wanted || spring.x > 0.02)
      fork.scaling.setAll(Math.max(spring.x, 1e-3))
    }
    // the dish: on Rocco's plate while he presents it, else on the free plate (on the worktop or the desk)
    const free = this.props.freePlate
    const heldPlate = this.props.held.get('plate')
    if (this.dishNode && free) {
      const presenting = wantedFor.plate && heldPlate
      const parent = presenting ? heldPlate! : free
      if (this.dishNode.parent !== parent) {
        this.dishNode.parent = parent
        this.dishNode.position.setAll(0)
      }
      free.setEnabled(this.dish.length > 0 && !presenting)
    }
    if (free && this.plateTrip) {
      const trip = this.plateTrip
      trip.t = Math.min(1, trip.t + dt / TASTE.hop)
      const e = trip.t * trip.t * (3 - 2 * trip.t)
      free.position = Vector3.Lerp(trip.from, trip.to, e).add(new Vector3(0, Math.sin(Math.PI * trip.t) *
        TASTE.hopHeight, 0))
      if (trip.t >= 1) this.plateTrip = null
    }
  }

  /** The dish hops from the worktop onto the judges' desk in front of Montague (before he tastes). */
  private sendDishToDesk(): void {
    const free = this.props?.freePlate
    const critic = this.cast.get('critic')
    if (!free || !critic || this.platePlace === 'desk') return
    const yaw = critic.root.rotation.y
    const forward = new Vector3(Math.sin(yaw), 0, Math.cos(yaw))
    const to = new Vector3(critic.root.position.x, DESK_TOP + 0.005, critic.root.position.z)
      .add(forward.scale(0.445))
    this.plateTrip = { from: free.position.clone(), to, t: 0 }
    this.platePlace = 'desk'
  }

  private dishToBoard(): void {
    const free = this.props?.freePlate
    if (!free) return
    this.plateTrip = null
    this.platePlace = 'board'
    free.position.set(BOARD.x, TOP + 0.005, BOARD.z + 0.22)
  }

  /** The tasting's timeline: the hop, the clip and the fork, the chew. */
  private updateTasting(dt: number): void {
    const tasting = this.tasting
    const critic = this.cast.get('critic')
    if (!tasting || !critic) return
    const before = tasting.t
    tasting.t += dt
    if (before < TASTE.clip && tasting.t >= TASTE.clip) critic.play('taste', 0.15, true)
    if (!tasting.bitten && tasting.t >= TASTE.bite) {
      tasting.bitten = true
      critic.chew(TASTE.chew)
    }
    if (tasting.t > TASTE.forkOff + 1) this.tasting = null
  }

  /** Montague's reaction to his own score: under 5 a grimace and a head shake, 5 or 6 a pressed mouth
   * and a small tilt, 7 and over a nod and a smile. He looks at the camera; Juniper looks at him. */
  private reactToScore(score: number): void {
    const critic = this.cast.get('critic')
    const nutritionist = this.cast.get('nutritionist')
    if (!critic) return
    critic.aim = this.camera.position.clone()
    if (score < 5) {
      critic.setFace('frustrated', 0.95)
      critic.setKeys({})
      this.looks.set('critic', { kind: 'shake', t: 0 })
    } else if (score <= 6) {
      critic.setFace('thinking', 0.5)
      critic.setKeys({ mouthPressLeft: 0.8, mouthPressRight: 0.8 })
      this.looks.set('critic', { kind: 'tilt', t: 0 })
    } else {
      critic.setFace('happy', 0.95)
      critic.setKeys({})
      this.looks.set('critic', { kind: 'nod', t: 0 })
    }
    if (nutritionist) nutritionist.aim = critic.at('head').add(new Vector3(0, 0.12, 0))
  }

  stats(): StudioStats {
    const times = [...this.frameTimes]
    const sorted = [...times].sort((a, b) => a - b)
    const round = (x: number) => Math.round(x * 100) / 100
    const mean = times.reduce((a, b) => a + b, 0) / Math.max(1, times.length)
    const active = this.scene.getActiveMeshes()
    let camera = 0
    for (let i = 0; i < active.length; i++) camera += active.data[i]!.getTotalIndices() / 3
    const all = this.scene.getActiveIndices() / 3
    return {
      fps: Math.round(1000 / Math.max(1e-3, mean)),
      frameMs: round(mean),
      p95Ms: round(sorted[Math.floor(sorted.length * 0.95)] ?? 0),
      drawCalls: this.inst.drawCallsCounter.current,
      activeMeshes: active.length,
      cameraTriangles: Math.round(camera),
      shadowTriangles: Math.max(0, Math.round(all - camera)),
      triangles: Math.round(all),
      cpuFrameMs: round(this.inst.frameTimeCounter.lastSecAverage),
      frameCap: this.frameCap,
    }
  }

  resetStats(): void {
    this.frameTimes = []
  }

  state(): Record<string, unknown> {
    return { doorOpen: this.doorOpen, door: Math.round(this.door.x * 100) / 100, worktop: [...this.worktop.keys()],
      camera: this.move ? 'moving' : 'still', shot: this.shotName,
      binsShown: this.set.fridgeFood.filter((f) => f.isEnabled()).length, bins: this.set.fridgeFood.length,
      clips: Object.fromEntries([...this.cast].map(([w, m]) => [w, m.clip])), show: this.showState,
      props: Object.fromEntries([...(this.props?.held ?? [])].map(([k, m]) => [k, m.isEnabled()
        ? m.getAbsolutePosition().asArray().map((v) => Math.round(v * 100) / 100) : null])),
      hand: this.cast.get('chef')?.at('hand.R').asArray().map((v) => Math.round(v * 100) / 100),
      // where each held prop points in the world (its local +x, -y and +y), to check the sockets against the plan
      stretch: Object.fromEntries([...this.cast].map(([w, m]) => [w, Math.round(m.root.scaling.y * 1000) / 1000])),
      mouth: Object.fromEntries([...this.cast].map(([w, m]) => [w, m.mouthShape])),
      shown: this.props ? [...this.props.held].filter(([, m]) => m.isEnabled()).map(([n]) => n)
        .concat(this.props.fork?.isEnabled() ? ['fork'] : [], this.props.freePlate?.isEnabled() ? ['free plate'] : [])
        : [],
      plateAt: this.platePlace, dishOn: this.dishNode?.parent?.name ?? null,
      tasting: this.tasting ? Math.round(this.tasting.t * 100) / 100 : null,
      gaze: Object.fromEntries([...this.cast].map(([w, m]) => [w, m.gazeError])) }
  }

  dispose(): void {
    this.engine.stopRenderLoop()
    this.scene.dispose()
    this.engine.dispose()
  }
}

function categoryColour(category: string): string {
  return ({ vegetable: '#4E9A3A', fruit: '#F2A33A', meat: '#B8352C', poultry: '#F2C3A6', fish: '#F4845F',
    seafood: '#F79A7A', grain: '#F6EFD9', pasta: '#F2C75C', bread: '#B9773A', dairy: '#F6E6A8', egg: '#F7F1DE',
    herb: '#3F9A3A', legume: '#EFE6CC' } as Record<string, string>)[category] ?? '#C8B08A'
}
