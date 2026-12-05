// Midnight Mansion 3D runtime. Owns the Babylon engine and scene; talks to the page only through callbacks and the
// GameBridge (which calls the server). The server stays authoritative for every clue; the client only presents.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { GlowLayer } from '@babylonjs/core/Layers/glowLayer'
import { HDRCubeTexture } from '@babylonjs/core/Materials/Textures/hdrCubeTexture'
import { PointLight } from '@babylonjs/core/Lights/pointLight'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import { Matrix, Quaternion } from '@babylonjs/core/Maths/math.vector'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import { FxaaPostProcess } from '@babylonjs/core/PostProcesses/fxaaPostProcess'
import { SSAO2RenderingPipeline } from '@babylonjs/core/PostProcesses/RenderPipeline/Pipelines/ssao2RenderingPipeline'
import { DefaultRenderingPipeline } from '@babylonjs/core/PostProcesses/RenderPipeline/Pipelines/defaultRenderingPipeline'
import '@babylonjs/core/PostProcesses/RenderPipeline/postProcessRenderPipelineManagerSceneComponent'
import '@babylonjs/core/Rendering/geometryBufferRendererSceneComponent'
import '@babylonjs/core/Rendering/prePassRendererSceneComponent'
import { Player } from './player'
import { Character, moodFromView, type Clip } from './character'
import { HOLD, Hands } from './hands'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { Interactions } from './interact'
import { MansionAudio } from './audio'
import { Tween, clampDelta, frameShot, smoothstep } from './motion'
import { QUALITY, type GameSettings } from './settings'
import { HEIGHT, LIBRARY_DOOR, STUDY_DOOR, buildLibrary, type LibraryParts } from './rooms/library'
import { STUDY_HALL_DOOR } from './rooms/study'
import { buildStudy, type StudyParts } from './rooms/study'
import { roomAt, zoneAt, type Inspectable, type Room } from './rooms/parts'
import { Zones } from './zones'
import { Drawer, HingedDoor, type MechanismSound } from './mechanisms'
import { floorDistance, installDetail, type Detail } from './detail'
import type { Mesh } from '@babylonjs/core/Meshes/mesh'
import type { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import type { Light } from '@babylonjs/core/Lights/light'
import type { Material } from '@babylonjs/core/Materials/material'
import { BoundingBox } from '@babylonjs/core/Culling/boundingBox'
import type { GameBridge, GameView } from './types'
import { Victim, warmUpWounds } from './victim'
import { makeWeapon, warmUpEvidence } from './evidence'

/** The people the playtest hooks can name: the butler and those who stand (phase 5). */
type PersonId = 'graves' | 'ada' | 'vivienne'

/** A person who stands at one place and can be questioned: their body once loaded, their place and where they look. */
interface Stander {
  id: string
  name: string
  person: Character | null
  detail: Detail | null
  attention: number
  home: Vector3
  facing: Vector3
}

/** Timing (seconds) and places (metres, relative to the reading position in front of the eyes) of a pick-up. */
// Reach (hands come up towards the item), pick (the item comes into the hands at arm's length), lift (both rise to
// the reading position while the view comes up). Put-down runs the same steps backwards.
const LIFT = { reach: 0.32, pick: 0.52, duration: 0.95, handsFrom: new Vector3(0, -0.42, -0.08), armsLength: 0.55 }
const LOWER = { lift: 0.38, place: 0.55, duration: 0.7 }
// Conversation shot: the top of the speaker's head and their waist as shares of the view height from the top (the
// talk panel takes the lower third), and the strength of the warm key light on their face.
// light: the key light's strength on the speaker's face; hearth: its strength when the fire beside him already lights
// him (within about 2 m of the fireplace, easing back to full by 3.5 m), so his face does not burn orange.
const TALK_SHOT = { crown: 0.07, waist: 0.63, light: 1.9, hearth: 1.3, seconds: 0.7 }
/** The chandelier's shades glow faintly while the house has power. */
const LAMPS_LIT = new Color3(0.5, 0.36, 0.2)
/** No sharper render scale during this long after entering (each change of scale is a short stall). */
const SETTLE_MS = 6000
/** Rooms the 3D house has (cases may happen in these, phase 5 adds the rest). */
const BUILT: Room[] = ['library', 'study']
/** The first time the study door is tried without the key, in the house's own voice; after that, one word. */
const LOCKED_FIRST = "Locked. The study is the master's private room, and the key is not in the door."
const UNLOCKED_FIRST = 'The study key from the ring turns stiffly, and the lock gives.'

interface Inspection {
  item: Inspectable
  root: TransformNode
  meshes: AbstractMesh[]
  anchor: TransformNode
  light: PointLight
  hands: Hands | null
  state: 'lifting' | 'held' | 'lowering'
  t: number
  saved: { parent: TransformNode['parent']; position: Vector3; rotation: Vector3; quaternion: Quaternion | null; scaling: Vector3 }
  from: { position: Vector3; rotation: Quaternion }
  heldScale: Vector3
  pitch: { from: number; to: number; yaw: number }
  /** The point at arm's length on the line from the eyes to the item's place, where the hands take it (world). */
  reachAt: Vector3
  lowerFrom?: { position: Vector3; rotation: Quaternion }
}

export interface RuntimeEvents {
  loading(progress: number, label: string): void
  prompt(text: string | null): void
  message(message: { kind: 'search' | 'clue' | 'info' | 'locked' | 'error'; title?: string; text: string }): void
  inspect(item: { title: string; text: string } | null): void
  converse(person: { id: string; name: string; suspect: boolean } | null): void
  /** New evidence was recorded: shown as cards and kept in the journal. */
  clues(cards: { id: string; title: string; text: string; source: string }[]): void
  /** The detective kneels to examine something (true) or stands up again: the aiming dot steps aside. */
  examining(on: boolean): void
  game(view: GameView): void
  stats(stats: { fps: number; drawCalls: number; room: string; target: string; position: string; scale: number }): void
}

const DOOR_OPEN_ANGLE = -1.75 // radians: the hall door swings into the hall, the study door into the study

export class MansionRuntime {
  private engine!: Engine
  private scene!: Scene
  private player!: Player
  private interactions!: Interactions
  private audio: MansionAudio | null = null
  private library!: LibraryParts
  private study!: StudyParts
  /** Portal culling: which rooms are drawn (zones.ts). */
  private zones!: Zones
  /** Doors and drawers the detective works by hand, by their saved-state ID (mechanisms.ts). */
  private doors: Record<string, HingedDoor> = {}
  private drawers: Record<string, Drawer> = {}
  /** Each room's moonlight shadow map: drawn once, and again only while something in a room being drawn moves. */
  private shadowMaps: { room: Room; generator: ShadowGenerator }[] = []
  /** Rooms whose shadow map is out of date, waiting for the camera to be in them. */
  private staleShadows = new Set<Room>()
  /** Backend object ID -> the room it is in, for searches. */
  private objectRoom: Record<string, Room> = {}
  private triedLocked = false
  /** Which of each person's two versions is drawn: full near, the lighter copy further away (detail.ts). */
  private gravesDetail: Detail | null = null
  private victimDetail: Detail | null = null
  /** Frame intervals collected for a playtest (debugFrameTimes), or null when not sampling. */
  private frameSamples: number[] | null = null
  private tweens: Tween[] = []
  private world: Record<string, string> = {}
  private pendingWorld = new Map<string, string>()
  private saveTimer: ReturnType<typeof setTimeout> | null = null
  /**
   * A picked-up item, from the moment it leaves its place until it is back: 'lifting' (the hands come up and take it
   * to the reading position), 'held' (the player turns and reads it), 'lowering' (it goes back to its exact place).
   * Null means every item is in the world. Only one item can be in the hands, and input waits during the motions.
   */
  private inspecting: Inspection | null = null
  private inspectSpin = { yaw: 0, pitch: 0, distance: 0.5 }
  private nextLightning = 18
  private elapsed = 0
  private instrumentation!: SceneInstrumentation
  private disposed = false
  private graves: Character | null = null
  /**
   * People who stand at one place and can be questioned (phase 5; no rounds yet): the housemaid, Ada Finn, in the
   * library by its hall door, out of the way between the west shelves and the rocking chair, looking over the room to
   * the hearth; the singer, Vivienne Marchetti, in the main hall by the stair foot, looking towards the library's door.
   */
  private readonly standers: Stander[] = [
    { id: 'ada', name: 'Ada Finn', person: null, detail: null, attention: 0, home: new Vector3(-3.5, 0, -2.05), facing: new Vector3(-1.4, 0, 0.6) },
    { id: 'vivienne', name: 'Vivienne Marchetti', person: null, detail: null, attention: 0, home: new Vector3(-8.3, 0, 5.3), facing: new Vector3(-5.5, 0, 2.2) },
  ]
  private get ada(): Character | null {
    return this.stander('ada')?.person ?? null
  }

  private get adaDetail(): Detail | null {
    return this.stander('ada')?.detail ?? null
  }

  private stander(id: string): Stander | undefined {
    return this.standers.find((s) => s.id === id)
  }

  /** A person by their case ID (for the playtest hooks): the butler or one who stands. */
  private personById(who: string): Character | null {
    return who === 'graves' ? this.graves : this.stander(who)?.person ?? null
  }
  /** The person being spoken to, and their case ID. */
  private speaker: Character | null = null
  private speakerId = ''
  /** Review pictures in black: everyone but the people hidden, the people drawn flat black on white. */
  private silhouette: { materials: Map<AbstractMesh, Material | null>; hidden: AbstractMesh[] } | null = null
  private conversing = false
  private patrolTimer = 14
  private reachTimer = 9
  private reaching = 0
  private hands: Hands | null = null
  // His place by the end of the mantel, and his round to the west window: around the far side of the armchair and
  // clear of the rocking chair (furniture footprints measured in the running scene).
  private readonly home = new Vector3(-1.55, 0, 3.05)
  private readonly round = [new Vector3(-2.75, 0, 2.5), new Vector3(-2.0, 0, -1.0), new Vector3(-1.6, 0, -3.2)]
  private readonly roomward = new Vector3(-1.6, 0, -1) // standing at home, looking out over the room
  private readonly outside = new Vector3(-1.6, 0, -6) // standing at the window, looking out at the storm
  private resumeRoute: Vector3[] = []
  private attention = 0 // seconds the detective has been close enough to talk to
  private victim: Victim | null = null
  private weapon: TransformNode | null = null
  /** A soft light beside the detective's eyes, on only while kneeling to look closely, so small finds show. */
  private examineLight: PointLight | null = null
  private talkLight: PointLight | null = null
  /** The conversation shot being held on the speaker (its token), once the move into it has finished. */
  private holdingShot = -1
  private graveFire: PointLight | null = null
  private talkShot = 0 // counts conversation framings, so a framing still easing in yields to the way out
  private defaultFov = 0
  private examining = false
  private overlay = false // the journal is open: the mouse is free, the detective stands still
  private arrivalFace: Vector3 | null = null
  private interactionsQueue: Parameters<Interactions['add']>[0][] = []
  active = false

  constructor(private readonly canvas: HTMLCanvasElement, private settings: GameSettings,
              private readonly bridge: GameBridge, private readonly events: RuntimeEvents,
              private view: GameView) {}

  async start() {
    const quality = QUALITY[this.settings.quality]
    this.engine = new Engine(this.canvas, true, { stencil: true, preserveDrawingBuffer: false, powerPreference: 'high-performance' })
    this.engine.setHardwareScalingLevel(quality.scaling)
    this.scale = quality.scaling
    this.scene = new Scene(this.engine)
    this.scene.skipPointerMovePicking = true
    installDetail(this.scene)
    const processing = this.scene.imageProcessingConfiguration
    processing.toneMappingEnabled = true
    processing.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES
    processing.exposure = 1.35
    processing.contrast = 1.1
    processing.vignetteEnabled = true
    processing.vignetteWeight = 1.6
    processing.vignetteColor.set(0.02, 0.02, 0.04, 0)
    if (quality.env) {
      this.events.loading(0.02, 'Lighting the house')
      this.scene.environmentTexture = new HDRCubeTexture('/assets/mansion/hdri/moonlit_golf.hdr', this.scene, 128, false, true, false, true)
      this.scene.environmentIntensity = 0.6 // the night sky also provides the soft fill light
    }
    this.library = await buildLibrary(this.scene, quality, (k) => this.events.loading(0.05 + k * 0.6, 'Opening Hale House'))
    this.study = await buildStudy(this.scene, quality, this.library.sky, (k) => this.events.loading(0.65 + k * 0.22, 'Opening the study'))
    for (const object of Object.keys(this.library.searchables)) this.objectRoom[object] = 'library'
    for (const object of Object.keys(this.study.searchables)) this.objectRoom[object] = 'study'
    if (this.library.shadows) this.shadowMaps.push({ room: 'library', generator: this.library.shadows })
    if (this.study.shadows) this.shadowMaps.push({ room: 'study', generator: this.study.shadows })
    if (this.study.poolShadows) this.shadowMaps.push({ room: 'study', generator: this.study.poolShadows })
    for (const generator of this.library.lampShadows) this.shadowMaps.push({ room: 'library', generator })
    if (quality.glow) {
      const glow = new GlowLayer('glow', this.scene, { mainTextureFixedSize: 256, blurKernelSize: 32 })
      glow.intensity = 0.55
      // Only light sources glow; without this the glow pass redraws the whole room.
      for (const mesh of this.scene.meshes) if (mesh.name.includes('bulb')) glow.addIncludedOnlyMesh(mesh as any)
    }
    for (const mesh of [...this.library.colliders, ...this.study.colliders]) mesh.freezeWorldMatrix()
    this.events.loading(0.9, 'The household gathers')
    await this.loadPeople()
    this.hands = await Hands.load(this.scene)
    await this.loadBody()
    const warmed = this.victim ? [warmUpEvidence(this.scene, this.view.weapons.map((w) => w.id)), warmUpWounds(this.scene)] : []
    const weapon = this.view.clues.find((c) => c.id === 'weapon' && BUILT.includes(c.room as Room))
    if (weapon?.object) this.showWeapon(weapon.object)
    this.isolateLights()
    for (const person of this.people()) this.lightByRoom(person)

    this.player = new Player(this.scene, this.canvas, this.settings, this.library.spawn, this.library.facing)
    if (this.victim) {
      // Made with the scene (dark until needed), so switching it on later recompiles nothing.
      const lamp = new PointLight('examine-light', new Vector3(0.18, 0.12, 0), this.scene)
      lamp.parent = this.player.camera
      lamp.intensity = 0
      lamp.range = 1.8
      lamp.diffuse = new Color3(1, 0.9, 0.78)
      lamp.specular = new Color3(1, 0.95, 0.85)
      // The warm-up copies are lit by it too, so the real finds use the shaders compiled for them.
      lamp.includedOnlyMeshes = [...this.examinable(), ...warmed.flatMap((warm) => warm.meshes)]
      this.examineLight = lamp
    }
    this.defaultFov = this.player.camera.fov
    if (this.graves) {
      // A warm key light on the face of the person spoken to, from just above and to the right of the detective's
      // eyes; made with the scene and dark until a conversation, so switching it on recompiles nothing.
      const key = new PointLight('talk-light', new Vector3(0.55, 0.35, 0.15), this.scene)
      key.parent = this.player.camera
      key.intensity = 0
      key.range = 4
      key.diffuse = new Color3(1, 0.94, 0.86) // only a little warm: the fire and the lamps already add the amber
      // Almost no highlight of its own: from the camera's side it laid broad shine on the coat (it read as vinyl).
      key.specular = new Color3(0.1, 0.095, 0.09)
      key.includedOnlyMeshes = this.people().flatMap((p) => [...p.meshes, ...p.copies])
      this.talkLight = key
      // The fire, for him: the room's fire light sits at the embers, half a metre up, and lit the underside of his
      // jaw from below (a pale crescent under the chin in conversation). He takes the same light from the top of the
      // flames instead.
      const fire = this.library.fire.light
      const flames = new PointLight('fire-on-graves', fire.position.add(new Vector3(0, 0.45, 0)), this.scene)
      flames.diffuse = fire.diffuse.clone()
      flames.specular = fire.specular.clone()
      flames.range = fire.range
      flames.intensity = fire.intensity
      flames.includedOnlyMeshes = [...this.graves.meshes, ...this.graves.copies]
      fire.excludedMeshes.push(...this.graves.meshes, ...this.graves.copies)
      this.graveFire = flames
    }
    // Depth for the rooms (the target is the development PC since 5 December 2026, PHASE5.md; the presets decide):
    // a little ambient occlusion where things meet (corners, under furniture, round the people's feet), and a touch of
    // bloom on what is brighter than anything lit (the fire, candle and lamp flames). Neither brightens the house.
    const camera = this.player.camera
    if (quality.ao) {
      const ao = new SSAO2RenderingPipeline('ao', this.scene, { ssaoRatio: 0.5, blurRatio: 1 }, [camera], true)
      ao.radius = 0.45
      ao.totalStrength = 0.75
      ao.base = 0.15
      ao.samples = 16
      ao.maxZ = 30
      ao.minZAspect = 0.5
      ao.expensiveBlur = true
    }
    if (quality.bloom) {
      // The pipeline applies the scene's own image processing (the tone mapping, exposure, contrast and vignette
      // above) after the bloom, as one pass; turned off, nothing applied them and every room came out brighter. The
      // bloom works on the light before tone mapping: only what is brighter than anything lit (the flames) blooms.
      const bloom = new DefaultRenderingPipeline('bloom', true, this.scene, [camera])
      bloom.imageProcessingEnabled = true
      bloom.fxaaEnabled = false
      bloom.bloomEnabled = true
      bloom.bloomThreshold = 1.0
      bloom.bloomWeight = 0.28
      bloom.bloomKernel = 48
      bloom.bloomScale = 0.5
    }
    // Anti-aliasing after the frame, cheap at any render scale; keeps edges clean when the scale drops.
    new FxaaPostProcess('fxaa', 1, camera)
    this.interactions = new Interactions(this.scene, this.player)
    this.makeMechanisms()
    this.registerInteractions()
    for (const item of this.interactionsQueue) this.interactions.add(item)
    this.applyWorld(this.view.world, false)
    this.zones = new Zones([
      { id: LIBRARY_DOOR.id, between: ['hall', 'library'], min: new Vector3(-4.95, 0, LIBRARY_DOOR.z0), max: new Vector3(-4.25, LIBRARY_DOOR.height, LIBRARY_DOOR.z1),
        open: () => this.doors[LIBRARY_DOOR.id]!.openness > 0.005 },
      { id: STUDY_DOOR.id, between: ['library', 'study'], min: new Vector3(4.25, 0, STUDY_DOOR.z0), max: new Vector3(4.95, STUDY_DOOR.height, STUDY_DOOR.z1),
        open: () => this.doors[STUDY_DOOR.id]!.openness > 0.005 },
      { id: STUDY_HALL_DOOR.id, between: ['hall', 'study'], min: new Vector3(STUDY_HALL_DOOR.x0, 0, 1.75),
        max: new Vector3(STUDY_HALL_DOOR.x1, STUDY_HALL_DOOR.height, 2.45), open: () => this.doors[STUDY_HALL_DOOR.id]!.openness > 0.005 },
    ])
    this.zones.scan(this.scene.meshes)
    const graves = this.graves
    for (const person of this.people()) {
      this.zones.track([...person.meshes, ...person.root.getChildMeshes(true)], () => roomAt(person.position.x, person.position.z), () => person.position)
    }

    this.instrumentation = new SceneInstrumentation(this.scene)
    this.events.loading(0.95, 'Warming up')
    await this.scene.whenReadyAsync()
    for (const warm of warmed) warm.done()
    this.relight()
    this.freezeMaterials(true)
    // Draw a few frames behind the loading screen, so the shadow maps, post-processes and every shader in view
    // (the butler's included) exist before the room is shown.
    await this.scene.whenReadyAsync()
    for (let i = 0; i < 3; i++) this.scene.render()
    // Both rooms' shadow maps are drawn now, with everything shown; from here only what can be seen is drawn.
    this.zones.enabled = true
    this.startAudio()
    this.events.loading(1, 'Ready')
    this.listen()
    let last = performance.now()
    let due = last // when the next frame is due under a frame cap
    let statsTimer = 0
    this.engine.runRenderLoop(() => {
      const now = performance.now()
      // Frame cap: draw on the first screen refresh at or after the due time (1 ms of slack absorbs refresh jitter),
      // then move the due time on by one frame interval rather than restarting it from now, so the average rate is
      // the cap on any refresh rate: at 60 Hz every second refresh, at 165 Hz five and six refreshes in turn. After a
      // stall the schedule starts again. Never skip right after the canvas was resized: a resize wipes the picture,
      // and skipping would leave it black.
      const cap = this.settings.frameCap
      if (cap && !this.mustDraw && now < due - 1) return
      const interval = cap ? 1000 / cap : 0
      due = cap && now - due < interval ? due + interval : now + interval
      this.mustDraw = false
      // A new render scale is applied here, before drawing. Applying it after drawing resized the canvas and wiped
      // the frame just drawn, so the player saw a black frame at every resolution step (the black-screen bug).
      if (this.pendingScale !== null) {
        this.scale = this.pendingScale
        this.pendingScale = null
        this.engine.setHardwareScalingLevel(this.scale)
      }
      const raw = (now - last) / 1000
      const dt = clampDelta(raw)
      last = now
      this.frameTime = this.frameTime * 0.95 + Math.min(raw, 0.25) * 0.05
      this.frameSamples?.push(raw * 1000)
      this.update(dt)
      this.scene.render()
      statsTimer += dt
      if (statsTimer > 0.5) {
        statsTimer = 0
        this.emitStats()
      }
      this.adaptResolution(dt)
    })
    window.addEventListener('resize', this.resize)
  }

  private resize = () => {
    this.engine?.resize()
    this.mustDraw = true
  }

  /** The people in the house: the butler, Arthur Graves (phase 3), and those who stand (phase 5). */
  private async loadPeople() {
    const graves = await Character.load(this.scene, 'graves', 'Arthur Graves', this.home, Math.PI)
    this.graves = graves
    this.gravesDetail = graves.detail
    this.dressPerson(graves, 'graves', 'Arthur Graves')
    for (const s of this.standers) {
      const yaw = Math.atan2(s.facing.x - s.home.x, s.facing.z - s.home.z)
      const person = await Character.load(this.scene, s.id, s.name, s.home, yaw)
      s.person = person
      s.detail = person.detail
      this.dressPerson(person, s.id, s.name)
    }
  }

  /** Everyone loaded. */
  private people(): Character[] {
    return [this.graves, ...this.standers.map((s) => s.person)].filter((p): p is Character => p !== null)
  }

  /**
   * What every person needs in the room: an invisible capsule the player cannot walk through and aims at to talk, a
   * soft contact shadow (the moonlight shadow map is static), the look that follows the detective, and the prompt.
   */
  private dressPerson(person: Character, id: string, name: string) {
    const capsule = CreateBox(`${id}-capsule`, { width: 0.6, height: 1.8, depth: 0.45 }, this.scene)
    capsule.parent = person.root
    capsule.position.y = 0.9
    capsule.isVisible = false
    capsule.checkCollisions = true
    capsule.isPickable = true
    const blob = CreateGround(`${id}-blob`, { width: 1, height: 1 }, this.scene)
    blob.parent = person.root
    blob.position.y = 0.012
    const texture = new DynamicTexture('blob', 64, this.scene, false)
    const g = texture.getContext() as CanvasRenderingContext2D
    const gradient = g.createRadialGradient(32, 32, 2, 32, 32, 31)
    gradient.addColorStop(0, 'rgba(0,0,0,0.55)')
    gradient.addColorStop(1, 'rgba(0,0,0,0)')
    g.fillStyle = gradient
    g.fillRect(0, 0, 64, 64)
    texture.hasAlpha = true
    texture.update()
    const material = new StandardMaterial(`${id}-blob`, this.scene)
    material.diffuseTexture = texture
    material.useAlphaFromDiffuseTexture = true
    material.disableLighting = true
    material.emissiveColor = new Color3(0, 0, 0)
    blob.material = material
    blob.isPickable = false
    person.lookAt(() => this.player?.camera.globalPosition ?? null)
    this.scene.onAfterAnimationsObservable.add(() => person.lateUpdate(clampDelta(this.engine.getDeltaTime() / 1000)))
    this.interactionsQueue.push({
      id,
      meshes: [capsule],
      reach: 2.6,
      prompt: () => (this.conversing ? null : `Talk to ${name}`),
      use: () => this.beginConversation(person, id, name),
    })
  }

  private isSuspect(id: string): boolean {
    return this.view.suspects.some((s) => s.id === id)
  }

  private beginConversation(person: Character, id: string, name: string) {
    this.conversing = true
    this.speaker = person
    this.speakerId = id
    if (person === this.graves) this.pauseRound()
    person.face(this.player.position)
    person.play('listen')
    this.frameSpeaker()
    this.player.enabled = false
    this.active = false // keys now type into the question box instead of moving the detective
    if (document.pointerLockElement === this.canvas) document.exitPointerLock()
    this.events.converse({ id, name, suspect: this.isSuspect(id) })
  }

  endConversation() {
    if (!this.conversing) return
    this.conversing = false
    this.speaker?.stopSpeaking()
    this.speaker?.play('idle')
    this.speaker = null
    this.speakerId = ''
    this.unframeSpeaker()
    this.events.converse(null)
    void this.activate()
  }

  /**
   * Conversation framing: the view turns to the person spoken to and narrows, so the top of their head sits near the
   * top of the screen and their waist at the top edge of the talk panel, and a warm key light comes up on their face.
   * The detective stays where they stand; it is the eye that settles on the speaker.
   */
  private frameSpeaker() {
    const speaker = this.speaker
    const first = this.speakerShot()
    if (!speaker || !first) return
    const from = { ...this.player.view, fov: this.player.camera.fov }
    const token = ++this.talkShot
    const light = this.talkLight
    const fire = this.library.fire.position
    const nearFire = Math.min(1, Math.max(0, (3.5 - Math.hypot(speaker.position.x - fire.x, speaker.position.z - fire.z)) / 1.5))
    const level = TALK_SHOT.light + (TALK_SHOT.hearth - TALK_SHOT.light) * nearFire
    // The shot is solved again on every frame of the move, and held on him afterwards (holdSpeaker): he may still be
    // finishing a step of his round when the conversation starts, and a shot fixed at that moment left him small and
    // low in the view once he had stopped.
    this.tweens.push(new Tween(this.settings.reduceMotion ? 0.001 : TALK_SHOT.seconds, (k) => {
      if (token !== this.talkShot) return
      const shot = this.speakerShot() ?? first
      const turn = Math.atan2(Math.sin(shot.yaw - from.yaw), Math.cos(shot.yaw - from.yaw))
      this.player.face(from.yaw + turn * k, from.pitch + (shot.pitch - from.pitch) * k)
      this.player.camera.fov = from.fov + (shot.fov - from.fov) * k
      if (light) light.intensity = level * k
    }, () => {
      if (token === this.talkShot) this.holdingShot = token
    }))
  }

  /** Where the view must look, and how wide, to frame the speaker from crown to waist above the talk panel. */
  private speakerShot(): { yaw: number; pitch: number; fov: number } | null {
    const points = this.speaker?.framePoints()
    if (!points) return null
    const eye = this.player.camera.globalPosition.clone()
    const elevation = (p: Vector3) => Math.atan2(p.y - eye.y, Math.max(0.3, Math.hypot(p.x - eye.x, p.z - eye.z)))
    const shot = frameShot(elevation(points.crown), elevation(points.waist), TALK_SHOT.crown, TALK_SHOT.waist, this.defaultFov)
    return { yaw: Math.atan2(points.crown.x - eye.x, points.crown.z - eye.z), pitch: shot.pitch, fov: shot.fov }
  }

  /** While the conversation lasts, the view eases after the speaker as he settles, turns or gestures. */
  private holdSpeaker(dt: number) {
    if (!this.conversing || this.holdingShot !== this.talkShot) return
    const shot = this.speakerShot()
    if (!shot) return
    const view = this.player.view
    const k = 1 - Math.exp(-4 * dt)
    const turn = Math.atan2(Math.sin(shot.yaw - view.yaw), Math.cos(shot.yaw - view.yaw))
    this.player.face(view.yaw + turn * k, view.pitch + (shot.pitch - view.pitch) * k)
    this.player.camera.fov += (shot.fov - this.player.camera.fov) * k
  }

  /** Leaving a conversation: the view widens back to normal and the key light fades; where the detective looks stays. */
  private unframeSpeaker() {
    const token = ++this.talkShot
    const fromFov = this.player.camera.fov
    const light = this.talkLight
    const fromLight = light?.intensity ?? 0
    this.tweens.push(new Tween(this.settings.reduceMotion ? 0.001 : 0.45, (k) => {
      if (token !== this.talkShot) return
      this.player.camera.fov = fromFov + (this.defaultFov - fromFov) * k
      if (light) light.intensity = fromLight * (1 - k)
    }))
  }

  /** One word of the reply has arrived: the character mouths it. */
  speakWord(word: string) {
    this.speaker?.speakWord(word)
  }

  /**
   * The victim, where they fell, when the murder happened in a room the house has: a man or a woman by the victim's
   * title; in the library by the east shelves without reaching into them, in the study on the floor between the door
   * and the writing desk. A trace already found in the cuff (a reloaded game) is shown at once.
   */
  private async loadBody() {
    const room = this.view.murder_room
    if (room !== 'library' && room !== 'study') return
    const female = /^lady\b/i.test(this.view.victim.name)
    this.victim = room === 'library'
      ? await Victim.load(this.scene, female, { x: 3.3, z: 0.45, yaw: 0.12 }, this.library.searchables.bookshelves ?? [])
      : await Victim.load(this.scene, female, this.study.body.place, this.study.body.keepClear)
    for (const mesh of this.victim.allMeshes) mesh.metadata = { ...(mesh.metadata ?? {}), zone: room }
    // Its lighter copies are lit like the parts they stand in for (the zone picks the room's lights) but are not
    // culled on their own; the body is drawn light from 4.2 m and full again within 3.6 m.
    for (const mesh of this.victim.copies) mesh.metadata = { ...(mesh.metadata ?? {}), zone: room, copy: true }
    this.victimDetail = this.victim.detail
    const wound = this.view.clues.find((c) => c.id === 'body_1')
    if (wound) this.victim.showWound(wound.text)
    const trace = this.view.clues.find((c) => c.id === 'body_3')
    if (trace) this.victim.showTrace(trace.text)
    this.interactionsQueue.push({
      id: 'body',
      meshes: [this.victim.collider],
      reach: 2.3,
      priority: 1,
      prompt: () => (this.examining ? null : 'Examine the body'),
      use: () => this.examineBody(),
    })
  }

  /**
   * Kneels and leans in to look at `focus` (lower, nearer and through a narrower view when `close`, as if looking
   * closely), turning the view to it. `look` turns to another point while kneeling; `stand` gets up again.
   */
  private kneelTo(focus: Vector3, close: boolean): { look: (point: Vector3) => void; stand: () => void } {
    const lamp = this.examineLight
    if (lamp) {
      this.relight()
      this.tweens.push(new Tween(0.6, (k) => { lamp.intensity = 0.9 * k }))
    }
    const crouch = close ? 0.9 : 0.72
    const eye = this.player.camera.globalPosition.clone()
    const eyeY = eye.y - crouch
    const lean = Math.max(0, Math.min(0.6, Math.hypot(focus.x - eye.x, focus.z - eye.z) - (close ? 0.42 : 0.62)))
    this.player.setCrouch(crouch, lean)
    const fov = this.player.camera.fov
    const narrow = close ? fov * 0.62 : fov
    const look = (point: Vector3) => {
      const from = this.player.view
      const yaw = Math.atan2(point.x - eye.x, point.z - eye.z)
      const pitch = Math.atan2(eyeY - point.y, Math.max(0.2, Math.hypot(point.x - eye.x, point.z - eye.z) - lean))
      const turn = Math.atan2(Math.sin(yaw - from.yaw), Math.cos(yaw - from.yaw))
      const fromFov = this.player.camera.fov
      this.tweens.push(new Tween(0.6, (k) => {
        this.player.face(from.yaw + turn * k, from.pitch + (pitch - from.pitch) * k)
        this.player.camera.fov = fromFov + (narrow - fromFov) * k
      }))
    }
    look(focus)
    return {
      look,
      stand: () => {
        const fromFov = this.player.camera.fov
        const fromLight = lamp?.intensity ?? 0
        this.tweens.push(new Tween(0.4, (k) => {
          this.player.camera.fov = fromFov + (fov - fromFov) * k
          if (lamp) lamp.intensity = fromLight * (1 - k)
        }))
        this.player.setCrouch(0, 0)
      },
    }
  }

  /**
   * Each room's lights reach only that room: without shadows Babylon lights through walls, so the library's fire, moon
   * and chandelier would light the study and the study's lamp and moon the library. The walls between the two keep the
   * library's lights (their study faces are lined with the study's panelling); the study door's leaf also takes the
   * study's lamp and fill on its study face. The butler, the detective's hands and a found weapon have no room and
   * keep the library's lights; a body in the study is the study's.
   */
  private isolateLights() {
    const study = this.scene.meshes.filter((m) => m.metadata?.zone === 'study')
    const door = [this.library.studyDoor.slab, ...this.library.studyDoor.slab.getChildMeshes()]
    this.study.moon.includedOnlyMeshes = study
    this.study.lamp.includedOnlyMeshes = [...study, ...door]
    this.study.fill.includedOnlyMeshes = [...study, ...door]
    // The lamp's pool reaches only what is within its range of the desk (fewer lights per pixel on the far walls).
    const pool = this.study.pool
    this.study.pool.includedOnlyMeshes = study.filter((m) => {
      const b = m.getBoundingInfo().boundingBox
      return BoundingBox.IntersectsSphere(b.minimumWorld, b.maximumWorld, pool.position, pool.range)
    })
    const library: Light[] = [this.library.fire.light, this.library.moon, this.library.chandelier, this.library.chandelierKey]
    // Nor the main hall beyond the library's walls (its own lantern and sconces light it).
    const hall = this.scene.meshes.filter((m) => m.metadata?.zone === 'hall')
    for (const light of library) light.excludedMeshes.push(...study, ...hall)
  }

  /** What the examination light falls on: the body with its marks and trace, and a weapon that was found. */
  private examinable(): AbstractMesh[] {
    return [...(this.victim?.allMeshes ?? []), ...(this.weapon?.getChildMeshes() ?? [])]
  }

  /**
   * Which room's lights fall on a person: the hall's (its lantern and sconces) when they stand in the main hall, the
   * library's (fire, moonlight, chandelier) otherwise. Lights pass through walls, so a person in the hall would be lit
   * by the library's fire from behind the wall and not by the hall's own lantern. People keep their places (no rounds
   * yet), so this is set once at loading and again when a playtest moves someone (debugPlace).
   */
  private lightByRoom(person: Character) {
    const meshes = [...person.meshes, ...person.copies]
    const inHall = roomAt(person.position.x, person.position.z) === 'hall'
    const hall: Light[] = [this.library.hall.lantern, ...this.library.hall.sconces]
    const library: Light[] = [this.library.fire.light, this.library.moon, this.library.chandelier, this.library.chandelierKey]
    for (const light of hall) {
      const others = light.includedOnlyMeshes.filter((m) => !meshes.includes(m))
      light.includedOnlyMeshes = inHall ? [...others, ...meshes] : others
    }
    for (const light of library) {
      const others = light.excludedMeshes.filter((m) => !meshes.includes(m))
      light.excludedMeshes = inHall ? [...others, ...meshes] : others
    }
  }

  /** How many shader programs the engine has compiled so far (Babylon keeps them in one cache). */
  private compiledShaders() {
    return Object.keys((this.engine as unknown as { _compiledEffects?: object })._compiledEffects ?? {}).length
  }

  /** Lets the examination light fall on everything examinable now (call after a mark, trace or weapon appears). */
  private relight() {
    if (this.examineLight) this.examineLight.includedOnlyMeshes = this.examinable()
  }

  /** While kneeling to examine something the detective does not walk, and the aiming dot steps aside. */
  private setExamining(on: boolean) {
    this.examining = on
    this.events.examining(on)
    this.player.enabled = !on && this.active && !this.overlay
  }

  /**
   * Kneels by the body and leans in towards the part the next examination concerns (the head, then the wound once
   * read; the waistcoat pocket; the cuff, closely), asks the case engine what is found there, shows it, and stands up.
   */
  private async examineBody() {
    if (!this.victim || this.examining) return
    this.setExamining(true)
    const layer = Math.min(this.view.clues.filter((c) => c.source === 'the body').length, 2)
    const kneel = this.kneelTo(this.victim.focus(layer), layer === 2)
    try {
      const reply = await this.bridge.search(this.view.murder_room, 'body')
      this.view = reply.game
      this.events.game(reply.game)
      const trace = reply.game.clues.find((c) => c.id === 'body_3')
      if (trace && reply.result.new_clues.includes('body_3')) this.victim.showTrace(trace.text)
      this.announce(reply.result.new_clues, reply.result.text)
      const wound = reply.game.clues.find((c) => c.id === 'body_1')
      const woundAt = wound && reply.result.new_clues.includes('body_1') ? this.victim.showWound(wound.text) : null
      this.relight()
      if (woundAt) { // having read what the wound is, look at it
        await new Promise((resolve) => setTimeout(resolve, 450))
        kneel.look(woundAt)
      }
      await new Promise((resolve) => setTimeout(resolve, 1400))
    } catch (error) {
      this.events.message({ kind: 'error', text: (error as { message?: string }).message ?? 'The examination did not go through. Try again.' })
    } finally {
      kneel.stand()
      this.setExamining(false)
    }
  }

  /**
   * The weapon where it was found: lying on the floor in front of the searched furniture, on the side towards the
   * middle of the room, as if pulled out from where it was pushed. Returns where it lies, or null.
   */
  private showWeapon(object: string): Vector3 | null {
    if (this.weapon) return this.weapon.position
    const clue = this.view.clues.find((c) => c.id === 'weapon')
    const weapon = clue && this.view.weapons.find((w) => w.name === clue.title)
    const meshes = this.library.searchables[object] ?? this.study.searchables[object]
    if (!weapon || !meshes?.length) return null
    const prop = makeWeapon(this.scene, weapon.id)
    if (!prop) return null
    let minX = Infinity; let maxX = -Infinity; let minZ = Infinity; let maxZ = -Infinity
    for (const mesh of meshes) {
      const box = mesh.getBoundingInfo().boundingBox
      minX = Math.min(minX, box.minimumWorld.x); maxX = Math.max(maxX, box.maximumWorld.x)
      minZ = Math.min(minZ, box.minimumWorld.z); maxZ = Math.max(maxZ, box.maximumWorld.z)
    }
    const centre = new Vector3((minX + maxX) / 2, 0, (minZ + maxZ) / 2)
    const inward = centre.scale(-1).normalize()
    // From the centre to the edge of the furniture's footprint along `inward`, then a little further.
    const reach = Math.min((maxX - minX) / 2 / Math.max(Math.abs(inward.x), 1e-3), (maxZ - minZ) / 2 / Math.max(Math.abs(inward.z), 1e-3))
    prop.position.copyFrom(centre.add(inward.scale(reach + 0.16)))
    prop.rotation.y = Math.atan2(-inward.z, inward.x) + 0.6
    this.weapon = prop
    this.zones?.add(prop.getChildMeshes(), zoneAt(prop.position.x, prop.position.z))
    const { min, max } = prop.getHierarchyBoundingVectors(true)
    return min.add(max).scale(0.5)
  }

  /** New clues become cards (title and what was found); a search that finds nothing new is a short message. */
  private announce(newClues: string[], text: string) {
    const cards = newClues
      .map((id) => this.view.clues.find((c) => c.id === id))
      .filter((c): c is NonNullable<typeof c> => Boolean(c))
      .map((c) => ({ id: c.id, title: c.title, text: c.text, source: c.source }))
    if (cards.length) this.events.clues(cards)
    else this.events.message({ kind: 'search', text })
  }

  /** The journal is open (true) or closed: while open the mouse is free and the detective does not move. */
  setOverlay(open: boolean) {
    this.overlay = open
    if (open) {
      this.active = false
      this.player.enabled = false
      if (document.pointerLockElement === this.canvas) document.exitPointerLock()
    } else {
      void this.activate()
    }
  }

  /** Stops his round where he is; he picks it up again when the detective moves on. */
  private pauseRound() {
    const graves = this.graves
    if (!graves?.walking) return
    this.resumeRoute = graves.route
    graves.walkTo([])
  }

  /**
   * The people who stand where they were put (the housemaid hands clasped, the singer upright). Each notices the
   * detective coming near (eyes and head first, then the body turns) and listens; otherwise looks over the room. No
   * rounds yet (schedules come later).
   */
  private updateStanders(dt: number) {
    for (const s of this.standers) {
      const person = s.person
      if (!person) continue
      const suspect = this.view.suspects.find((v) => v.id === s.id)
      person.setMood(suspect ? moodFromView(suspect.mood) : 'neutral')
      person.update(dt)
      if (this.conversing && this.speaker === person) {
        person.face(this.player.position)
        continue
      }
      if (person.walking) continue
      if (Vector3.Distance(person.position, this.player.position) < 2.6) {
        s.attention += dt
        if (s.attention > 0.5) person.face(this.player.position)
        person.play('listen')
        continue
      }
      s.attention = 0
      person.play('idle')
      person.face(s.facing)
    }
  }

  private updatePeople(dt: number) {
    const graves = this.graves
    if (!graves) return
    const suspect = this.view.suspects.find((s) => s.id === 'graves')
    graves.setMood(suspect ? moodFromView(suspect.mood) : 'neutral')
    graves.update(dt)
    if (this.conversing && this.speaker === graves) {
      graves.face(this.player.position)
      return
    }
    const distance = Vector3.Distance(graves.position, this.player.position)
    if (distance < 2.6) {
      // Noticing someone: eyes and head go first (the look-at), the body turns a moment later, then he listens.
      this.pauseRound()
      this.attention += dt
      if (this.attention > 0.4) graves.face(this.player.position)
      graves.play('listen')
      return
    }
    this.attention = 0
    if (this.reaching > 0) {
      this.reaching -= dt
      if (this.reaching <= 0) graves.face(this.roomward)
      return
    }
    graves.play('idle')
    if (graves.walking) return
    if (this.resumeRoute.length) {
      graves.walkTo(this.resumeRoute)
      this.resumeRoute = []
      return
    }
    if (this.arrivalFace) {
      graves.face(this.arrivalFace)
      this.arrivalFace = null
    }
    this.patrolTimer -= dt
    this.reachTimer -= dt
    const atHome = Vector3.Distance(graves.position, this.home) < 0.3
    if (this.patrolTimer <= 0 && distance > 4.5) {
      // A slow round: to the window, a look outside at the storm, and back to the hearth.
      this.patrolTimer = 25 + Math.random() * 15
      graves.walkTo(atHome ? this.round : [...this.round].reverse().slice(1).concat(this.home))
      this.arrivalFace = atHome ? this.outside : this.roomward
    } else if (atHome && this.reachTimer <= 0) {
      // Tending the fire: he turns to the hearth and bends to it.
      this.reachTimer = 18 + Math.random() * 12
      graves.face(new Vector3(-0.6, 0, 3.9))
      graves.play('reach')
      this.reaching = graves.clipSeconds('reach') // the whole bend to the fire and back, once
    }
  }

  /**
   * Frozen materials skip Babylon's per-frame shader checks (about 5 ms of CPU per frame on this scene). They are
   * thawed only when the set of lights changes (power cut, the inspection light), then frozen again.
   */
  private freezeMaterials(frozen: boolean) {
    for (const material of this.scene.materials) {
      if (frozen) material.freeze()
      else material.unfreeze()
    }
  }

  private powerOut = false

  private setPower(out: boolean) {
    if (out === this.powerOut) return
    this.powerOut = out
    this.freezeMaterials(false)
    this.library.chandelier.setEnabled(!out)
    this.library.chandelierKey.setEnabled(!out)
    this.library.chandelierLamps?.emissiveColor.copyFrom(out ? Color3.Black() : LAMPS_LIT)
    void this.scene.whenReadyAsync().then(() => this.freezeMaterials(true))
  }

  private scale = 1
  private fpsWindow: number[] = []
  /** When the player last entered or resumed (for the resolution's settling rule). */
  private activeSince = 0
  private pendingScale: number | null = null
  private mustDraw = false
  /** Smoothed time between rendered frames; the engine's own counter also counts refreshes skipped by the cap. */
  private frameTime = 1 / 60

  /** Dynamic resolution: lower the render scale when frames are slow, raise it again when there is headroom. */
  private adaptResolution(dt: number) {
    const quality = QUALITY[this.settings.quality]
    this.fpsWindow.push(dt)
    if (this.fpsWindow.length < 45) return
    const fps = this.fpsWindow.length / this.fpsWindow.reduce((a, b) => a + b, 0)
    this.fpsWindow = []
    // With a frame cap the frame rate cannot rise above the cap, so reaching the cap counts as headroom.
    const cap = this.settings.frameCap
    const target = cap ? Math.min(quality.targetFps, cap - 2) : quality.targetFps
    const headroom = cap ? Math.min(target + 8, cap - 1) : target + 8
    let next = this.scale
    if (fps < target - 3) next = Math.min(quality.maxScale, this.scale + 0.1)
    else if (fps > headroom) {
      // Every change of scale resizes the render targets, a stall of 25 to 55 ms on the development PC. With a lot of
      // headroom take the whole step at once, and never sharpen during the first seconds of play: the scale settles
      // while the "Enter" cover is up, so the room does not stutter as it appears.
      if (this.active && performance.now() - this.activeSince < SETTLE_MS) return
      next = Math.max(quality.minScale, this.scale - (fps > headroom * 1.5 ? 1 : 0.05))
    }
    if (Math.abs(next - this.scale) > 0.001) this.pendingScale = next
  }

  /**
   * For automated playtests: change the render scale on every frame for a while, the worst case for the black-frame
   * bug. Every frame must still show the scene.
   */
  debugScaleStress(frames: number) {
    let left = frames
    const observer = this.scene.onBeforeRenderObservable.add(() => {
      if (--left <= 0) this.scene.onBeforeRenderObservable.remove(observer)
      else this.pendingScale = left % 2 ? 1.2 : 1.25
    })
  }

  setSettings(settings: GameSettings) {
    this.settings = settings
    this.player?.setSettings(settings)
    this.audio?.setVolume(settings.volume)
  }

  setView(view: GameView) {
    this.view = view
  }

  /**
   * The storm and the fire, built while the loading screen is up (the browser keeps the sound suspended until the
   * player clicks "Enter"): making the sound graph took about 50 ms, a visible stall when it happened on that click.
   */
  private startAudio() {
    this.audio = new MansionAudio(this.settings.volume)
    this.audio.startRain()
    const p = this.library.fire.position
    this.audio.startFire(p.x, p.y, p.z)
    const c = this.study.clock
    this.audio.startClock(c.x, c.y, c.z)
    this.player.onStep = (speed) => this.audio?.footstep(speed)
  }

  /** Called when the player clicks "Enter" or "Resume": sound may now start, the pointer is captured. */
  async activate() {
    if (this.conversing || this.overlay) return
    if (!this.active) this.activeSince = performance.now()
    this.active = true
    this.player.enabled = !this.inspecting
    if (!this.audio) this.startAudio()
    await this.audio!.resume()
    try {
      await this.canvas.requestPointerLock()
    } catch {
      // Pointer lock can be refused (automation, some browsers); arrow keys still look around.
    }
    this.canvas.focus()
  }

  pause() {
    this.active = false
    this.player.enabled = false
    if (document.pointerLockElement === this.canvas) document.exitPointerLock()
  }

  // ------------------------------------------------------------------ interactions

  /** The hand-worked doors and drawers, each making its sounds where it is. */
  private makeMechanisms() {
    const lib = this.library
    const at = (node: TransformNode, dy: number) => (kind: MechanismSound) => {
      const p = node.getAbsolutePosition()
      const y = p.y + dy
      if (kind === 'creak') this.audio?.creak(p.x, y, p.z, 'door')
      else if (kind === 'locked') this.audio?.creak(p.x, y, p.z, 'locked')
      else if (kind === 'slide') this.audio?.creak(p.x, y, p.z, 'drawer')
      else this.audio?.knock(p.x, y, p.z, kind)
    }
    this.doors[LIBRARY_DOOR.id] = new HingedDoor(lib.door.pivot, lib.door.handles, DOOR_OPEN_ANGLE, at(lib.door.slab, 0))
    this.doors[STUDY_DOOR.id] = new HingedDoor(lib.studyDoor.pivot, lib.studyDoor.handles, DOOR_OPEN_ANGLE, at(lib.studyDoor.slab, 0))
    this.doors[STUDY_HALL_DOOR.id] = new HingedDoor(lib.studyHallDoor.pivot, lib.studyHallDoor.handles, DOOR_OPEN_ANGLE, at(lib.studyHallDoor.slab, 0))
    this.drawers.reading_desk = new Drawer(lib.drawer.box, new Vector3(0, 0, -1), 0.32, null, at(lib.drawer.box, 0))
    const desk = this.study.drawer
    this.drawers.writing_desk = new Drawer(desk.node, desk.axis, desk.travel, desk.contents, at(desk.node, 0))
  }

  private studyLocked(): boolean {
    return this.view.rooms.find((r) => r.id === 'study')?.locked ?? true
  }

  private registerInteractions() {
    const lib = this.library
    const doorId = LIBRARY_DOOR.id
    this.interactions.add({
      id: doorId,
      meshes: [lib.door.slab],
      reach: 2.4,
      prompt: () => {
        if (this.doors[doorId]!.open) return 'Close the door'
        return roomAt(this.player.position.x, this.player.position.z) === 'hall' ? 'Open the door to the library' : 'Open the door to the main hall'
      },
      use: () => {
        const opening = !this.doors[doorId]!.open
        this.setWorld(doorId, opening ? 'open' : 'closed')
        this.doors[doorId]!.set(opening)
      },
    })
    const studyId = STUDY_DOOR.id
    this.interactions.add({
      id: studyId,
      meshes: [lib.studyDoor.slab],
      reach: 2.4,
      prompt: () => {
        if (this.studyLocked()) return 'Try the study door'
        if (this.doors[studyId]!.open) return 'Close the door'
        return roomAt(this.player.position.x, this.player.position.z) === 'study' ? 'Open the door to the library' : 'Open the study door'
      },
      use: () => {
        const door = this.doors[studyId]!
        if (this.studyLocked()) {
          // The handle stops short and the leaf gives against the bolt; the house says so in its own voice once.
          door.rattle()
          this.events.message({ kind: 'locked', text: this.triedLocked ? 'Locked.' : LOCKED_FIRST })
          this.triedLocked = true
          return
        }
        const opening = !door.open
        // The first time the key from the body opens it (never if the study was never locked: the murder was there).
        if (opening && !this.world[studyId] && this.view.murder_room !== 'study') {
          this.events.message({ kind: 'info', text: UNLOCKED_FIRST })
        }
        this.setWorld(studyId, opening ? 'open' : 'closed')
        door.set(opening)
      },
    })
    // The study's door to the main hall: locked with the study (the same key), from either side.
    const hallStudyId = STUDY_HALL_DOOR.id
    this.interactions.add({
      id: hallStudyId,
      meshes: [lib.studyHallDoor.slab],
      reach: 2.4,
      prompt: () => {
        if (this.studyLocked()) return 'Try the study door'
        if (this.doors[hallStudyId]!.open) return 'Close the door'
        return roomAt(this.player.position.x, this.player.position.z) === 'study' ? 'Open the door to the main hall' : 'Open the study door'
      },
      use: () => {
        const door = this.doors[hallStudyId]!
        if (this.studyLocked()) {
          door.rattle()
          this.events.message({ kind: 'locked', text: this.triedLocked ? 'Locked.' : LOCKED_FIRST })
          this.triedLocked = true
          return
        }
        const opening = !door.open
        this.setWorld(hallStudyId, opening ? 'open' : 'closed')
        door.set(opening)
      },
    })
    const drawer = (id: string, meshes: AbstractMesh[]) => this.interactions.add({
      id: `${id}_drawer`,
      meshes,
      reach: 1.8,
      priority: 2,
      prompt: () => (this.drawers[id]!.open ? 'Close the drawer' : 'Open the desk drawer'),
      use: () => {
        const opening = !this.drawers[id]!.open
        this.setWorld(id, opening ? 'open' : 'closed')
        this.drawers[id]!.set(opening)
      },
    })
    drawer('reading_desk', [lib.drawer.box])
    drawer('writing_desk', this.study.drawer.meshes)
    const labels: Record<string, string> = {
      reading_desk: 'Search the reading desk',
      bookshelves: 'Search the bookshelves',
      library_armchair: 'Search the armchair',
      library_fireplace: 'Search the fireplace',
      writing_desk: 'Search the writing desk',
      study_safe: 'Look behind the hunting print',
      study_window: 'Examine the window',
      decanter_tray: 'Examine the decanter tray',
    }
    for (const [object, meshes] of [...Object.entries(lib.searchables), ...Object.entries(this.study.searchables)]) {
      this.interactions.add({
        id: object,
        meshes,
        prompt: () => labels[object] ?? 'Search',
        use: () => this.search(object),
      })
    }
    for (const item of [...lib.inspectables, ...this.study.inspectables]) {
      this.interactions.add({
        id: item.id,
        meshes: item.meshes,
        reach: 1.8,
        priority: 2,
        prompt: () => `Pick up: ${item.title.toLowerCase()}`,
        use: () => this.beginInspect(item),
      })
    }
  }

  private async search(object: string) {
    this.events.prompt(null)
    try {
      const reply = await this.bridge.search(this.objectRoom[object] ?? 'library', object)
      this.view = reply.game
      this.events.game(reply.game)
      this.announce(reply.result.new_clues, reply.result.text)
      const spot = reply.result.new_clues.includes('weapon') ? this.showWeapon(object) : null
      if (spot && !this.examining) { // kneel to look at what was pulled out
        this.setExamining(true)
        const kneel = this.kneelTo(spot, true)
        await new Promise((resolve) => setTimeout(resolve, 2200))
        kneel.stand()
        this.setExamining(false)
      }
    } catch (error) {
      this.events.message({ kind: 'error', text: (error as { message?: string }).message ?? 'The search did not go through. Try again.' })
    }
  }

  /** Restores doors and drawers from the saved game (at once on load). A locked study stays shut whatever was saved. */
  private applyWorld(world: Record<string, string>, animate: boolean) {
    this.world = { ...world }
    this.doors[LIBRARY_DOOR.id]!.set(this.world[LIBRARY_DOOR.id] === 'open', animate)
    this.doors[STUDY_DOOR.id]!.set(this.world[STUDY_DOOR.id] === 'open' && !this.studyLocked(), animate)
    this.doors[STUDY_HALL_DOOR.id]!.set(this.world[STUDY_HALL_DOOR.id] === 'open' && !this.studyLocked(), animate)
    for (const [id, drawer] of Object.entries(this.drawers)) drawer.set(this.world[id] === 'open', animate)
  }

  /** Saves a change on the server, batched so quick open/close clicks make one request. */
  private setWorld(object: string, state: string) {
    this.world[object] = state
    this.pendingWorld.set(object, state)
    if (this.saveTimer) clearTimeout(this.saveTimer)
    this.saveTimer = setTimeout(() => {
      const changes = [...this.pendingWorld].map(([o, s]) => ({ object: o, state: s }))
      this.pendingWorld.clear()
      this.bridge.saveWorld(changes).catch(() => {
        this.events.message({ kind: 'error', text: 'Could not save the room. It will be saved with your next change.' })
        for (const change of changes) this.pendingWorld.set(change.object, change.state)
      })
    }, 400)
  }

  // ------------------------------------------------------------------ inspecting

  private beginInspect(item: Inspectable) {
    if (this.inspecting) return
    const root = item.root
    const saved = { parent: root.parent, position: root.position.clone(), rotation: root.rotation.clone(),
      quaternion: root.rotationQuaternion?.clone() ?? null, scaling: root.scaling.clone() }
    const hands = item.grip === 'sheet' ? this.hands : null
    const anchor = new TransformNode('inspect-anchor', this.scene)
    const light = new PointLight('inspect-light', new Vector3(0.2, 0.25, -0.1), this.scene)
    try {
      light.parent = this.player.camera
      light.intensity = 0.8
      light.range = 2
      light.diffuse = new Color3(1, 0.92, 0.82)
      light.includedOnlyMeshes = [...item.meshes, ...(hands?.meshes ?? [])]
      for (const mesh of item.meshes) mesh.material?.unfreeze()
      anchor.parent = this.player.camera
      // Fit the object to about 25 cm in front of the eye; a sheet is held in the detective's hands at its real size.
      let radius = 0.15
      for (const mesh of item.meshes) radius = Math.max(radius, mesh.getBoundingInfo().boundingSphere.radiusWorld)
      const fit = hands ? 1 : Math.min(1, 0.16 / radius)
      this.inspectSpin = { yaw: 0, pitch: 0, distance: hands ? HOLD.distance : 0.45 }
      anchor.position.set(0, hands ? -HOLD.down : -0.02, this.inspectSpin.distance)
      for (const mesh of item.meshes) mesh.renderingGroupId = 1 // always drawn in front, never clipped by walls
      hands?.hold(anchor, LIFT.handsFrom)
      const view = this.player.view
      this.player.enabled = false
      this.inspecting = {
        item, root, meshes: item.meshes, anchor, light, hands, saved, state: 'lifting', t: 0,
        from: { position: saved.position.clone(), rotation: saved.quaternion?.clone() ?? Quaternion.FromEulerVector(saved.rotation) },
        heldScale: saved.scaling.scale(fit),
        // Lifting a document to read it brings the eyes up with it; the view goes back when it is put down.
        pitch: { from: view.pitch, to: hands ? Math.min(view.pitch, 0.12) : view.pitch, yaw: view.yaw },
        reachAt: this.armsLengthTowards(saved.position),
      }
    } catch (error) {
      console.error('pick-up failed', error)
      this.recoverInspect(item, saved, anchor, light, hands)
    }
  }

  /** Puts the item back (animated); called by E, Enter or Esc while reading. */
  endInspect() {
    const inspection = this.inspecting
    if (!inspection || inspection.state !== 'held') return // a pick-up or put-down is already moving
    try {
      // From the hands back to the world: the item keeps its place on screen while it changes parent.
      const world = this.heldWorld(inspection)
      inspection.root.parent = inspection.saved.parent
      inspection.root.position.copyFrom(world.position)
      inspection.root.rotationQuaternion = world.rotation
      inspection.lowerFrom = world
      inspection.reachAt = this.armsLengthTowards(inspection.saved.position)
      inspection.state = 'lowering'
      inspection.t = 0
      this.events.inspect(null)
    } catch (error) {
      console.error('put-down failed', error)
      this.finishInspect()
    }
  }

  /** A point on the line from the eyes to `place`, no further than arm's length. */
  private armsLengthTowards(place: Vector3): Vector3 {
    const eye = this.player.camera.globalPosition
    const to = place.subtract(eye)
    const reach = Math.max(0.3, Math.min(LIFT.armsLength, to.length() - 0.04))
    return eye.add(to.normalize().scale(reach))
  }

  /** Where the held item is in the world (its local rotation is the player's turn of it under the anchor). */
  private heldWorld(inspection: Inspection) {
    const anchorWorld = inspection.anchor.computeWorldMatrix(true)
    const turn = new Matrix()
    Quaternion.FromEulerAngles(this.inspectSpin.pitch, this.inspectSpin.yaw, 0).toRotationMatrix(turn)
    const rotation = Quaternion.FromRotationMatrix(turn.multiply(anchorWorld.getRotationMatrix()))
    return { position: anchorWorld.getTranslation(), rotation }
  }

  private stepInspect(dt: number) {
    const inspection = this.inspecting
    if (!inspection) return
    try {
      inspection.t += dt
      const { root, anchor, hands, from, pitch } = inspection
      const anchorWorld = anchor.computeWorldMatrix(true)
      const toAnchor = anchorWorld.clone().invert()
      const reachLocal = Vector3.TransformCoordinates(inspection.reachAt, toAnchor)
      const ease = (a: number, b: number) => smoothstep(Math.max(0, Math.min(1, (inspection.t - a) / (b - a))))
      if (inspection.state === 'lifting') {
        // Reach: the hands come up from below the frame towards the item. Pick: the item comes into them at arm's
        // length. Lift: hands and item rise together to the reading position while the view comes up to it.
        const t = inspection.t
        const target = this.heldWorld(inspection)
        if (t < LIFT.reach) {
          hands?.place(Vector3.Lerp(LIFT.handsFrom, reachLocal, ease(0, LIFT.reach)))
        } else if (t < LIFT.pick) {
          hands?.place(reachLocal)
          const k = ease(LIFT.reach, LIFT.pick)
          root.position.copyFrom(Vector3.Lerp(from.position, inspection.reachAt, k))
          root.rotationQuaternion = Quaternion.Slerp(from.rotation, target.rotation, k)
          Vector3.LerpToRef(inspection.saved.scaling, inspection.heldScale, k, root.scaling)
        } else {
          const k = ease(LIFT.pick, LIFT.duration)
          const together = Vector3.Lerp(reachLocal, Vector3.Zero(), k)
          hands?.place(together)
          root.position.copyFrom(Vector3.TransformCoordinates(together, anchorWorld))
          root.rotationQuaternion = target.rotation
          root.scaling.copyFrom(inspection.heldScale)
          this.player.face(pitch.yaw, pitch.from + (pitch.to - pitch.from) * k)
        }
        if (t >= LIFT.duration) {
          // Exactly the last lifted pose, now carried by the anchor: no jump.
          root.parent = anchor
          root.position.setAll(0)
          root.rotationQuaternion = Quaternion.Identity()
          root.scaling.copyFrom(inspection.heldScale)
          hands?.place(Vector3.Zero())
          inspection.state = 'held'
          this.events.inspect({ title: inspection.item.title, text: inspection.item.text })
        }
      } else if (inspection.state === 'held') {
        anchor.position.z = this.inspectSpin.distance
        root.rotationQuaternion = Quaternion.FromEulerAngles(this.inspectSpin.pitch, this.inspectSpin.yaw, 0)
        hands?.updateHeld(dt, this.inspectSpin.yaw, this.inspectSpin.pitch, this.inspectSpin.distance)
      } else {
        // Put down: hands and item lower together to arm's length while the view goes back, the item returns to its
        // exact place, and the hands leave the frame.
        const t = inspection.t
        const lowerFrom = inspection.lowerFrom!
        if (t < LOWER.lift) {
          const k = ease(0, LOWER.lift)
          const fromLocal = Vector3.TransformCoordinates(lowerFrom.position, toAnchor)
          const together = Vector3.Lerp(fromLocal, reachLocal, k)
          hands?.place(together)
          root.position.copyFrom(Vector3.TransformCoordinates(together, anchorWorld))
          this.player.face(pitch.yaw, pitch.to + (pitch.from - pitch.to) * k)
        } else {
          const k = ease(LOWER.lift, LOWER.place)
          root.position.copyFrom(Vector3.Lerp(inspection.reachAt, inspection.saved.position, k))
          root.rotationQuaternion = Quaternion.Slerp(lowerFrom.rotation, from.rotation, k)
          Vector3.LerpToRef(inspection.heldScale, inspection.saved.scaling, k, root.scaling)
          hands?.place(Vector3.Lerp(reachLocal, LIFT.handsFrom, ease(LOWER.lift + 0.06, LOWER.duration)))
        }
        if (t >= LOWER.duration) this.finishInspect()
      }
    } catch (error) {
      console.error('inspect step failed', error)
      this.finishInspect()
    }
  }

  /** Back to exploring: the item exactly where it was, temporary nodes gone, shared meshes and materials untouched. */
  private finishInspect() {
    const inspection = this.inspecting
    if (!inspection) return
    this.recoverInspect(inspection.item, inspection.saved, inspection.anchor, inspection.light, inspection.hands)
  }

  private recoverInspect(item: Inspectable, saved: Inspection['saved'], anchor: TransformNode,
                         light: PointLight, hands: Hands | null) {
    const root = item.root
    root.parent = saved.parent
    root.position.copyFrom(saved.position)
    root.rotation.copyFrom(saved.rotation)
    root.rotationQuaternion = saved.quaternion
    root.scaling.copyFrom(saved.scaling)
    for (const mesh of item.meshes) mesh.renderingGroupId = 0
    hands?.release() // detach before the anchor goes
    anchor.dispose(true) // only the anchor itself: never its former children
    light.dispose()
    this.inspecting = null
    this.player.enabled = this.active
    this.events.inspect(null)
    void this.scene.whenReadyAsync().then(() => { for (const mesh of item.meshes) mesh.material?.freeze() })
  }

  // ------------------------------------------------------------------ loop

  private listen() {
    const key = (e: KeyboardEvent) => {
      if (!this.active) return
      if (e.code === 'KeyE' || e.code === 'Enter') {
        if (this.inspecting) this.endInspect()
        else void this.interactions.useCurrent()
      } else if (e.code === 'F3') {
        e.preventDefault()
        this.settings = { ...this.settings, debug: !this.settings.debug }
      } else if (this.inspecting && ['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(e.code)) {
        const step = 0.25
        if (e.code === 'ArrowLeft') this.inspectSpin.yaw -= step
        if (e.code === 'ArrowRight') this.inspectSpin.yaw += step
        if (e.code === 'ArrowUp') this.inspectSpin.pitch -= step
        if (e.code === 'ArrowDown') this.inspectSpin.pitch += step
      }
    }
    const mouse = (e: MouseEvent) => {
      if (this.inspecting && document.pointerLockElement === this.canvas) {
        this.inspectSpin.yaw += e.movementX * 0.006
        this.inspectSpin.pitch += e.movementY * 0.006
      }
    }
    const wheel = (e: WheelEvent) => {
      if (!this.inspecting) return
      this.inspectSpin.distance = Math.min(0.85, Math.max(0.28, this.inspectSpin.distance + e.deltaY * 0.0006))
    }
    const click = () => {
      if (this.active && document.pointerLockElement !== this.canvas) {
        // Esc (closing the journal or a conversation) cannot capture the mouse; a click on the house can.
        void Promise.resolve(this.canvas.requestPointerLock()).catch(() => {})
        return
      }
      if (this.active && !this.inspecting && document.pointerLockElement === this.canvas) void this.interactions.useCurrent()
    }
    window.addEventListener('keydown', key)
    window.addEventListener('mousemove', mouse)
    window.addEventListener('wheel', wheel, { passive: true })
    this.canvas.addEventListener('click', click)
    this.scene.onDisposeObservable.add(() => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('mousemove', mouse)
      window.removeEventListener('wheel', wheel)
      this.canvas.removeEventListener('click', click)
    })
  }

  private update(dt: number) {
    this.elapsed += dt
    this.player.update(dt)
    this.updatePeople(dt)
    this.updateStanders(dt)
    if (this.tweens.length) this.tweens = this.tweens.filter((tween) => tween.step(dt))
    let moved = false
    for (const door of Object.values(this.doors)) moved = door.update(dt) || moved
    for (const drawer of Object.values(this.drawers)) moved = drawer.update(dt) || moved
    if (!this.silhouette) this.zones.update(this.player.camera)
    const eye = this.player.camera.globalPosition
    this.gravesDetail?.update(eye)
    for (const s of this.standers) s.detail?.update(eye)
    this.victimDetail?.update(eye)
    // A moving door or drawer changes the moonlight's shadows. A room's map is redrawn only while the camera is in
    // that room: seen through a doorway, the pieces outside the doorway's outline are hidden and would be missing from
    // the map (moonlight then leaked through the study's ceiling onto its north wall). Until then the map waits.
    if (moved) for (const map of this.shadowMaps) this.staleShadows.add(map.room)
    for (const map of this.shadowMaps) {
      if (this.staleShadows.has(map.room) && this.zones.isWhole(map.room)) {
        map.generator.getShadowMap()?.resetRefreshCounter()
        this.staleShadows.delete(map.room)
      }
    }

    this.stepInspect(dt)
    this.holdSpeaker(dt)

    // Fire flicker: layered sines give an irregular but smooth flicker.
    const t = this.elapsed
    this.library.fire.light.intensity = 14 + Math.sin(t * 7.3) * 1.4 + Math.sin(t * 13.1 + 1.3) * 0.9 + Math.sin(t * 2.1) * 0.7
    if (this.graveFire) this.graveFire.intensity = this.library.fire.light.intensity
    // The storm cuts the power in act III: the chandelier goes dark and the house is lit by fire and candles.
    this.setPower(this.view.power_out)

    // Lightning: two quick flashes through the windows, thunder a moment later.
    this.nextLightning -= dt
    if (this.nextLightning <= 0) {
      this.nextLightning = 22 + Math.random() * 35
      this.flash()
    }

    const prompt = this.inspecting ? null : this.interactions.update()
    this.events.prompt(this.active ? prompt : null)
    if (this.audio) {
      const p = this.player.camera.globalPosition
      const f = this.player.forward
      this.audio.listen(p.x, p.y, p.z, f.x, f.y, f.z)
    }
  }

  private flash() {
    const moons = [this.library.moon, this.study.moon]
    const sky = this.library.sky
    const base = this.library.moon.intensity
    const pulses = [[0, 7], [0.09, base], [0.18, 5], [0.32, base]] as const
    for (const [delay, value] of pulses) {
      setTimeout(() => {
        if (this.disposed) return
        for (const moon of moons) moon.intensity = value
        sky.emissiveColor = value > base ? new Color3(2.2, 2.2, 2.6) : new Color3(1, 1, 1)
      }, delay * 1000)
    }
    this.audio?.thunder(1 + Math.random() * 2.5)
  }

  private emitStats() {
    if (!this.settings.debug) return
    const p = this.player.position
    this.events.stats({
      fps: Math.round(1 / this.frameTime),
      drawCalls: this.instrumentation.drawCallsCounter.current,
      room: { hall: 'main_hall', library: 'library', study: 'study' }[roomAt(p.x, p.z)],
      target: this.interactions.current?.id ?? '-',
      position: `${p.x.toFixed(2)}, ${p.y.toFixed(2)}, ${p.z.toFixed(2)}`,
      scale: Math.round((1 / this.scale) * 100),
    })
  }

  /** For automated playtests: where the player is and what they aim at. */
  debugState() {
    const p = this.player.position
    return { x: p.x, y: p.y, z: p.z, target: this.interactions.current?.id ?? null, world: { ...this.world },
      inspecting: Boolean(this.inspecting), doorAngle: this.doors[LIBRARY_DOOR.id]!.angle,
      drawerZ: this.library.drawer.box.position.z, ceiling: HEIGHT, fps: 1 / this.frameTime,
      drawCalls: this.instrumentation.drawCallsCounter.current, active: this.active, scale: this.scale,
      room: roomAt(p.x, p.z), rooms: this.zones.rooms, studyDoorAngle: this.doors[STUDY_DOOR.id]!.angle,
      studyDoorOpenness: this.doors[STUDY_DOOR.id]!.openness, studyDrawer: this.drawers.writing_desk!.openness,
      studyHallDoorOpenness: this.doors[STUDY_HALL_DOOR.id]!.openness,
      studyLocked: this.studyLocked() }
  }

  /**
   * For automated playtests: where the butler's crown and waist appear in the view (shares of its height from the
   * top, and of its width from the left), the field of view and the key light's strength.
   */
  debugFraming() {
    const points = (this.speaker ?? this.graves)?.framePoints()
    if (!points) return null
    const camera = this.player.camera
    const width = this.engine.getRenderWidth()
    const height = this.engine.getRenderHeight()
    const project = (p: Vector3) =>
      Vector3.Project(p, Matrix.Identity(), this.scene.getTransformMatrix(), camera.viewport.toGlobal(width, height))
    const crown = project(points.crown)
    const waist = project(points.waist)
    return { crown: crown.y / height, waist: waist.y / height, across: crown.x / width,
      fov: (camera.fov * 180) / Math.PI, light: this.talkLight?.intensity ?? 0 }
  }

  /**
   * For review pictures: mark the wound a clue text names on the body, as the first examination does, kneel by the
   * head and look at it. Stays kneeling (the picture is taken next). Returns where the mark is, or null.
   */
  async debugShowWound(text: string) {
    if (!this.victim) return null
    this.setExamining(true) // as in a real examination: the prompt and the aiming dot step aside
    const kneel = this.kneelTo(this.victim.focus(0), false)
    const at = this.victim.showWound(text)
    this.relight()
    if (at) {
      await new Promise((resolve) => setTimeout(resolve, 450))
      kneel.look(at)
    }
    await new Promise((resolve) => setTimeout(resolve, 1400))
    return at ? [at.x, at.y, at.z] : null
  }

  /** For review pictures: hold the butler's mouth in one shape ('viseme_sil' is closed), or null to release it. */
  debugHoldViseme(viseme: string | null, who: PersonId = 'graves') {
    this.personById(who)?.holdViseme(viseme)
  }

  /** For automated playtests: portal culling on (normal) or off (every room drawn, for comparisons). */
  debugCulling(on: boolean) {
    this.zones.enabled = on
  }

  /** For automated playtests: people drawn by distance ('auto'), or forced full ('near') or light ('light'). */
  debugDetail(mode: 'auto' | 'near' | 'light') {
    for (const detail of [this.gravesDetail, ...this.standers.map((s) => s.detail), this.victimDetail]) if (detail) detail.mode = mode
  }

  /** For automated playtests: which version of each person is drawn, and how far away they are along the floor. */
  debugDetailState() {
    const eye = this.player.camera.globalPosition
    return {
      graves: this.graves ? { light: this.gravesDetail?.light ?? false, distance: floorDistance(eye, this.graves.position) } : null,
      ...Object.fromEntries(this.standers.map((s) => [s.id, s.person ? { light: s.detail?.light ?? false, distance: floorDistance(eye, s.person.position) } : null])),
      victim: this.victim ? { light: this.victimDetail?.light ?? false, distance: floorDistance(eye, this.victim.root.position) } : null,
    }
  }

  /**
   * For automated playtests: each part of a person against its lighter copy in the current pose (skinned on the CPU
   * for the butler, so the comparison follows his animation and look). Returns the parts' triangle counts and how far
   * apart the two outlines are (the largest difference between their boxes, metres), plus whether the copy has face
   * shapes (it must not).
   */
  debugCopyMatch(who: PersonId | 'victim') {
    const detail = who === 'graves' ? this.gravesDetail : who === 'victim' ? this.victimDetail : this.stander(who)?.detail
    if (!detail) return null
    return detail.pairs.filter((pair): pair is [Mesh, Mesh] => pair[1] !== null).map(([part, copy]) => {
      const skinned = Boolean(part.skeleton)
      part.computeWorldMatrix(true)
      copy.computeWorldMatrix(true)
      part.refreshBoundingInfo({ applySkeleton: skinned, applyMorph: false })
      copy.refreshBoundingInfo({ applySkeleton: skinned, applyMorph: false })
      const a = part.getBoundingInfo().boundingBox
      const b = copy.getBoundingInfo().boundingBox
      const gap = Math.max(...[0, 1, 2].flatMap((i) => [Math.abs(a.minimumWorld.asArray()[i]! - b.minimumWorld.asArray()[i]!),
        Math.abs(a.maximumWorld.asArray()[i]! - b.maximumWorld.asArray()[i]!)]))
      return { part: part.name, triangles: [part.getTotalIndices() / 3, copy.getTotalIndices() / 3], gap,
        centre: a.centerWorld.asArray(), size: a.extendSizeWorld.scale(2).asArray(), copyShapes: Boolean(copy.morphTargetManager),
        sameSkeleton: part.skeleton === copy.skeleton }
    })
  }

  /**
   * For automated playtests: how many shaders have been compiled so far (a rise across a moment means one was compiled
   * then). The people's lighter copies need none of their own at their first switch: the readiness check before the
   * house is shown covers every mesh in the scene, the copies included (measured in mystery-ada.spec.ts).
   */
  debugShaders() {
    return { compiled: this.compiledShaders() }
  }

  /** For automated playtests: the frame cap (0 = none), without the settings page. */
  debugFrameCap(cap: 0 | 30 | 60) {
    this.settings = { ...this.settings, frameCap: cap }
  }

  /**
   * For automated playtests: the intervals between drawn frames over `ms` milliseconds (mean, 95th percentile, worst)
   * and the CPU time Babylon spent per frame.
   */
  async debugFrameTimes(ms: number) {
    this.instrumentation.captureFrameTime = true
    this.frameSamples = []
    await new Promise((resolve) => setTimeout(resolve, ms))
    const samples = [...(this.frameSamples ?? [])].sort((a, b) => a - b)
    this.frameSamples = null
    const cpu = this.instrumentation.frameTimeCounter.average
    this.instrumentation.captureFrameTime = false
    const round = (n: number) => Math.round(n * 10) / 10
    return { frames: samples.length, meanMs: round(samples.reduce((a, b) => a + b, 0) / Math.max(1, samples.length)),
      p95Ms: round(samples[Math.floor(samples.length * 0.95)] ?? 0), maxMs: round(samples[samples.length - 1] ?? 0), cpuMs: round(cpu) }
  }

  /**
   * For the budget table: triangles per room (everything the room's builder made, drawn or not),
   * per character, what is drawn this frame (triangles, meshes, draw calls, rooms), and an estimate of GPU memory
   * (textures as uncompressed with mipmaps, vertex and index buffers, the canvas's own buffers).
   */
  debugBudget() {
    const triangles = (m: AbstractMesh) => (m.getTotalIndices() / 3) * Math.max(1, (m as Mesh).thinInstanceCount || 1)
    const sum = (meshes: AbstractMesh[]) => Math.round(meshes.reduce((n, m) => n + triangles(m), 0))
    const rooms = Object.fromEntries((['hall', 'library', 'study'] as Room[]).map((room) => {
      const meshes = this.zones.membersOf(room)
      return [room, { meshes: meshes.length, triangles: sum(meshes) }]
    }))
    const characters = { graves: sum(this.graves?.meshes ?? []), ...Object.fromEntries(this.standers.map((s) => [s.id, sum(s.person?.meshes ?? [])])),
      victim: sum(this.victim?.allMeshes ?? []),
      hands: sum(this.hands?.meshes ?? []) }
    // Babylon lists a person's part as active even when it draws the part's lighter copy in its place (detail.ts):
    // count what is drawn, as the scene's selector picks it.
    const active = this.scene.getActiveMeshes()
    const camera = this.player.camera
    const drawnMeshes: AbstractMesh[] = []
    for (let i = 0; i < active.length; i++) {
      const mesh = active.data[i]!
      const shown = this.scene.customLODSelector ? this.scene.customLODSelector(mesh, camera) : mesh
      if (shown) drawnMeshes.push(shown)
    }
    let textures = 0
    for (const t of this.engine.getLoadedTexturesCache()) {
      const depth = t.format >= 13 && t.format <= 19
      const bytes = depth ? 4 : t.type === 1 ? 16 : t.type === 2 ? 8 : 4
      textures += t.width * t.height * bytes * (t.isCube ? 6 : 1) * (t.generateMipMaps ? 4 / 3 : 1)
    }
    let geometry = 0
    for (const g of this.scene.geometries) {
      for (const kind of g.getVerticesDataKinds()) geometry += (g.getVerticesData(kind)?.length ?? 0) * 4
      geometry += g.getTotalIndices() * 4
    }
    for (const m of this.scene.meshes) geometry += ((m as Mesh).thinInstanceCount || 0) * 80
    const screen = this.engine.getRenderWidth() * this.engine.getRenderHeight() * 4 * 3
    const mb = (bytes: number) => Math.round(bytes / 1e5) / 10
    return {
      rooms,
      characters,
      drawn: { triangles: sum(drawnMeshes), meshes: drawnMeshes.length, draws: this.instrumentation.drawCallsCounter.current, rooms: this.zones.rooms,
        // Babylon's own count of the triangles sent last frame (what was actually drawn, copies included).
        engineTriangles: Math.round(this.scene.getActiveIndices() / 3) },
      memoryMb: { textures: mb(textures), geometry: mb(geometry), screen: mb(screen), total: mb(textures + geometry + screen) },
    }
  }

  /** For automated playtests: the butler's animation, look and face state. */
  debugCharacter(who: PersonId = 'graves') {
    return this.personById(who)?.debugState() ?? null
  }

  /** For automated playtests: the butler's foot and head joint heights, and how far his gaze is off the camera. */
  debugCharacterBody(who: PersonId = 'graves') {
    const person = this.personById(who)
    return person ? { ...person.debugBody(), gaze: person.debugGaze() } : null
  }

  /**
   * For automated playtests: the body's footprint on the floor (from its meshes), the nearest bookshelf front to the
   * east (from the shelves' own colliders), where the cuff is, and whether the trace and the weapon are shown.
   */
  debugBody() {
    if (!this.victim) return null
    // What the body must keep clear of to its east: the library's shelves, or the study's writing desk.
    const clear = this.view.murder_room === 'study' ? this.study.body.keepClear : this.library.searchables.bookshelves ?? []
    const shelves = clear.map((m) => m.getBoundingInfo().boundingBox)
    const body = this.victim.bounds
    const facing = shelves.filter((b) => b.centerWorld.x > 0 && b.minimumWorld.z < body.maxZ && b.maximumWorld.z > body.minZ)
    return {
      bounds: body,
      shelfFront: Math.min(...facing.map((b) => b.minimumWorld.x)),
      focus: [0, 1, 2].map((layer) => this.victim!.focus(layer).asArray()),
      trace: this.victim.traceShown,
      traceReady: this.victim.traceReady,
      weapon: this.weapon ? this.weapon.position.asArray() : null,
    }
  }

  /** For automated playtests: whether the detective's hands are holding something, and how visible they are. */
  debugHands() {
    return this.hands ? { holding: this.hands.root.isEnabled(), shown: this.hands.visibility, state: this.inspecting?.state ?? 'world' } : null
  }

  /**
   * For review pictures: puts a person at a place on the floor facing a point (and keeps the butler from his round).
   */
  debugPlace(who: PersonId, x: number, z: number, faceX: number, faceZ: number) {
    const person = this.personById(who)
    if (!person) return
    if (person === this.graves) this.patrolTimer = Number.POSITIVE_INFINITY
    person.walkTo([])
    person.root.position.set(x, 0, z)
    const stander = this.stander(who)
    if (stander) {
      stander.home.set(x, 0, z)
      stander.facing.set(faceX, 0, faceZ)
    }
    person.face(new Vector3(faceX, 0, faceZ))
    // Lit by the room it now stands in (materials thawed for the change, then frozen again, as for the power cut).
    this.freezeMaterials(false)
    this.lightByRoom(person)
    void this.scene.whenReadyAsync().then(() => this.freezeMaterials(true))
  }

  /** For review pictures (the range-of-motion clip): holds `clip` `seconds` in on a person, or lets them go (null). */
  debugHoldClip(who: PersonId, clip: Clip | null, seconds = 0) {
    const person = this.personById(who)
    if (!person) return false
    if (clip === null) {
      person.resume()
      return true
    }
    return person.holdClip(clip, seconds)
  }

  /**
   * For automated playtests: while a person walks, the world speed of their planted foot (the lower ball of the
   * foot) over `ms` milliseconds, frame by frame: it should read near zero (the 3d-animation skill's readout). Also
   * the walk's playback rate and the ground speed.
   */
  async debugFootSpeed(who: PersonId, ms: number) {
    const person = this.personById(who)
    if (!person) return null
    const balls = ['ball_l', 'ball_r'].map((n) => person.root.getChildTransformNodes(false).find((t) => t.name === n))
    if (!balls[0] || !balls[1]) return null
    const speeds: number[] = []
    let last: Vector3 | null = null
    let lastFoot = -1
    const sample = this.scene.onAfterRenderObservable.add(() => {
      const at = balls.map((b) => b!.getAbsolutePosition().clone())
      const foot = at[0]!.y < at[1]!.y ? 0 : 1
      const dt = this.engine.getDeltaTime() / 1000
      if (last && foot === lastFoot && dt > 0 && at[foot]!.y < 0.03 && person.walking) {
        speeds.push(Math.hypot(at[foot]!.x - last.x, at[foot]!.z - last.z) / dt)
      }
      last = at[foot]!
      lastFoot = foot
    })
    await new Promise((resolve) => setTimeout(resolve, ms))
    this.scene.onAfterRenderObservable.remove(sample)
    speeds.sort((a, b) => a - b)
    const walk = person.debugState().weights
    return { samples: speeds.length, median: speeds[Math.floor(speeds.length / 2)] ?? null,
      p90: speeds[Math.floor(speeds.length * 0.9)] ?? null, walkWeight: walk.walk ?? 0, speedRatio: person.walkSpeedRatio() }
  }

  /** For review pictures: a person walks through the given points (x, z pairs) and stops at the last. */
  debugWalk(who: PersonId, points: number[][]) {
    const person = this.personById(who)
    if (person === this.graves) this.patrolTimer = Number.POSITIVE_INFINITY
    person?.walkTo(points.map(([x, z]) => new Vector3(x!, 0, z!)))
  }

  /**
   * For review pictures in black: everything but the people hidden, and the people drawn flat black against white
   * (the silhouette test: each must be nameable from the outline alone). `false` puts everything back.
   */
  debugSilhouette(on: boolean) {
    const people = this.people().flatMap((p) => [...p.meshes, ...p.copies])
    if (on && !this.silhouette) {
      const black = new StandardMaterial('silhouette', this.scene)
      black.disableLighting = true
      black.emissiveColor = Color3.Black()
      const materials = new Map<AbstractMesh, Material | null>()
      for (const mesh of people) {
        materials.set(mesh, mesh.material)
        mesh.material = black
      }
      const hidden = this.scene.meshes.filter((m) => !people.includes(m) && m.isVisible)
      for (const mesh of hidden) mesh.isVisible = false
      this.silhouette = { materials, hidden }
      this.scene.clearColor.set(1, 1, 1, 1)
    } else if (!on && this.silhouette) {
      for (const [mesh, material] of this.silhouette.materials) mesh.material = material
      for (const mesh of this.silhouette.hidden) mesh.isVisible = true
      this.silhouette = null
      this.scene.clearColor.set(0.01, 0.012, 0.02, 1)
    }
  }

  /** For automated playtests: keep the butler by the hearth (no round) so a test can find him there. */
  debugStayHome() {
    this.patrolTimer = Number.POSITIVE_INFINITY
  }

  /** For automated playtests: start the butler's round now instead of waiting for his timer. */
  debugPatrolNow() {
    this.patrolTimer = 0
  }

  /** For automated playtests: turn to face a point (playtests cannot capture the mouse). */
  debugFace(x: number, y: number, z: number) {
    const eye = this.player.camera.globalPosition
    const dx = x - eye.x
    const dz = z - eye.z
    this.player.face(Math.atan2(dx, dz), -Math.atan2(y - eye.y, Math.hypot(dx, dz)))
  }

  dispose() {
    this.disposed = true
    if (this.saveTimer) clearTimeout(this.saveTimer)
    window.removeEventListener('resize', this.resize)
    this.audio?.dispose()
    this.scene?.dispose()
    this.engine?.dispose()
  }
}
