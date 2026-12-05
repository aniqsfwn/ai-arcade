// Quiz Showdown studio: one contestant (Pip, the Rookie) at his podium, the host (Vivi Volt) at her mark, the main
// LED screen (round titles, the question, the reveal), the stage floor with its light rings and the halo arch, under
// the show's light rig. Two fixed cameras joined by plain editorial cuts: the wide shot from behind the player's place
// at the front edge of the stage, and the question shot, chest-up on the contestant (his face well over 120 px tall at
// 1080p). The page's show (components/quiz/QuizShow.vue) drives the cuts, the screen, the podium score and the cast. Performance rule (the target
// machine is the build PC, RTX 3060): holds 60 fps with the 60 cap in the busiest view, 95th-percentile frame under 20 ms;
// the earlier triangle, draw-call and texture budget is no longer a limit. Nothing flashes. Layout and colours: docs/quiz-showdown/the art direction.
//
// Axes: the stage centre is the origin, y up; the audience and the cameras are on -z, the screen at +z, so the cast
// faces -z. Stage left (the performers' left) is +x, the viewer's right.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { UniversalCamera } from '@babylonjs/core/Cameras/universalCamera'
import { CreateDisc } from '@babylonjs/core/Meshes/Builders/discBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreatePlane } from '@babylonjs/core/Meshes/Builders/planeBuilder'
import { CreateTube } from '@babylonjs/core/Meshes/Builders/tubeBuilder'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { Matrix, Vector3 } from '@babylonjs/core/Maths/math.vector'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import type { Light } from '@babylonjs/core/Lights/light'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { Material } from '@babylonjs/core/Materials/material'
import { QuizCharacter } from './character'
import { addShowLights, BACKGROUND } from './showLights'
import type { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { dressStudio, WIDE_ONLY, type StudioLook } from './studioLook'

/** A fixed camera: the wide shot, the host's medium shot, or the chest-up question shot of one contestant. */
export type Shot = 'wide' | 'host' | `question:${string}`

/** What the main LED screen shows: a title card, or the question with (after the reveal) the right answer marked. */
export type ScreenCard =
  | { kind: 'title', heading: string, title: string, sub?: string }
  | { kind: 'question', heading: string, question: string, answers: string[], correct?: string | null }

/** How a podium display or the player's console reads at the moment. */
export type PodiumState = { score?: number, highlight?: boolean, name?: string }

const LOBBY_CARD: ScreenCard = { kind: 'title', heading: 'TONIGHT ON', title: 'QUIZ SHOWDOWN', sub: 'Five rounds · the last one counts double' }

const COLOURS = {
  night: '#120B2E', structure: '#2A2740', structureLight: '#3A3656', cyan: '#2DE2FF', magenta: '#FF3D9A',
  gold: '#FFC23D', text: '#F4F7FF',
}

type Mark = 'triangle' | 'square' | 'diamond' | 'star'
/** The contestants this studio knows (ART_DIRECTION section 3): the model, the podium's colour and shape mark, and
 * where the podium stands (Rookie stage left, Joker centre left, Professor stage right), turned a little towards
 * the stage centre. */
export const CAST: Record<string, { model: string, name: string, role: string, colour: string, mark: Mark, podium: Vector3, energy: number }> = {
  rookie: { model: 'pip', name: 'PIP', role: 'The Rookie', colour: '#FF8A3D', mark: 'triangle', podium: new Vector3(2.4, 0, -0.5), energy: 1 },
  professor: { model: 'ada', name: 'ADA', role: 'The Professor', colour: '#4C7DFF', mark: 'square', podium: new Vector3(-2.4, 0, -0.5), energy: 0.6 },
}
/** The contestants' podium drum: its top's height and radius (the hands rest on it). */
const PODIUM_TOP = { height: 1.02, radius: 0.39 }
const PLAYER_PODIUM = new Vector3(0, 0, -4.4) // front centre, the wide shot looks over it
const HOST_MARK = new Vector3(0, 0, 2.1) // centre back, in front of the screen
const HOST_FACING = new Vector3(0, 0, -1)
const DEG = Math.PI / 180
const SCREEN = { centre: new Vector3(0, 3.35, 4.0), width: 5.6, height: 2.8 }

type Podium = { tex: DynamicTexture, colour: string, mark: Mark, name: string, role: string, state: Required<PodiumState> }

export class QuizStudio {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: UniversalCamera
  readonly contestants: Record<string, QuizCharacter> = {}
  readonly host: QuizCharacter
  ready: Promise<void>
  shot: Shot = 'wide'
  private instrumentation: SceneInstrumentation
  private shots = new Map<string, { eye: Vector3, target: Vector3, fov: number }>()
  private archPath: Vector3[] = []
  private floor: { mesh: Mesh, material: PBRMaterial } | null = null
  /** The studio look's parts, when dressed (null with ?look=0). */
  look: StudioLook | null = null
  /** How far each contestant's hands ended from their points on the podium (metres), for tests. */
  reachErrors: Record<string, Record<'l' | 'r', number>> = {}
  /** Where the main screen and the player's podium are, for the host's gestures. */
  readonly screenCentre = SCREEN.centre.clone()
  readonly playerPodium = PLAYER_PODIUM.add(new Vector3(0, 1.1, 0))
  private rendered: number[] = [] // times of the frames drawn in the last second (the engine's own count includes skipped ones)
  private screenTex: DynamicTexture | null = null
  private podiums = new Map<string, Podium>()
  private lights: { light: Light, base: number }[] = []
  private lightLevel = { from: 1, to: 1, start: 0, ms: 0 }

  constructor(canvas: HTMLCanvasElement, readonly cast: string[] = Object.keys(CAST), private card: ScreenCard = LOBBY_CARD) {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true, antialias: true })
    this.scene = new Scene(this.engine)
    this.scene.clearColor = Color4.FromHexString(`${BACKGROUND}FF`)
    this.scene.skipPointerMovePicking = true
    this.camera = new UniversalCamera('camera', new Vector3(0, 2.2, -7.5), this.scene)
    this.camera.minZ = 0.05
    this.camera.maxZ = 60
    this.instrumentation = new SceneInstrumentation(this.scene)
    this.instrumentation.captureFrameTime = true
    for (const id of cast) this.contestants[id] = new QuizCharacter(this.scene, CAST[id]!.model)
    this.host = new QuizCharacter(this.scene, 'vivi')
    this.ready = this.load()
    this.scene.onBeforeRenderObservable.add(() => {
      for (const c of Object.values(this.contestants)) c.update(this.camera.position)
      this.host.update(this.camera.position)
      this.updateLights()
    })
    // ?fps=60 caps the frame rate (headed test runs on the shared PC); without it the loop runs at the screen rate
    const cap = Number(new URLSearchParams(globalThis.location?.search ?? '').get('fps')) || 0
    let last = 0
    this.engine.runRenderLoop(() => {
      const now = performance.now()
      if (cap > 0 && now - last < 1000 / cap - 1) return
      // keep the cap's own rhythm (on a 165 Hz screen: frames 2 and 3 refreshes apart, an average of 60), rather
      // than restarting it at each drawn frame, which on 165 Hz gives every third refresh: 55 a second
      last = cap > 0 ? Math.max(last + 1000 / cap, now - 1000 / cap) : now
      this.scene.render()
      this.rendered.push(now)
      while (this.rendered.length && this.rendered[0]! < now - 1000) this.rendered.shift()
    })
  }

  /** The first contestant (the one the single-contestant code and tests mean). */
  get contestant(): QuizCharacter {
    return this.contestants[this.cast[0]!]!
  }

  private async load(): Promise<void> {
    await Promise.all([...Object.values(this.contestants).map((c) => c.load()), this.host.load(), document.fonts?.ready])
    for (const id of this.cast) {
      const facing = towardsCentre(CAST[id]!.podium)
      const c = this.contestants[id]!
      c.place(CAST[id]!.podium.subtract(facing.scale(0.62)), facing) // clear of the rim
      this.reachErrors[id] = c.restHandsOn(CAST[id]!.podium, PODIUM_TOP.radius, PODIUM_TOP.height)
      if (c.body) {
        c.body.energy = CAST[id]!.energy
        c.body.talkArms = false // hands stay on the podium while they speak
      }
    }
    this.host.place(HOST_MARK, HOST_FACING)
    // the rig's magenta spot comes from high behind and falls on the cast
    const heads = [...Object.values(this.contestants).map((c) => c.headPosition()), this.host.headPosition()]
    const between = heads.reduce((a, b) => a.add(b), Vector3.Zero()).scale(1 / heads.length)
    this.lights = addShowLights(this.scene, new Vector3(0, 1.5, 0.6), new Vector3(0, 0, -1),
      { position: new Vector3(3.8, 4.4, 3.0), target: between.subtract(new Vector3(0, 0.4, 0)), angle: 80, intensity: 6 })
      .map((light) => ({ light, base: light.intensity }))
    this.buildSet()
    // the studio look (shadows, reflecting floor, bloom, lighting rig, audience); ?look=0 leaves it out, to compare
    if (new URLSearchParams(globalThis.location?.search ?? '').get('look') !== '0') this.dress()
    this.planShots()
    this.setShot('wide')
    for (const c of Object.values(this.contestants)) c.lookAtPoint('camera')
    this.host.lookAtPoint('camera')
    await this.scene.whenReadyAsync()
  }

  private buildSet(): void {
    const scene = this.scene
    // the 12 m stage: a glossy dark floor (no reflections yet) with two cyan light rings in one mesh
    const floor = CreateDisc('stage_floor', { radius: 6, tessellation: 96 }, scene)
    floor.rotation.x = Math.PI / 2
    const floorMat = new PBRMaterial('stage_floor', scene)
    floorMat.albedoColor = Color3.FromHexString('#0C0820').toLinearSpace() // PBR colours are linear
    floorMat.metallic = 0
    floorMat.roughness = 0.6
    floorMat.specularIntensity = 0.15 // the rim light grazing the floor made a wide pale sheet
    floor.material = floorMat
    this.floor = { mesh: floor, material: floorMat }
    const rings = Mesh.MergeMeshes([ring('ring_outer', 5.9, 0.025, 128, scene), ring('ring_inner', 3.2, 0.018, 96, scene)], true)!
    rings.name = 'stage_rings'
    rings.position.y = 0.01
    rings.material = this.glow('stage_rings', COLOURS.cyan, 0.85)

    const drumMat = new PBRMaterial('podium_drum', scene)
    drumMat.albedoColor = Color3.FromHexString(COLOURS.structureLight).toLinearSpace()
    drumMat.metallic = 0.15
    drumMat.roughness = 0.6
    // each contestant's podium: a tapered drum, a light trim in their colour, a front display with mark, name, score
    for (const id of this.cast) {
      const c = CAST[id]!
      const facing = towardsCentre(c.podium)
      this.podium(id, c.podium, facing, c.colour, drumMat)
      this.podiums.set(id, { tex: this.display(`podium_display_${id}`, c.podium.add(new Vector3(0, 0.66, 0)).add(facing.scale(0.43)), facing),
        colour: c.colour, mark: c.mark, name: c.name, role: c.role, state: { score: 0, highlight: false, name: c.name } })
      this.drawPodium(id)
    }
    // the player's podium, front centre, facing the stage: the wide shot looks over it at its console
    this.podium('player', PLAYER_PODIUM, new Vector3(0, 0, 1), COLOURS.gold, drumMat)
    const consoleTex = this.display('player_console', PLAYER_PODIUM.add(new Vector3(0, 1.06, -0.12)), new Vector3(0, 0, -1), 0.5, 0.25)
    scene.getMeshByName('player_console')!.rotation.x = Math.PI / 2 - 0.5 // lying back on the top, read from behind and above
    this.podiums.set('player', { tex: consoleTex, colour: COLOURS.gold, mark: 'star', name: 'YOU', role: 'Challenger',
      state: { score: 0, highlight: false, name: 'YOU' } })
    this.drawPodium('player')

    // the main LED screen with the question card, inside the halo arch
    const screen = CreatePlane('main_screen', { width: SCREEN.width, height: SCREEN.height }, scene)
    screen.position = SCREEN.centre.clone() // a plane's front faces -z: towards the audience
    screen.material = this.screenMaterial()
    this.showScreen(this.card)
    const r = 4.1
    const path: Vector3[] = [new Vector3(-r, 0, 4.06), new Vector3(-r, 2.0, 4.06)]
    for (let i = 1; i < 40; i++) {
      const a = Math.PI - (Math.PI * i) / 40
      path.push(new Vector3(Math.cos(a) * r, 2.0 + Math.sin(a) * r, 4.06))
    }
    path.push(new Vector3(r, 2.0, 4.06), new Vector3(r, 0, 4.06))
    this.archPath = path
    const arch = CreateTube('halo_arch', { path, radius: 0.09, tessellation: 14, cap: Mesh.CAP_ALL }, scene)
    arch.material = this.glow('halo_arch', COLOURS.magenta, 0.75)
  }

  private podium(id: string, at: Vector3, facing: Vector3, colour: string, drumMat: PBRMaterial): void {
    const drum = CreateCylinder(`podium_drum_${id}`, { height: PODIUM_TOP.height, diameterTop: PODIUM_TOP.radius * 2, diameterBottom: 0.9, tessellation: 40 }, this.scene)
    drum.position = at.add(new Vector3(0, PODIUM_TOP.height / 2, 0))
    drum.material = drumMat
    drum.rotation.y = Math.atan2(facing.x, facing.z)
    // a dark glossy top (the drum's own cap took the light as a pale disc)
    const top = CreateDisc(`podium_top_${id}`, { radius: PODIUM_TOP.radius - 0.004, tessellation: 40 }, this.scene)
    top.rotation.x = Math.PI / 2
    top.position = at.add(new Vector3(0, PODIUM_TOP.height + 0.002, 0))
    top.material = this.podiumTop ??= this.topMaterial()
    const trim = ring(`podium_trim_${id}`, 0.4, 0.018, 64, this.scene)
    trim.position = at.add(new Vector3(0, 1.03, 0))
    trim.material = this.glow(`podium_trim_${id}`, colour, 1)
  }

  /** A display panel facing `facing` (a plane shows its front towards -z, so it is turned to face that way). */
  private display(name: string, at: Vector3, facing: Vector3, width = 0.52, height = 0.26): DynamicTexture {
    const plane = CreatePlane(name, { width, height }, this.scene)
    plane.rotation.y = Math.atan2(facing.x, facing.z) + Math.PI
    plane.position = at
    const tex = new DynamicTexture(name, { width: 512, height: 256 }, this.scene, true)
    const m = new StandardMaterial(name, this.scene)
    m.emissiveTexture = tex
    m.disableLighting = true
    plane.material = m
    return tex
  }

  private podiumTop: PBRMaterial | null = null
  private topMaterial(): PBRMaterial {
    const m = new PBRMaterial('podium_top', this.scene)
    m.albedoColor = Color3.FromHexString('#17112E').toLinearSpace()
    m.metallic = 0
    m.roughness = 0.8 // matte: a glossy top caught the cyan rim light as a pale sheet on one side
    return m
  }

  /** An unlit glowing material (light strips, rings): emissive only, so it reads the same from every camera. */
  private glow(name: string, hex: string, strength: number): StandardMaterial {
    const m = new StandardMaterial(name, this.scene)
    m.emissiveColor = Color3.FromHexString(hex).scale(strength)
    m.disableLighting = true
    return m
  }

  /** A podium display or the player's console: score, a highlight while introduced, the player's name. */
  setPodium(id: string, state: PodiumState): void {
    const p = this.podiums.get(id)
    if (!p) return
    p.state = { ...p.state, ...Object.fromEntries(Object.entries(state).filter(([, v]) => v !== undefined)) }
    this.drawPodium(id)
  }

  /** Kept for the single-contestant code: the first contestant's score. */
  setPodiumScore(points: number): void {
    this.setPodium(this.cast[0]!, { score: points })
  }

  private drawPodium(id: string): void {
    const p = this.podiums.get(id)!
    const ctx = p.tex.getContext() as unknown as CanvasRenderingContext2D
    ctx.textAlign = 'left'
    ctx.fillStyle = p.state.highlight ? '#2A1F5C' : '#0D0A22'
    ctx.fillRect(0, 0, 512, 256)
    ctx.strokeStyle = p.colour
    ctx.lineWidth = p.state.highlight ? 14 : 6
    ctx.strokeRect(10, 10, 492, 236)
    ctx.fillStyle = p.colour // the shape mark, never colour alone
    markPath(ctx, p.mark, 96, 84, 38)
    ctx.fill()
    ctx.font = '800 76px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
    ctx.textBaseline = 'alphabetic'
    ctx.fillText(fit(ctx, p.state.name.toUpperCase(), 300), 160, 116)
    ctx.fillStyle = COLOURS.text
    ctx.font = '600 34px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif'
    ctx.fillText(p.role, 56, 186)
    ctx.textAlign = 'right'
    ctx.font = '800 96px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
    ctx.fillStyle = COLOURS.gold
    ctx.fillText(String(p.state.score), 466, 216)
    p.tex.update()
  }

  /** The lights at a fraction of their level (0..1), reached over `seconds` (the opening brings them up). */
  setLightLevel(level: number, seconds = 0): void {
    this.lightLevel = { from: this.currentLevel(), to: level, start: performance.now(), ms: seconds * 1000 }
    this.updateLights()
  }

  private currentLevel(): number {
    const { from, to, start, ms } = this.lightLevel
    const t = ms <= 0 ? 1 : Math.min(1, (performance.now() - start) / ms)
    return from + (to - from) * (t * t * (3 - 2 * t))
  }

  private updateLights(): void {
    const level = this.currentLevel()
    for (const { light, base } of this.lights) light.intensity = base * level
  }

  private screenMaterial(): StandardMaterial {
    this.screenTex = new DynamicTexture('main_screen', { width: 1024, height: 512 }, this.scene, true)
    this.screenTex.level = 0.9 // a little under full brightness, so the wall does not glare
    const m = new StandardMaterial('main_screen', this.scene)
    m.emissiveTexture = this.screenTex // emissive colour adds to the texture in a StandardMaterial: it stays black
    m.disableLighting = true
    return m
  }

  /** Draws a card on the main LED screen (the HTML card on the page stays the source of truth for reading). */
  showScreen(card: ScreenCard): void {
    this.card = card
    const tex = this.screenTex
    if (!tex) return
    const W = 1024
    const H = 512
    const ctx = tex.getContext() as unknown as CanvasRenderingContext2D
    ctx.textAlign = 'left'
    const bg = ctx.createLinearGradient(0, 0, 0, H)
    bg.addColorStop(0, '#1C1250')
    bg.addColorStop(1, '#0E0A2A')
    ctx.fillStyle = bg
    ctx.fillRect(0, 0, W, H)
    ctx.strokeStyle = COLOURS.cyan
    ctx.lineWidth = 6
    ctx.strokeRect(14, 14, W - 28, H - 28)
    ctx.fillStyle = COLOURS.cyan
    ctx.font = 'italic 800 40px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
    ctx.textBaseline = 'top'
    if (card.kind === 'title') {
      ctx.textAlign = 'center'
      ctx.fillText(card.heading, W / 2, 120)
      ctx.fillStyle = COLOURS.text
      let size = 120 // a long title (the final scores of three players) gets smaller until it fits inside the frame
      do {
        ctx.font = `italic 800 ${size}px "Big Shoulders Display Variable", "Arial Narrow", sans-serif`
        size -= 4
      } while (size > 48 && ctx.measureText(card.title).width > W - 120)
      ctx.fillText(card.title, W / 2, 180 + (120 - size - 4) / 2)
      if (card.sub) {
        ctx.fillStyle = COLOURS.gold
        ctx.font = '600 38px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif'
        ctx.fillText(card.sub, W / 2, 340)
      }
      tex.update()
      return
    }
    ctx.fillText(card.heading, 52, 44)
    ctx.fillStyle = COLOURS.text
    ctx.font = '700 46px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif'
    const lines = wrap(ctx, card.question, W - 104)
    lines.forEach((line, i) => ctx.fillText(line, 52, 112 + i * 58))
    const letters = ['A', 'B', 'C', 'D']
    const top = 112 + lines.length * 58 + 34
    const boxW = (W - 104 - 28) / 2
    const boxH = (H - 40 - top - 20) / 2
    card.answers.forEach((answer, i) => {
      const x = 52 + (i % 2) * (boxW + 28)
      const y = top + Math.floor(i / 2) * (boxH + 20)
      const right = card.correct === letters[i]
      const dim = !!card.correct && !right
      ctx.fillStyle = right ? 'rgba(61, 255, 168, 0.28)' : 'rgba(244, 247, 255, 0.08)'
      ctx.fillRect(x, y, boxW, boxH)
      ctx.strokeStyle = right ? '#3DFFA8' : COLOURS.structureLight
      ctx.lineWidth = right ? 6 : 3
      ctx.strokeRect(x, y, boxW, boxH)
      ctx.globalAlpha = dim ? 0.45 : 1
      ctx.fillStyle = COLOURS.gold
      ctx.font = '800 44px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
      ctx.textBaseline = 'middle'
      ctx.fillText(letters[i]!, x + 22, y + boxH / 2 + 2)
      ctx.fillStyle = COLOURS.text
      ctx.font = '600 38px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif'
      ctx.fillText(answer, x + 70, y + boxH / 2 + 2)
      if (right) {
        ctx.fillStyle = '#3DFFA8'
        ctx.font = '800 44px "Atkinson Hyperlegible Next Variable", system-ui, sans-serif'
        ctx.textAlign = 'right'
        ctx.fillText('\u2713', x + boxW - 20, y + boxH / 2 + 2) // a tick, not colour alone
        ctx.textAlign = 'left'
      }
      ctx.globalAlpha = 1
      ctx.textBaseline = 'top'
    })
    tex.update()
  }

  private dress(): void {
    const scene = this.scene
    const people = [...Object.values(this.contestants), this.host].flatMap((c) => c.meshes.filter((m) => m.getTotalVertices() > 0))
    const named = (prefix: string) => scene.meshes.filter((m) => m.name.startsWith(prefix))
    const podiums = [...named('podium_drum_'), ...named('podium_trim_'), ...named('podium_top_')]
    this.look = dressStudio(scene, this.camera, {
      floor: this.floor!.mesh, floorMaterial: this.floor!.material, key: scene.getLightByName('key') as DirectionalLight,
      casters: [...people, ...named('podium_drum_')],
      receivers: [this.floor!.mesh, ...named('podium_top_')],
      reflected: [...people, ...podiums, ...named('main_screen'), ...named('halo_arch')],
    })
  }

  private silhouetteState: { clear: Color4, autoClear: boolean, materials: Map<AbstractMesh, Material | null>, hidden: AbstractMesh[] } | null = null

  /** For review pictures (the skill's silhouette check): the cast flat black, the podiums light grey, everything
   * else hidden on a white ground, no post-processing; `false` puts the studio back. */
  silhouette(on: boolean): void {
    const scene = this.scene
    if (on && !this.silhouetteState) {
      const flat = (name: string, hex: string) => {
        const m = new StandardMaterial(name, scene)
        m.disableLighting = true
        m.emissiveColor = Color3.FromHexString(hex)
        return m
      }
      const black = flat('silhouette_black', '#000000')
      const grey = flat('silhouette_grey', '#BDBDBD')
      const people = new Set([...Object.values(this.contestants), this.host].flatMap((c) => c.meshes))
      const state = { clear: scene.clearColor.clone(), autoClear: scene.autoClear, materials: new Map<AbstractMesh, Material | null>(), hidden: [] as AbstractMesh[] }
      for (const mesh of scene.meshes) {
        if (people.has(mesh)) {
          state.materials.set(mesh, mesh.material)
          mesh.material = black
        } else if (mesh.name.startsWith('podium_drum_') || mesh.name.startsWith('podium_top_')) {
          state.materials.set(mesh, mesh.material)
          mesh.material = grey
        } else if (mesh.isVisible) {
          mesh.isVisible = false
          state.hidden.push(mesh)
        }
      }
      scene.clearColor = new Color4(1, 1, 1, 1)
      scene.autoClear = true // the studio does not clear (the stage fills the frame); hidden pieces would linger
      scene.postProcessRenderPipelineManager.detachCamerasFromRenderPipeline('show', this.camera)
      this.silhouetteState = state
    } else if (!on && this.silhouetteState) {
      const state = this.silhouetteState
      for (const [mesh, material] of state.materials) mesh.material = material
      for (const mesh of state.hidden) mesh.isVisible = true
      scene.clearColor = state.clear
      scene.autoClear = state.autoClear
      if (this.look) scene.postProcessRenderPipelineManager.attachCamerasToRenderPipeline('show', this.camera)
      this.silhouetteState = null
    }
  }

  /** The fixed cameras. All stay on the audience side of the line through the host and the contestants
   * (180-degree rule) and differ clearly in size (no jump cut between them). */
  private planShots(): void {
    // wide: behind and above the player's podium at the front edge of the stage, the whole set in frame
    this.shots.set('wide', { eye: new Vector3(0, 2.4, -7.6), target: new Vector3(0, 1.55, 1.0), fov: 0.8 })
    // host: a medium shot of the host at her mark
    const hostHead = this.host.headPosition()
    const hostTarget = hostHead.subtract(new Vector3(0, 0.3, 0))
    this.shots.set('host', { eye: hostTarget.add(this.host.forward.scale(3.2)).add(new Vector3(0, 0.15, 0)), target: hostTarget, fov: 0.42 })
    // question: chest-up on each contestant, 2.5 m away, a little above the eyes, from the stage-centre side of their
    // facing (a three-quarter view of the face). The angle opens from 20 degrees until no part of the halo arch (its
    // posts above all) is in frame at the widest screen shape the page allows (21:9); the post then passes out of the
    // frame on the far side and the dark back of the stage is behind the contestant.
    for (const id of this.cast) {
      const c = this.contestants[id]!
      const head = c.headPosition()
      const f = c.forward
      const towardCentre = new Vector3(-f.z, 0, f.x)
      if (towardCentre.x * head.x > 0) towardCentre.scaleInPlace(-1)
      const target = head.add(new Vector3(0, -0.12, 0))
      const at = (deg: number) => target.add(f.scale(2.5 * Math.cos(deg * DEG)).add(towardCentre.scale(2.5 * Math.sin(deg * DEG))))
        .add(new Vector3(0, 0.14, 0))
      const angles = [...Array.from({ length: 26 }, (_, i) => 20 + i * 2), ...Array.from({ length: 16 }, (_, i) => -4 - i * 2)]
      const angle = angles.find((a) => !this.inFrame(this.archPath, at(a), target, 0.36, 21 / 9, 0.2)) ?? 20
      this.shots.set(`question:${id}`, { eye: at(angle), target, fov: 0.36 })
    }
    this.shots.set('question', this.shots.get(`question:${this.cast[0]}`)!) // the first contestant's, by its old name
  }

  /** Whether any of `points` (grown by `margin` metres) would show in a shot from `eye` towards `target` with the
   * vertical field of view `fov` on a canvas of the shape `aspect` (Babylon's left-handed, y-up camera). */
  private inFrame(points: Vector3[], eye: Vector3, target: Vector3, fov: number, aspect: number, margin: number): boolean {
    const forward = target.subtract(eye).normalize()
    const right = Vector3.Cross(Vector3.Up(), forward).normalize()
    const up = Vector3.Cross(forward, right)
    const t = Math.tan(fov / 2)
    const samples: Vector3[] = []
    for (let i = 0; i + 1 < points.length; i++) {
      for (let k = 0; k < 8; k++) samples.push(Vector3.Lerp(points[i]!, points[i + 1]!, k / 8))
    }
    return samples.some((p) => {
      const d = p.subtract(eye)
      const z = Vector3.Dot(d, forward)
      if (z <= 0.1) return false
      const x = Math.abs(Vector3.Dot(d, right)) - margin
      const y = Math.abs(Vector3.Dot(d, up)) - margin
      return x < z * t * aspect && y < z * t
    })
  }

  /** A clean editorial cut to a fixed shot (no camera move). */
  setShot(shot: Shot | 'question'): void {
    const s = this.shots.get(shot)
    if (!s) return
    this.shot = shot === 'question' ? `question:${this.cast[0]}` : shot
    this.camera.position.copyFrom(s.eye)
    this.camera.fov = s.fov
    this.camera.layerMask = this.shot === 'wide' ? 0x0FFFFFFF | WIDE_ONLY : 0x0FFFFFFF // the dressing: wide shot only
    this.camera.setTarget(s.target)
  }

  /** Where each podium display (each contestant's and the player's console, by id; the player is `player`) shows
   * in the current shot, in CSS pixels from the canvas's top left, so the page can keep its panels off them. */
  displayRects(): Record<string, { left: number, top: number, right: number, bottom: number }> {
    const width = this.engine.getRenderWidth()
    const height = this.engine.getRenderHeight()
    const css = (this.engine.getRenderingCanvas()?.clientWidth || width) / width
    const transform = this.camera.getViewMatrix(true).multiply(this.camera.getProjectionMatrix(true))
    const viewport = this.camera.viewport.toGlobal(width, height)
    const out: Record<string, { left: number, top: number, right: number, bottom: number }> = {}
    for (const id of this.podiums.keys()) {
      const mesh = this.scene.getMeshByName(id === 'player' ? 'player_console' : `podium_display_${id}`)
      if (!mesh) continue
      mesh.computeWorldMatrix(true)
      const points = mesh.getBoundingInfo().boundingBox.vectorsWorld
        .map((v) => Vector3.Project(v, Matrix.IdentityReadOnly, transform, viewport))
      const xs = points.map((p) => p.x * css)
      const ys = points.map((p) => p.y * css)
      out[id] = { left: Math.min(...xs), top: Math.min(...ys), right: Math.max(...xs), bottom: Math.max(...ys) }
    }
    return out
  }

  /** How tall a contestant's head (chin to crown) is in the current shot, in pixels of the canvas. */
  headPixels(id = this.shot.startsWith('question:') ? this.shot.slice(9) : this.cast[0]!): number {
    const who = this.contestants[id] ?? this.contestant
    const head = who.headPosition()
    const m = who.sheet?.measure as { head_m?: number } | undefined
    const size = m?.head_m ?? 0.26
    const distance = Vector3.Distance(this.camera.position, head.add(new Vector3(0, 0.06, 0)))
    const viewHeight = 2 * distance * Math.tan(this.camera.fov / 2)
    return Math.round((size / viewHeight) * this.engine.getRenderHeight())
  }

  stats() {
    const engine = this.engine as Engine & { _drawCalls?: { current: number } }
    let triangles = 0
    for (const mesh of this.scene.getActiveMeshes().data) triangles += (mesh.getTotalIndices?.() ?? 0) / 3
    let textureBytes = 0
    for (const t of this.scene.textures) {
      const size = t.getSize()
      textureBytes += size.width * size.height * 4
    }
    const gaps = this.rendered.slice(1).map((t, i) => t - this.rendered[i]!).sort((a, b) => a - b)
    return {
      fps: this.rendered.length,
      frameMs: Math.round(this.instrumentation.frameTimeCounter.lastSecAverage * 100) / 100,
      // the time between drawn frames over the last second: the 95th percentile is the rule's number (under 20 ms)
      frameGapP95Ms: gaps.length ? Math.round(gaps[Math.min(gaps.length - 1, Math.floor(gaps.length * 0.95))]! * 10) / 10 : -1,
      drawCalls: engine._drawCalls?.current ?? -1,
      activeMeshes: this.scene.getActiveMeshes().length,
      triangles: Math.round(triangles),
      textures: this.scene.textures.map((t) => `${t.name || 'unnamed'} ${t.getSize().width}x${t.getSize().height}`),
      textureMB: Math.round(textureBytes / 1048576 * 10) / 10,
      shot: this.shot,
      look: this.look !== null, // shadows, reflecting floor, bloom, rig and audience
      headPixels: this.headPixels(),
      canvas: { width: this.engine.getRenderWidth(), height: this.engine.getRenderHeight() },
    }
  }

  dispose(): void {
    this.engine.stopRenderLoop()
    this.scene.dispose()
    this.engine.dispose()
  }
}

/** A podium's facing: towards the audience, turned a little towards the stage centre. */
function towardsCentre(podium: Vector3): Vector3 {
  return new Vector3(Math.abs(podium.x) < 0.1 ? 0 : -Math.sign(podium.x) * 0.35, 0, -1).normalize()
}

function markPath(ctx: CanvasRenderingContext2D, mark: Mark, x: number, y: number, r: number): void {
  ctx.beginPath()
  if (mark === 'triangle') {
    ctx.moveTo(x - r, y + r * 0.85); ctx.lineTo(x, y - r * 0.95); ctx.lineTo(x + r, y + r * 0.85)
  } else if (mark === 'square') {
    ctx.rect(x - r * 0.8, y - r * 0.8, r * 1.6, r * 1.6)
  } else if (mark === 'diamond') {
    ctx.moveTo(x, y - r); ctx.lineTo(x + r, y); ctx.lineTo(x, y + r); ctx.lineTo(x - r, y)
  } else {
    for (let i = 0; i < 10; i++) {
      const a = -Math.PI / 2 + (i * Math.PI) / 5
      const rr = i % 2 ? r * 0.45 : r
      ctx.lineTo(x + Math.cos(a) * rr, y + Math.sin(a) * rr)
    }
  }
  ctx.closePath()
}

function fit(ctx: CanvasRenderingContext2D, text: string, width: number): string {
  let out = text
  while (out.length > 3 && ctx.measureText(out).width > width) out = `${out.slice(0, -2)}…`
  return out
}

/** A thin light ring lying on the floor plane: a tube round a circle (a torus would spend as many segments round
 * its thickness as round its length, tens of thousands of triangles for a big ring). */
function ring(name: string, radius: number, thickness: number, segments: number, scene: Scene): Mesh {
  // the path runs one segment past its start, so the tube's two ends overlap: an open tube's end sections are turned
  // differently round the path and showed a notch where they met (a rounder section hides the overlap)
  const path: Vector3[] = []
  for (let i = 0; i <= segments + 1; i++) {
    const a = (2 * Math.PI * i) / segments
    path.push(new Vector3(Math.cos(a) * radius, 0, Math.sin(a) * radius))
  }
  return CreateTube(name, { path, radius: thickness, tessellation: 10 }, scene)
}

function wrap(ctx: CanvasRenderingContext2D, text: string, width: number): string[] {
  const words = text.split(' ')
  const lines: string[] = []
  let line = ''
  for (const word of words) {
    const next = line ? `${line} ${word}` : word
    if (ctx.measureText(next).width > width && line) {
      lines.push(line)
      line = word
    } else {
      line = next
    }
  }
  if (line) lines.push(line)
  return lines
}
