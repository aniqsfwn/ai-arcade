// The Study (7 x 6 m, 3.4 m ceiling), east of the library through the door in the library's east wall.
// The master's private room. It reads as a different room from the library inside the same palette: dark panelling
// to above the door instead of red paper, a deep green frieze and carpet, a wall of uniform account ledgers instead
// of mixed leather, a lower ceiling, no fire and no chandelier. It is lit by cool moonlight from its one window and
// by one warm oil lamp on the writing desk, which faces the door: the lamp's pool on the desk is where the eye goes
// first. Coordinates as in the library (x east, z north, y up; the library's centre is the origin).
import type { Scene } from '@babylonjs/core/scene'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreatePlane } from '@babylonjs/core/Meshes/Builders/planeBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreateSphere } from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import { CreateLathe } from '@babylonjs/core/Meshes/Builders/latheBuilder'
import { Vector3, Vector4, Matrix, Quaternion } from '@babylonjs/core/Maths/math.vector'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import type { Material } from '@babylonjs/core/Materials/material'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { PointLight } from '@babylonjs/core/Lights/pointLight'
import { SpotLight } from '@babylonjs/core/Lights/spotLight'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { CreateTube } from '@babylonjs/core/Meshes/Builders/tubeBuilder'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import { RenderTargetTexture } from '@babylonjs/core/Materials/Textures/renderTargetTexture'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import '@babylonjs/core/Meshes/thinInstanceMesh'
import { plain, surface } from '../materials'
import { seeded } from '../random'
import type { QUALITY } from '../settings'
import { WALL, box, collider, blocker, mergeStatics, model, tagZones, wall, type Inspectable } from './parts'

type Quality = (typeof QUALITY)[keyof typeof QUALITY]

export const STUDY = { x0: 4.7, x1: 11.7, z0: -4, z1: 2, height: 3.4 }
/** The door from the library, in the shared wall (the library builds the leaf). */
const DOOR = { z0: -2.05, z1: -0.95, height: 2.3 }
/** The study's door to the main hall, in its north wall between the hunting print and the commode (built with the
 * library's doors, library.ts; its opening and the study's face of it here). */
export const STUDY_HALL_DOOR = { id: 'door_main_hall__study', x0: 8.35, x1: 9.3, height: 2.3 }
// The window sits west of the desk so its moonlight falls across the carpet in front of the desk, seen from the door.
const WINDOW = { x: 7.75, width: 1.15, sill: 0.85, top: 2.9 }
/** Panelling to just above the door head, the frieze above it; the dado rail splits it into a low and a tall row. */
const DADO = 2.42
const RAIL = { bottom: 0.95, top: 1.02 }
/**
 * The panelling texture is a grid of 7 x 6 square raised panels. Mapped in metres along the wall, each texture panel
 * is 70 cm wide; the low row (skirting to dado rail) and the tall row (dado rail to cornice) each take one texture row.
 * (Mapped per box, as before, every piece of wall showed the whole grid: small squares, read as tile.)
 */
const PANEL = { width: 0.7, across: 7, rows: 6 }
/** The writing desk: its centre on the floor; the visitor's side faces the door (west), the master's side east. */
const DESK = { x: 9.15, z: -1.35, width: 1.62, depth: 0.86, height: 0.78 }

export interface StudyParts {
  colliders: AbstractMesh[]
  searchables: Record<string, AbstractMesh[]>
  /** The desk's centre drawer: slides east, out towards the master's chair. */
  drawer: { node: TransformNode; contents: TransformNode; axis: Vector3; travel: number; meshes: AbstractMesh[] }
  inspectables: Inspectable[]
  /** The oil lamp's soft glow round the room (no shadows), and its pool of light on the desk under the shade. */
  lamp: PointLight
  pool: SpotLight
  poolShadows: ShadowGenerator | null
  moon: DirectionalLight
  fill: HemisphericLight
  shadows: ShadowGenerator | null
  /** Where the bracket clock ticks. */
  clock: Vector3
  /** Where the body lies when the murder happened here, and what it must keep clear of. */
  body: { place: { x: number; z: number; yaw: number }; keepClear: AbstractMesh[] }
}

/** A thin lining on a wall face: the band from `bottom` to `top`, along [from, to], minus the openings. */
function lining(scene: Scene, name: string, axis: 'x' | 'z', fixed: number, from: number, to: number, bottom: number,
                top: number, openings: { a: number; b: number; bottom: number; top: number }[], material: Material,
                thickness = 0.03) {
  const piece = (a: number, b: number, y0: number, y1: number) => {
    if (b - a < 0.01 || y1 - y0 < 0.01) return
    const size: [number, number, number] = axis === 'x' ? [b - a, y1 - y0, thickness] : [thickness, y1 - y0, b - a]
    const c = (a + b) / 2
    box(scene, name, size, axis === 'x' ? [c, (y0 + y1) / 2, fixed] : [fixed, (y0 + y1) / 2, c], material, false)
  }
  let cursor = from
  for (const o of [...openings].sort((p, q) => p.a - q.a)) {
    if (o.top <= bottom || o.bottom >= top) continue
    piece(cursor, o.a, bottom, top)
    piece(o.a, o.b, bottom, Math.min(top, o.bottom))
    piece(o.a, o.b, Math.max(bottom, o.top), top)
    cursor = o.b
  }
  piece(cursor, to, bottom, top)
}

/**
 * Panelling on a wall face, like `lining`, with the texture laid out in metres: `u` runs along the wall so panels
 * keep their width across doors and windows, and the band from `bottom` to `top` is one row of the texture's panels.
 */
function panels(scene: Scene, axis: 'x' | 'z', fixed: number, from: number, to: number, bottom: number, top: number,
                openings: { a: number; b: number; bottom: number; top: number }[], material: Material) {
  const u = (at: number) => at / (PANEL.width * PANEL.across)
  const v = (y: number) => ((y - bottom) / (top - bottom)) / PANEL.rows
  const piece = (a: number, b: number, y0: number, y1: number) => {
    if (b - a < 0.01 || y1 - y0 < 0.01) return
    const face = new Vector4(u(a), v(y0), u(b), v(y1))
    const edge = new Vector4(0, 0, 0.01, 0.01)
    const size = axis === 'x' ? { width: b - a, height: y1 - y0, depth: 0.03 } : { width: 0.03, height: y1 - y0, depth: b - a }
    const mesh = CreateBox('study-panel', { ...size, faceUV: [face, face, face, face, edge, edge] }, scene)
    const c = (a + b) / 2
    mesh.position.set(axis === 'x' ? c : fixed, (y0 + y1) / 2, axis === 'x' ? fixed : c)
    mesh.material = material
    mesh.checkCollisions = false
    mesh.isPickable = false
    mesh.receiveShadows = true
    mesh.metadata = { static: true }
  }
  let cursor = from
  for (const o of [...openings].sort((p, q) => p.a - q.a)) {
    if (o.top <= bottom || o.bottom >= top) continue
    piece(cursor, o.a, bottom, top)
    piece(o.a, o.b, bottom, Math.min(top, o.bottom))
    piece(o.a, o.b, Math.max(bottom, o.top), top)
    cursor = o.b
  }
  piece(cursor, to, bottom, top)
}

/** A lathe-turned part from a profile of [radius, height] pairs (metres), at `at`. */
function turned(scene: Scene, name: string, profile: number[][], at: Vector3, material: Material, tessellation = 20,
                sideOrientation = Mesh.DEFAULTSIDE): Mesh {
  const mesh = CreateLathe(name, { shape: profile.map(([r, y]) => new Vector3(r!, y!, 0)), tessellation, sideOrientation }, scene)
  mesh.position.copyFrom(at)
  mesh.material = material
  mesh.isPickable = false
  mesh.receiveShadows = true
  return mesh
}

function huntingPrint(scene: Scene): DynamicTexture {
  // A faded sporting print: riders and hounds across a grey-green field under a pale sky, browned with age.
  const texture = new DynamicTexture('hunting-print', { width: 512, height: 384 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  const sky = g.createLinearGradient(0, 0, 0, 230)
  sky.addColorStop(0, '#7d7663')
  sky.addColorStop(1, '#948b71')
  g.fillStyle = sky
  g.fillRect(0, 0, 512, 384)
  g.fillStyle = '#57584a'
  g.beginPath()
  g.moveTo(0, 230)
  g.bezierCurveTo(140, 200, 300, 250, 512, 215)
  g.lineTo(512, 384)
  g.lineTo(0, 384)
  g.fill()
  g.fillStyle = '#47483c'
  g.fillRect(0, 300, 512, 84)
  for (const [x, y, s] of [[60, 205, 1.1], [100, 212, 0.9], [420, 196, 1.3], [455, 203, 1]] as const) {
    g.fillStyle = '#4a4a38' // a stand of trees
    g.beginPath()
    g.ellipse(x, y - 30 * s, 26 * s, 38 * s, 0, 0, Math.PI * 2)
    g.fill()
  }
  const rider = (x: number, y: number, coat: string) => {
    g.fillStyle = '#3b2b20'
    g.beginPath()
    g.ellipse(x, y, 34, 13, 0, 0, Math.PI * 2) // horse
    g.fill()
    g.fillRect(x + 22, y - 22, 10, 22)
    g.fillRect(x - 28, y + 6, 6, 28)
    g.fillRect(x - 10, y + 6, 6, 26)
    g.fillRect(x + 12, y + 6, 6, 28)
    g.fillRect(x + 26, y + 4, 6, 26)
    g.fillStyle = coat
    g.fillRect(x - 6, y - 30, 12, 20) // rider
    g.fillStyle = '#1f1c18'
    g.fillRect(x - 6, y - 40, 12, 9)
  }
  rider(210, 268, '#5e3127')
  rider(300, 262, '#5e3127')
  rider(380, 275, '#2c2a26')
  g.fillStyle = '#a99d82'
  for (let i = 0; i < 9; i++) g.fillRect(120 + i * 19, 300 + (i % 3) * 5, 14, 6) // hounds
  // Foxing and a browned, darkened varnish.
  g.fillStyle = 'rgba(95, 68, 28, 0.34)'
  g.fillRect(0, 0, 512, 384)
  const rand = seeded(11)
  for (let i = 0; i < 40; i++) {
    g.fillStyle = `rgba(110, 80, 40, ${0.05 + rand() * 0.12})`
    g.beginPath()
    g.arc(rand() * 512, rand() * 384, 2 + rand() * 6, 0, Math.PI * 2)
    g.fill()
  }
  texture.update()
  return texture
}

function ledgerPages(scene: Scene): DynamicTexture {
  // An open account book: ruled columns of dates, names and sums in faded ink, the right page half filled.
  const texture = new DynamicTexture('ledger-pages', { width: 512, height: 256 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  g.fillStyle = '#c2b28e' // cream, at about three quarters of white
  g.fillRect(0, 0, 512, 256)
  g.fillStyle = 'rgba(90, 70, 40, 0.25)'
  g.fillRect(252, 0, 8, 256) // the gutter
  const rand = seeded(5)
  for (const left of [14, 270]) {
    g.strokeStyle = 'rgba(120, 50, 40, 0.35)'
    g.lineWidth = 1.1
    for (const x of [left + 40, left + 168, left + 200]) {
      g.beginPath()
      g.moveTo(x, 12)
      g.lineTo(x, 244)
      g.stroke()
    }
    g.strokeStyle = 'rgba(70, 85, 105, 0.2)'
    for (let y = 20; y < 246; y += 11) {
      g.beginPath()
      g.moveTo(left, y)
      g.lineTo(left + 228, y)
      g.stroke()
    }
    g.fillStyle = 'rgba(58, 40, 26, 0.62)' // brown-black, faded iron-gall ink
    g.filter = 'blur(0.5px)'
    const rows = left > 200 ? 11 : 20
    for (let r = 0; r < rows; r++) {
      const y = 28 + r * 11
      g.fillRect(left + 4, y - 4, 10 + rand() * 18, 2) // a date
      g.fillRect(left + 46, y - 4, 40 + rand() * 70, 2) // a name
      g.fillRect(left + 176, y - 4, 10 + rand() * 12, 2) // pounds
      g.fillRect(left + 206, y - 4, 8 + rand() * 10, 2) // shillings
    }
    g.filter = 'none'
  }
  texture.update()
  return texture
}

/**
 * Blotting paper: the faces of one sheet side by side, 1024 x 512. Left: the face that lay on the letters, the ink
 * picked up mirror-wise, broken and soft. Right: the back, where the strongest strokes soaked through and read the
 * right way round when held to the light.
 */
function blottingTexture(scene: Scene): DynamicTexture {
  const texture = new DynamicTexture('blotting-paper', { width: 1024, height: 512 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  g.fillStyle = '#c4aea8' // a faded rose blotting paper, not white
  g.fillRect(0, 0, 1024, 512)
  const rand = seeded(23)
  for (let i = 0; i < 2600; i++) { // the fibres
    g.fillStyle = `rgba(${rand() < 0.5 ? '255,255,255' : '120,90,90'}, ${0.04 + rand() * 0.06})`
    g.fillRect(rand() * 1024, rand() * 512, 1 + rand() * 3, 1)
  }
  const lines = ['the accounts are to be settled', 'tonight, every one of them,', 'and I will not be put off', 'again. If the sum is not', 'paid in full the bank shall hear']
  const write = (x0: number, alpha: number, mirrored: boolean, blur: number) => {
    g.save()
    g.translate(x0 + 256, 0)
    if (mirrored) g.scale(-1, 1)
    g.filter = `blur(${blur}px)`
    g.font = 'italic 30px Georgia, serif'
    lines.forEach((line, i) => {
      const y = 110 + i * 62 + (rand() - 0.5) * 6
      const x = -220 + (rand() - 0.5) * 10
      // Ink soaked into the fibres: a wide faint spread under a softer stroke, then gaps rubbed out of it.
      g.filter = `blur(${blur * 3}px)`
      g.fillStyle = `rgba(52, 38, 30, ${alpha * 0.4})`
      g.fillText(line, x, y)
      g.filter = `blur(${blur}px)`
      g.fillStyle = `rgba(52, 38, 30, ${alpha})`
      g.fillText(line, x, y)
    })
    g.restore()
    g.save()
    for (let i = 0; i < 180; i++) {
      g.fillStyle = 'rgba(196, 174, 168, 0.7)'
      g.fillRect(x0 + rand() * 512, 80 + rand() * 320, 6 + rand() * 30, 4 + rand() * 6)
    }
    g.restore()
  }
  write(0, 0.5, true, 1.6)
  write(512, 0.22, false, 2.2)
  // A few round blots where the pen rested.
  for (let i = 0; i < 6; i++) {
    g.fillStyle = 'rgba(52, 38, 30, 0.35)'
    g.filter = 'blur(2px)'
    g.beginPath()
    g.arc(40 + rand() * 430, 60 + rand() * 400, 3 + rand() * 7, 0, Math.PI * 2)
    g.fill()
  }
  texture.update()
  return texture
}

export async function buildStudy(scene: Scene, quality: Quality, sky: StandardMaterial, onProgress: (k: number) => void): Promise<StudyParts> {
  const before = new Set(scene.meshes)
  const rand = seeded(77)
  const { x0, x1, z0, z1, height } = STUDY
  const cx = (x0 + x1) / 2
  const cz = (z0 + z1) / 2

  // Materials: the same texture sets as the library, tinted cooler and greener (tints are linear multipliers of each
  // texture's own colour, worked out from its average).
  const floorWood = surface(scene, 'diagonal_parquet', { tile: [3.2, 2.8], tint: new Color3(0.22, 0.42, 1.0), fixedRoughness: 0.55, bump: 0.6 })
  const panelling = surface(scene, 'dark_paneled_wood', { tile: [1, 1], tint: new Color3(1.2, 1.14, 1.08) })
  const frieze = surface(scene, 'decrepit_wallpaper', { tile: [3, 0.5], tint: new Color3(0.3, 0.55, 0.48), bump: 0.5 })
  const plaster = surface(scene, 'white_plaster_02', { tile: [2.5, 2.5], tint: new Color3(0.68, 0.68, 0.66) })
  const carpet = surface(scene, 'dirty_carpet', { tile: [1, 1], tint: new Color3(0.55, 1.05, 1.25) })
  const curtain = surface(scene, 'floral_jacquard', { tile: [1, 3], tint: new Color3(0.12, 0.22, 0.17) })
  // Plain polished mahogany: the panelling texture at furniture scale tiled into a grid of little squares.
  const mahogany = plain(scene, 'study-mahogany', new Color3(0.085, 0.03, 0.018), 0.4)
  const leather = surface(scene, 'fabric_leather_02', { tile: [1, 1], tint: new Color3(0.12, 0.62, 2.4), roughness: 0.9 })
  const oak = plain(scene, 'study-oak', new Color3(0.11, 0.075, 0.05), 0.62)
  const trim = plain(scene, 'study-trim', new Color3(0.09, 0.06, 0.04), 0.55)
  const brass = plain(scene, 'study-brass', new Color3(0.88, 0.68, 0.34), 0.32, 0.8) // the butler's buttons' brass
  const windowWood = plain(scene, 'study-window-wood', new Color3(0.045, 0.03, 0.02), 0.6) // stained, not painted
  const silver = plain(scene, 'study-silver', new Color3(0.72, 0.71, 0.69), 0.28, 1)
  const ink = plain(scene, 'study-ink', new Color3(0.02, 0.02, 0.025), 0.3)
  const cream = plain(scene, 'study-paper', new Color3(0.72, 0.66, 0.54), 0.85)
  const glass = plain(scene, 'study-glass', new Color3(0.09, 0.1, 0.12), 0.05)
  glass.alpha = 0.3
  const brandy = plain(scene, 'study-brandy', new Color3(0.32, 0.12, 0.03), 0.1)
  brandy.alpha = 0.75
  const colliders: AbstractMesh[] = []
  onProgress(0.1)

  // Floor (it starts under the doorway), ceiling, walls. The west wall is the library's.
  colliders.push(box(scene, 'study-floor', [x1 - 4.5, 0.1, z1 - z0], [(4.5 + x1) / 2, -0.05, cz], floorWood))
  box(scene, 'study-ceiling', [x1 - 4.5, 0.1, z1 - z0], [(4.5 + x1) / 2, height + 0.05, cz], plaster, false)
  const opening = { a: WINDOW.x - WINDOW.width / 2, b: WINDOW.x + WINDOW.width / 2, bottom: WINDOW.sill, top: WINDOW.top }
  colliders.push(...wall(scene, 'study-south', 'x', z0 - WALL / 2, x0, x1 + WALL, [opening], frieze, height))
  const hallDoor = { a: STUDY_HALL_DOOR.x0, b: STUDY_HALL_DOOR.x1, bottom: 0, top: STUDY_HALL_DOOR.height }
  colliders.push(...wall(scene, 'study-north', 'x', z1 + WALL / 2, x0, x1 + WALL, [hallDoor], frieze, height))
  colliders.push(...wall(scene, 'study-east', 'z', x1 + WALL / 2, z0, z1, [], frieze, height))
  const door = { a: DOOR.z0, b: DOOR.z1, bottom: 0, top: DOOR.height }
  const win = { ...opening }
  // Panelling to above the door head, a rail, the green frieze, a cornice and a skirting.
  for (const [axis, fixed, gaps] of [['z', x0 + 0.015, [door]], ['x', z1 - 0.015, [hallDoor]], ['x', z0 + 0.015, [win]], ['z', x1 - 0.015, []]] as const) {
    const from = axis === 'x' ? x0 : z0
    const to = axis === 'x' ? x1 : z1
    panels(scene, axis, fixed, from, to, 0.16, RAIL.bottom, [...gaps], panelling)
    panels(scene, axis, fixed, from, to, RAIL.top, DADO, [...gaps], panelling)
    lining(scene, 'study-dado-rail', axis, axis === 'x' ? (fixed < cz ? z0 + 0.03 : z1 - 0.03) : (fixed < cx ? x0 + 0.03 : x1 - 0.03),
      from, to, RAIL.bottom - 0.01, RAIL.top + 0.01, [...gaps], trim, 0.06)
  }
  for (const [axis, fixed, from, to, gaps] of [
    ['z', x0 + 0.03, z0, z1, [door]], ['x', z1 - 0.03, x0, x1, [hallDoor]], ['x', z0 + 0.03, x0, x1, [win]], ['z', x1 - 0.03, z0, z1, []],
  ] as const) {
    // The frieze is a lining too: the west wall is the library's, papered red on this side as well.
    const face = axis === 'z' ? (fixed < cx ? x0 + 0.01 : x1 - 0.01) : (fixed < cz ? z0 + 0.01 : z1 - 0.01)
    lining(scene, 'study-frieze', axis, face, from, to, DADO, height, [...gaps], frieze, 0.02)
    lining(scene, 'study-rail', axis, fixed, from, to, DADO - 0.03, DADO + 0.04, [...gaps], trim, 0.06)
    lining(scene, 'study-skirting', axis, fixed, from, to, 0, 0.16, [...gaps], trim, 0.05)
    lining(scene, 'study-cornice', axis, fixed, from, to, height - 0.14, height, [...gaps], trim, 0.12)
  }
  // The study's face of the doorway: an architrave round the opening.
  for (const z of [DOOR.z0 - 0.05, DOOR.z1 + 0.05]) box(scene, 'study-architrave', [0.05, DOOR.height + 0.1, 0.1], [x0 + 0.03, (DOOR.height + 0.1) / 2, z], trim, false)
  box(scene, 'study-architrave', [0.05, 0.1, DOOR.z1 - DOOR.z0 + 0.2], [x0 + 0.03, DOOR.height + 0.05, (DOOR.z0 + DOOR.z1) / 2], trim, false)
  // And round the door to the hall.
  const hd = STUDY_HALL_DOOR
  for (const x of [hd.x0 - 0.05, hd.x1 + 0.05]) box(scene, 'study-architrave', [0.1, hd.height + 0.1, 0.05], [x, (hd.height + 0.1) / 2, z1 - 0.03], trim, false)
  box(scene, 'study-architrave', [hd.x1 - hd.x0 + 0.2, 0.1, 0.05], [(hd.x0 + hd.x1) / 2, hd.height + 0.05, z1 - 0.03], trim, false)
  onProgress(0.25)

  // The window: frame, glazing bars, glass, the storm outside (the library's lightning sky), heavy green curtains.
  const backdrop = CreatePlane('study-sky', { width: 2.6, height: 3.4 }, scene)
  backdrop.position.set(WINDOW.x, 1.9, z0 - 1.4)
  backdrop.rotation.y = Math.PI
  backdrop.material = sky
  backdrop.isPickable = false
  const pane = CreatePlane('study-glass', { width: WINDOW.width, height: WINDOW.top - WINDOW.sill }, scene)
  pane.position.set(WINDOW.x, (WINDOW.top + WINDOW.sill) / 2, z0 - 0.05)
  pane.material = glass
  pane.isPickable = false
  // A stained sash frame round the opening, glazing bars 2.5 cm wide, and a deep inner sill (stool) on an apron.
  const glassH = WINDOW.top - WINDOW.sill
  for (const dx of [-1, 1]) {
    box(scene, 'study-window-stile', [0.055, glassH, 0.07], [WINDOW.x + dx * (WINDOW.width / 2 - 0.0275), (WINDOW.top + WINDOW.sill) / 2, z0 - 0.05], windowWood, false)
  }
  box(scene, 'study-window-head', [WINDOW.width, 0.06, 0.07], [WINDOW.x, WINDOW.top - 0.03, z0 - 0.05], windowWood, false)
  box(scene, 'study-window-meeting-rail', [WINDOW.width, 0.04, 0.075], [WINDOW.x, (WINDOW.top + WINDOW.sill) / 2 + 0.1, z0 - 0.05], windowWood, false)
  box(scene, 'study-window-bar', [0.025, glassH, 0.045], [WINDOW.x, (WINDOW.top + WINDOW.sill) / 2, z0 - 0.05], windowWood, false)
  for (const y of [WINDOW.sill + glassH * 0.3, WINDOW.sill + glassH * 0.8]) {
    box(scene, 'study-window-bar', [WINDOW.width, 0.025, 0.045], [WINDOW.x, y, z0 - 0.05], windowWood, false)
  }
  box(scene, 'study-sill', [WINDOW.width + 0.24, 0.045, 0.32], [WINDOW.x, WINDOW.sill - 0.022, z0 + 0.08], windowWood, false)
  box(scene, 'study-sill-apron', [WINDOW.width + 0.1, 0.08, 0.025], [WINDOW.x, WINDOW.sill - 0.09, z0 + 0.03], windowWood, false)
  for (const side of [-1, 1]) {
    box(scene, 'study-curtain', [0.38, 3.0, 0.12], [WINDOW.x + side * (WINDOW.width / 2 + 0.22), 1.68, z0 + 0.17], curtain, false)
  }
  box(scene, 'study-pelmet', [WINDOW.width + 1.1, 0.26, 0.2], [WINDOW.x, 3.1, z0 + 0.19], trim, false)
  const windowHit = CreateBox('study-window-hit', { width: WINDOW.width + 0.2, height: WINDOW.top - WINDOW.sill + 0.1, depth: 0.3 }, scene)
  windowHit.position.set(WINDOW.x, (WINDOW.top + WINDOW.sill) / 2, z0 + 0.02)
  windowHit.isVisible = false
  windowHit.isPickable = true

  // The ledger wall: open oak shelving along the east wall, filled with tall account books of one pattern.
  const shelf = { z0: z0 + 0.45, z1: z1 - 0.45, depth: 0.38, top: 3.05, bays: 5 }
  const shelfX = x1 - shelf.depth / 2 - 0.02
  const bay = (shelf.z1 - shelf.z0) / shelf.bays
  for (let i = 0; i <= shelf.bays; i++) {
    box(scene, 'ledger-upright', [shelf.depth, shelf.top, 0.04], [shelfX, shelf.top / 2, shelf.z0 + i * bay], oak, false)
  }
  const rows = [0.12, 0.62, 1.12, 1.62, 2.12, 2.6]
  for (const y of [...rows.map((r) => r - 0.02), shelf.top]) {
    box(scene, 'ledger-shelf', [shelf.depth, 0.035, shelf.z1 - shelf.z0], [shelfX, y, (shelf.z0 + shelf.z1) / 2], oak, false)
  }
  box(scene, 'ledger-plinth', [0.04, 0.12, shelf.z1 - shelf.z0], [x1 - shelf.depth - 0.02, 0.06, (shelf.z0 + shelf.z1) / 2], trim, false)
  blocker(scene, 'ledger-block', shelf.depth + 0.05, shelf.z1 - shelf.z0, new Vector3(shelfX, 0, (shelf.z0 + shelf.z1) / 2))
  const ledger = CreateBox('ledger', { size: 1 }, scene)
  ledger.material = plain(scene, 'ledgers', new Color3(1, 1, 1), 0.78)
  ledger.isPickable = false
  const label = CreateBox('ledger-label', { size: 1 }, scene)
  label.material = plain(scene, 'ledger-labels', new Color3(0.22, 0.19, 0.14), 0.9)
  label.isPickable = false
  // Bindings: black, bottle green and a dull oxblood cloth with leather corners, all desaturated like the library's.
  const cloth = [[0.025, 0.025, 0.028], [0.05, 0.09, 0.06], [0.12, 0.04, 0.035], [0.035, 0.045, 0.06]]
  const matrices: number[] = []
  const colours: number[] = []
  const labels: number[] = []
  const facing = Quaternion.FromEulerAngles(0, -Math.PI / 2, 0)
  rows.forEach((y, row) => {
    for (let b = 0; b < shelf.bays; b++) {
      let z = shelf.z0 + b * bay + 0.035
      const end = shelf.z0 + (b + 1) * bay - 0.03
      // Runs of one series (same colour and height), a gap where volumes were taken out, the odd one leaning.
      while (z < end - 0.05) {
        const series = cloth[Math.floor(rand() * cloth.length)]!
        const h = Math.min(0.44, 0.34 + rand() * 0.08)
        const count = 3 + Math.floor(rand() * 8)
        const labelled = rand() < 0.65 // most series carry a paper label with the years on the spine
        for (let i = 0; i < count && z < end - 0.05; i++) {
          const w = 0.045 + rand() * 0.02
          const centre = new Vector3(x1 - 0.06 - 0.14, y + h / 2, z + w / 2)
          Matrix.Compose(new Vector3(w, h, 0.28), facing, centre).toArray(matrices, matrices.length)
          colours.push(...series, 1)
          if (labelled) {
            const at = centre.add(new Vector3(-0.141, h * 0.18, 0))
            Matrix.Compose(new Vector3(w * 0.72, 0.07, 0.003), facing, at).toArray(labels, labels.length)
          }
          z += w + 0.003
        }
        if (rand() < 0.3 && row !== 3) z += 0.06 + rand() * 0.1
      }
    }
  })
  ledger.thinInstanceSetBuffer('matrix', new Float32Array(matrices), 16)
  ledger.thinInstanceSetBuffer('color', new Float32Array(colours), 4)
  label.thinInstanceSetBuffer('matrix', new Float32Array(labels), 16)
  ledger.thinInstanceRefreshBoundingInfo()
  label.thinInstanceRefreshBoundingInfo()
  ledger.metadata = { zone: 'study' }
  label.metadata = { zone: 'study' }
  onProgress(0.45)

  // The writing desk: a pedestal desk in mahogany with a green leather top, facing the door.
  const d = DESK
  const front = d.x - d.depth / 2 // the visitor's side
  const back = d.x + d.depth / 2 // the master's side, where the drawers open
  box(scene, 'desk-top', [d.depth, 0.045, d.width], [d.x, d.height - 0.022, d.z], mahogany, false)
  box(scene, 'desk-leather', [d.depth - 0.16, 0.004, d.width - 0.2], [d.x, d.height + 0.002, d.z], leather, false)
  for (const side of [-1, 1]) {
    const pz = d.z + side * (d.width / 2 - 0.24)
    box(scene, 'desk-pedestal', [d.depth - 0.06, d.height - 0.1, 0.46], [d.x, (d.height - 0.1) / 2 + 0.05, pz], mahogany, false)
    box(scene, 'desk-plinth', [d.depth - 0.02, 0.06, 0.5], [d.x, 0.03, pz], trim, false)
    box(scene, 'desk-panel', [0.015, d.height - 0.26, 0.36], [front + 0.03 - 0.008, (d.height - 0.1) / 2 + 0.05, pz], mahogany, false)
    for (const [k, y] of [0.19, 0.4, 0.6].entries()) {
      box(scene, 'desk-drawer-front', [0.015, 0.18, 0.4], [back - 0.03 + 0.008, y, pz], mahogany, false)
      box(scene, 'desk-pull', [0.02, 0.014, 0.08], [back - 0.03 + 0.024, y, pz], brass, false)
      if (side === -1 && k === 2) box(scene, 'desk-keyhole', [0.004, 0.024, 0.01], [back - 0.03 + 0.017, y - 0.045, pz], ink, false)
    }
  }
  box(scene, 'desk-modesty', [0.015, 0.42, d.width - 0.92], [front + 0.04, 0.47, d.z], mahogany, false)
  // The centre drawer, between the pedestals; it is not static (it moves), so it is built from plain boxes.
  const drawerNode = new TransformNode('study-desk-drawer', scene)
  drawerNode.position.set(d.x, d.height - 0.115, d.z)
  const drawerMeshes: Mesh[] = []
  const part = (name: string, size: [number, number, number], at: [number, number, number], material: Material, parent: TransformNode) => {
    const mesh = CreateBox(name, { width: size[0], height: size[1], depth: size[2] }, scene)
    mesh.parent = parent
    mesh.position.set(...at)
    mesh.material = material
    mesh.receiveShadows = true
    drawerMeshes.push(mesh)
    return mesh
  }
  const inner = d.width - 0.98 // between the pedestals
  part('drawer-front', [0.018, 0.1, inner - 0.01], [d.depth / 2 - 0.03, 0, 0], mahogany, drawerNode)
  part('drawer-bottom', [d.depth - 0.1, 0.008, inner - 0.04], [0, -0.042, 0], oak, drawerNode)
  for (const s of [-1, 1]) part('drawer-side', [d.depth - 0.1, 0.075, 0.012], [0, -0.005, s * (inner / 2 - 0.026)], oak, drawerNode)
  part('drawer-back', [0.012, 0.075, inner - 0.04], [-(d.depth / 2 - 0.08), -0.005, 0], oak, drawerNode)
  part('drawer-pull', [0.02, 0.014, 0.1], [d.depth / 2 - 0.014, 0, 0], brass, drawerNode)
  const contents = new TransformNode('study-drawer-contents', scene)
  contents.parent = drawerNode
  for (const [z, x] of [[-0.12, 0.05], [-0.09, 0.08]] as const) {
    const pen = part('drawer-pen', [0.16, 0.01, 0.01], [x, -0.032, z], ink, contents)
    pen.rotation.y = 0.1
  }
  part('drawer-wax', [0.1, 0.013, 0.013], [0.12, -0.031, 0.02], plain(scene, 'sealing-wax', new Color3(0.35, 0.03, 0.03), 0.5), contents)
  for (let i = 0; i < 4; i++) {
    const envelope = part('drawer-envelope', [0.2, 0.004, 0.13], [-0.1 + i * 0.006, -0.036 + i * 0.004, 0.07 + i * 0.008], cream, contents)
    envelope.rotation.y = (rand() - 0.5) * 0.2
  }
  const inkwell = CreateCylinder('drawer-inkwell', { diameter: 0.05, height: 0.045, tessellation: 12 }, scene)
  inkwell.parent = contents
  inkwell.position.set(0.18, -0.016, -0.1)
  inkwell.material = ink
  drawerMeshes.push(inkwell)

  // On the desk: the oil lamp at the north end, an open account book, an inkstand, and the blotter.
  const top = d.height + 0.004
  // A Victorian table oil lamp: a turned brass foot and stem, a brass oil font, the burner, a clear glass chimney with
  // a small flame inside, and a dark green cased-glass shade, white inside. The shade sends the light down: one warm
  // pool on the desk (the spot light below), and a little glow above the chimney (a dim point light).
  const lampAt = new Vector3(d.x + 0.02, top, d.z + 0.6)
  const flameY = top + 0.31
  const lampParts: Mesh[] = [
    turned(scene, 'study-lamp-foot', [[0, 0], [0.075, 0], [0.08, 0.008], [0.072, 0.016], [0.045, 0.03], [0.022, 0.045]], lampAt, brass, 24),
    turned(scene, 'study-lamp-stem', [[0.022, 0.045], [0.016, 0.07], [0.024, 0.095], [0.014, 0.12], [0.03, 0.135]], lampAt, brass, 16),
    turned(scene, 'study-lamp-font', [[0.03, 0.135], [0.058, 0.15], [0.066, 0.18], [0.06, 0.215], [0.034, 0.24], [0.026, 0.25]], lampAt, brass, 24),
    turned(scene, 'study-lamp-burner', [[0.026, 0.25], [0.03, 0.255], [0.03, 0.28], [0.034, 0.285], [0.024, 0.29]], lampAt, brass, 16),
    turned(scene, 'study-lamp-chimney', [[0.022, 0.285], [0.03, 0.305], [0.033, 0.33], [0.024, 0.37], [0.017, 0.42], [0.017, 0.49]], lampAt, glass, 16),
  ]
  const thumbwheel = CreateCylinder('study-lamp-wheel', { diameter: 0.022, height: 0.006, tessellation: 12 }, scene)
  thumbwheel.rotation.z = Math.PI / 2
  thumbwheel.position.set(lampAt.x + 0.034, top + 0.27, lampAt.z)
  thumbwheel.material = brass
  thumbwheel.isPickable = false
  const flameGlow = new StandardMaterial('study-lamp-flame', scene)
  flameGlow.disableLighting = true
  flameGlow.emissiveColor = new Color3(1, 0.78, 0.4)
  const flame = CreateSphere('study-lamp-flame-bulb', { diameter: 0.016, segments: 10 }, scene)
  flame.scaling.y = 2.4
  flame.position.set(lampAt.x, flameY, lampAt.z)
  flame.material = flameGlow
  flame.isPickable = false
  // The shade: dark green glass outside (glossy, faintly lit through), opal white inside, lit by the flame.
  const shadeOut = plain(scene, 'study-lamp-shade', new Color3(0.02, 0.07, 0.035), 0.18)
  shadeOut.emissiveColor = new Color3(0.02, 0.06, 0.03)
  const shadeIn = new StandardMaterial('study-lamp-shade-inside', scene)
  shadeIn.disableLighting = true
  shadeIn.emissiveColor = new Color3(0.95, 0.8, 0.56)
  const shadeProfile = [[0.135, 0.24], [0.13, 0.27], [0.115, 0.31], [0.09, 0.345], [0.058, 0.37], [0.048, 0.375]]
  lampParts.push(turned(scene, 'study-lamp-shade', shadeProfile, lampAt, shadeOut, 32))
  lampParts.push(turned(scene, 'study-lamp-shade-inner', shadeProfile.map(([r, y]) => [r! - 0.004, y!]), lampAt, shadeIn, 32, Mesh.BACKSIDE))
  lampParts.push(thumbwheel, flame)

  const book = new TransformNode('study-ledger-open', scene)
  book.position.set(d.x + 0.06, top + 0.012, d.z + 0.12)
  book.rotation.y = -Math.PI / 2 + 0.12 // reads from the master's chair
  const pagesMat = new StandardMaterial('ledger-pages', scene)
  pagesMat.diffuseTexture = ledgerPages(scene)
  pagesMat.diffuseColor = new Color3(0.82, 0.8, 0.76) // the cream is in the drawing; old paper under a lamp, not white
  pagesMat.maxSimultaneousLights = 6
  pagesMat.specularColor = new Color3(0.03, 0.03, 0.03)
  const pages = CreateBox('study-ledger-pages', { width: 0.5, height: 0.02, depth: 0.34,
    faceUV: [new Vector4(0, 0, 0.02, 0.02), new Vector4(0, 0, 0.02, 0.02), new Vector4(0, 0, 0.02, 0.02),
      new Vector4(0, 0, 0.02, 0.02), new Vector4(1, 0, 0, 1), new Vector4(0, 0, 0.02, 0.02)] }, scene)
  pages.parent = book
  pages.material = pagesMat
  const boards = CreateBox('study-ledger-boards', { width: 0.53, height: 0.008, depth: 0.36 }, scene)
  boards.parent = book
  boards.position.y = -0.013
  boards.material = plain(scene, 'ledger-board', new Color3(0.05, 0.09, 0.06), 0.7)

  const inkstand = new TransformNode('study-inkstand', scene)
  inkstand.position.set(d.x - 0.2, top, d.z - 0.12)
  const tray = CreateBox('study-inkstand-tray', { width: 0.12, height: 0.014, depth: 0.28 }, scene)
  tray.parent = inkstand
  tray.position.y = 0.007
  tray.material = brass
  for (const z of [-0.07, 0.07]) {
    const well = CreateCylinder('study-inkwell', { diameter: 0.055, height: 0.05, tessellation: 12 }, scene)
    well.parent = inkstand
    well.position.set(0, 0.039, z)
    well.material = glass
    const cap = CreateCylinder('study-inkwell-cap', { diameter: 0.03, height: 0.014, tessellation: 10 }, scene)
    cap.parent = inkstand
    cap.position.set(0, 0.07, z)
    cap.material = brass
  }
  const pen = CreateCylinder('study-pen', { diameter: 0.009, height: 0.17, tessellation: 8 }, scene)
  pen.rotation.set(Math.PI / 2, 0.5, 0)
  pen.position.set(d.x - 0.08, top + 0.006, d.z - 0.36)
  pen.material = ink

  // The blotter: a pad with leather corners at the master's right hand, and on it a loose sheet (inspectable).
  box(scene, 'study-blotter-pad', [0.36, 0.01, 0.5], [d.x + 0.15, top + 0.005, d.z - 0.42], plain(scene, 'blotter-pad', new Color3(0.26, 0.17, 0.16), 0.9), false)
  const corners = plain(scene, 'blotter-leather', new Color3(0.06, 0.1, 0.07), 0.6)
  for (const sx of [-1, 1]) for (const sz of [-1, 1]) {
    box(scene, 'study-blotter-corner', [0.07, 0.014, 0.07], [d.x + 0.15 + sx * 0.15, top + 0.007, d.z - 0.42 + sz * 0.22], corners, false)
  }
  const sheetRoot = new TransformNode('blotting-paper', scene)
  sheetRoot.position.set(d.x + 0.14, top + 0.012, d.z - 0.42)
  sheetRoot.rotation.set(Math.PI / 2, -Math.PI / 2 + 0.18, 0) // flat, the written face up, read from the chair
  const faceFront = new Vector4(0, 0, 0.5, 1)
  const faceBack = new Vector4(1, 0, 0.5, 1) // the back, flipped so it reads the right way round from behind
  const edge = new Vector4(0.01, 0.01, 0.02, 0.02)
  const sheet = CreateBox('blotting-sheet', { width: 0.3, height: 0.22, depth: 0.0008, faceUV: [faceBack, faceFront, edge, edge, edge, edge] }, scene)
  sheet.parent = sheetRoot
  const blot = new StandardMaterial('blotting-ink', scene)
  blot.diffuseTexture = blottingTexture(scene)
  blot.diffuseColor = new Color3(0.82, 0.78, 0.76)
  blot.maxSimultaneousLights = 6
  blot.specularColor = new Color3(0.02, 0.02, 0.02) // blotting paper is the mattest thing in the house
  sheet.material = blot

  // The master's chair, pushed back a little askew, as if he had just risen: a dark wood desk chair with turned legs and
  // stretchers, a leather seat, and a curved back rail on turned spindles. Its back is towards +z, the seat faces -z.
  const chair = new TransformNode('study-chair', scene)
  chair.position.set(back + 0.62, 0, d.z - 0.78)
  chair.rotation.y = -Math.PI / 2 + 0.35
  const chairWood = plain(scene, 'chair-wood', new Color3(0.05, 0.026, 0.015), 0.45)
  const chairLeather = plain(scene, 'chair-leather', new Color3(0.035, 0.05, 0.03), 0.55)
  const own = (mesh: Mesh) => {
    mesh.parent = chair
    mesh.isPickable = false
    mesh.receiveShadows = true
    return mesh
  }
  const seat = own(CreateCylinder('chair-seat', { diameter: 0.46, height: 0.04, tessellation: 28 }, scene))
  seat.scaling.z = 0.92
  seat.position.y = 0.45
  seat.material = chairWood
  const cushion = own(CreateCylinder('chair-cushion', { diameterTop: 0.38, diameterBottom: 0.42, height: 0.035, tessellation: 28 }, scene))
  cushion.scaling.z = 0.9
  cushion.position.y = 0.485
  cushion.material = chairLeather
  const leg = [[0.018, 0], [0.014, 0.08], [0.02, 0.16], [0.013, 0.26], [0.017, 0.34], [0.016, 0.43]]
  for (const [lx, lz] of [[-0.17, -0.15], [0.17, -0.15], [-0.15, 0.15], [0.15, 0.15]] as const) {
    const part = own(turned(scene, 'chair-leg', leg, new Vector3(lx, 0, lz), chairWood, 10))
    part.rotation.set(lz * 0.35, 0, -lx * 0.35) // splayed a little outwards
  }
  for (const [ax, az, bx, bz] of [[-0.17, -0.15, 0.17, -0.15], [-0.15, 0.15, 0.15, 0.15], [-0.17, -0.15, -0.15, 0.15], [0.17, -0.15, 0.15, 0.15]] as const) {
    const stretcher = own(CreateTube('chair-stretcher', { path: [new Vector3(ax, 0.16, az), new Vector3(bx, 0.16, bz)], radius: 0.008, tessellation: 8 }, scene))
    stretcher.material = chairWood
  }
  // The back: a bow of 140 degrees behind the seat, on six spindles.
  const bow: Vector3[] = []
  for (let i = 0; i <= 16; i++) {
    const a = Math.PI * (0.5 - 0.39) + (i / 16) * Math.PI * 0.78
    bow.push(new Vector3(Math.cos(a) * 0.2, 0.86 + Math.sin(a) * 0.03, Math.sin(a) * 0.2))
  }
  const rail = own(CreateTube('chair-back-rail', { path: bow, radius: 0.016, tessellation: 10 }, scene))
  rail.material = chairWood
  for (let i = 0; i < 6; i++) {
    const a = Math.PI * (0.5 - 0.36) + (i / 5) * Math.PI * 0.72
    const spindle = own(turned(scene, 'chair-spindle', [[0.008, 0], [0.011, 0.1], [0.007, 0.25], [0.009, 0.38]],
      new Vector3(Math.cos(a) * 0.19, 0.47, Math.sin(a) * 0.19), chairWood, 8))
    spindle.rotation.set(Math.sin(a) * -0.08, 0, Math.cos(a) * 0.08)
  }
  blocker(scene, 'chair-block', 0.5, 0.5, new Vector3(chair.position.x, 0, chair.position.z))

  // What the player aims at on the desk, and what stops the detective walking through it.
  const deskHit = CreateBox('writing-desk-hit', { width: d.depth + 0.02, height: d.height + 0.02, depth: d.width + 0.02 }, scene)
  deskHit.position.set(d.x, d.height / 2, d.z)
  deskHit.isVisible = false
  deskHit.isPickable = true
  blocker(scene, 'writing-desk-block', d.depth + 0.02, d.width + 0.02, new Vector3(d.x, 0, d.z))
  onProgress(0.6)

  // Along the north wall: a cabinet of drawers, the hunting print over the wall safe, the commode with the decanter
  // tray and a bracket clock.
  // A mahogany cabinet of small drawers for papers (built here: the downloaded drawer cabinet is a modern metal cart).
  const cab = { x: x0 + 1.2, z: z1 - 0.26, width: 1.1, height: 1.3, depth: 0.46 }
  box(scene, 'paper-cabinet', [cab.width, cab.height - 0.08, cab.depth], [cab.x, (cab.height - 0.08) / 2 + 0.08, cab.z], mahogany, false)
  box(scene, 'paper-cabinet-top', [cab.width + 0.05, 0.04, cab.depth + 0.04], [cab.x, cab.height + 0.02, cab.z + 0.01], mahogany, false)
  box(scene, 'paper-cabinet-plinth', [cab.width + 0.02, 0.08, cab.depth + 0.02], [cab.x, 0.04, cab.z], trim, false)
  const cardHolder = plain(scene, 'card-holder', new Color3(0.32, 0.28, 0.2), 0.8)
  for (let row = 0; row < 4; row++) {
    for (let column = 0; column < 3; column++) {
      const fx = cab.x - cab.width / 2 + 0.06 + column * ((cab.width - 0.12) / 3) + (cab.width - 0.12) / 6
      const fy = 0.16 + row * 0.285 + 0.12
      box(scene, 'paper-drawer', [(cab.width - 0.12) / 3 - 0.03, 0.25, 0.015], [fx, fy, cab.z - cab.depth / 2 - 0.007], mahogany, false)
      box(scene, 'paper-drawer-pull', [0.06, 0.014, 0.02], [fx, fy + 0.05, cab.z - cab.depth / 2 - 0.02], brass, false)
      box(scene, 'paper-drawer-card', [0.07, 0.035, 0.004], [fx, fy - 0.03, cab.z - cab.depth / 2 - 0.016], cardHolder, false)
    }
  }
  blocker(scene, 'paper-cabinet-block', cab.width, cab.depth, new Vector3(cab.x, 0, cab.z))
  // The print in an ebonised frame, 6 cm wide and 4 cm deep, with a thin dull gilt slip inside it.
  const printSize = { width: 0.74, height: 0.55 }
  const ebony = plain(scene, 'print-frame', new Color3(0.02, 0.015, 0.012), 0.35)
  const slip = plain(scene, 'print-slip', new Color3(0.42, 0.31, 0.15), 0.45, 0.7)
  for (const side of [-1, 1]) {
    box(scene, 'print-frame', [0.06, printSize.height + 0.12, 0.04], [7.75 + side * (printSize.width / 2 + 0.03), 1.55, z1 - 0.05], ebony, false)
    box(scene, 'print-frame', [printSize.width, 0.06, 0.04], [7.75, 1.55 + side * (printSize.height / 2 + 0.03), z1 - 0.05], ebony, false)
    box(scene, 'print-slip', [0.012, printSize.height, 0.012], [7.75 + side * (printSize.width / 2 - 0.006), 1.55, z1 - 0.066], slip, false)
    box(scene, 'print-slip', [printSize.width, 0.012, 0.012], [7.75, 1.55 + side * (printSize.height / 2 - 0.006), z1 - 0.066], slip, false)
  }
  const print = CreatePlane('hunting-print', printSize, scene)
  print.position.set(7.75, 1.55, z1 - 0.045) // a plane faces -z: into the room from the north wall
  // Aged and varnished: darkened, the colours gone towards brown (also in the drawing), a little gloss.
  const printMat = plain(scene, 'hunting-print', new Color3(0.6, 0.55, 0.45), 0.35)
  printMat.albedoTexture = huntingPrint(scene)
  print.material = printMat
  print.isPickable = false
  const safeHit = CreateBox('study-safe-hit', { width: 0.9, height: 0.71, depth: 0.12 }, scene)
  safeHit.position.set(7.75, 1.55, z1 - 0.07)
  safeHit.isVisible = false
  safeHit.isPickable = true

  const commodeX = 10.05
  const commode = await model(scene, 'GothicCommode_01', [commodeX, 0, z1 - 0.33], Math.PI)
  colliders.push(collider(scene, 'study-commode-hit', commode.meshes))
  let commodeTop = 0
  for (const mesh of commode.meshes) commodeTop = Math.max(commodeTop, mesh.getBoundingInfo().boundingBox.maximumWorld.y)
  const trayRoot = new TransformNode('decanter-tray', scene)
  trayRoot.position.set(commodeX + 0.22, commodeTop, z1 - 0.36)
  const salver = CreateCylinder('decanter-salver', { diameter: 0.36, height: 0.012, tessellation: 28 }, scene)
  salver.parent = trayRoot
  salver.position.y = 0.006
  salver.material = silver
  // Decanter and glasses turned on a lathe (profiles in metres: radius, height).
  const decanterProfile = [[0, 0], [0.055, 0], [0.065, 0.02], [0.068, 0.09], [0.05, 0.15], [0.017, 0.19], [0.017, 0.23], [0.024, 0.24], [0, 0.245]]
  const decanter = CreateLathe('decanter', { shape: decanterProfile.map(([r, y]) => new Vector3(r!, y!, 0)), tessellation: 20 }, scene)
  decanter.parent = trayRoot
  decanter.position.set(-0.05, 0.012, 0)
  decanter.material = glass
  const liquor = CreateLathe('decanter-brandy', { shape: [[0, 0.004], [0.06, 0.004], [0.064, 0.02], [0.066, 0.075], [0, 0.075]].map(([r, y]) => new Vector3(r!, y!, 0)), tessellation: 20 }, scene)
  liquor.parent = trayRoot
  liquor.position.set(-0.05, 0.012, 0)
  liquor.material = brandy
  const stopper = CreateSphere('decanter-stopper', { diameter: 0.045, segments: 8 }, scene)
  stopper.parent = trayRoot
  stopper.position.set(-0.05, 0.27, 0)
  stopper.material = glass
  for (const [gx, gz] of [[0.08, -0.07], [0.1, 0.07]] as const) {
    const tumbler = CreateLathe('brandy-glass', { shape: [[0, 0], [0.03, 0], [0.034, 0.005], [0.036, 0.08], [0.034, 0.082]].map(([r, y]) => new Vector3(r!, y!, 0)), tessellation: 16 }, scene)
    tumbler.parent = trayRoot
    tumbler.position.set(gx, 0.012, gz)
    tumbler.material = glass
  }
  const trayHit = CreateBox('decanter-tray-hit', { width: 0.42, height: 0.32, depth: 0.4 }, scene)
  trayHit.position.set(trayRoot.position.x, commodeTop + 0.15, trayRoot.position.z)
  trayHit.isVisible = false
  trayHit.isPickable = true
  const clockAt = new Vector3(commodeX - 0.32, commodeTop, z1 - 0.38)
  box(scene, 'bracket-clock', [0.22, 0.34, 0.14], [clockAt.x, clockAt.y + 0.17, clockAt.z], mahogany, false)
  box(scene, 'bracket-clock-top', [0.18, 0.05, 0.12], [clockAt.x, clockAt.y + 0.365, clockAt.z], brass, false)
  const dial = CreateCylinder('bracket-clock-dial', { diameter: 0.15, height: 0.006, tessellation: 24 }, scene)
  dial.rotation.x = Math.PI / 2
  dial.position.set(clockAt.x, clockAt.y + 0.2, clockAt.z - 0.072)
  dial.material = plain(scene, 'clock-dial', new Color3(0.42, 0.39, 0.32), 0.5)
  dial.isPickable = false

  // The carpet under the desk and the floor in front of it.
  const rug = box(scene, 'study-carpet', [4.0, 0.012, 3.3], [8.55, 0.006, -1.15], carpet, false)
  rug.receiveShadows = true
  onProgress(0.75)

  // Light: cool moonlight through the window (its own shadow map, so the library's stays sharp), a cool dim fill, and
  // the oil lamp, the one warm light in the room. No fire, no chandelier.
  const moon = new DirectionalLight('study-moon', new Vector3(0.25, -0.55, 1).normalize(), scene)
  moon.position = new Vector3(WINDOW.x - 2, 7, -9)
  moon.diffuse = new Color3(0.55, 0.68, 0.95)
  // Well above the library's 2.8: its patch falls on a dark carpet, and the pane pattern must read on it.
  moon.intensity = 7
  const fill = new HemisphericLight('study-fill', new Vector3(0, 1, 0), scene)
  fill.diffuse = new Color3(0.62, 0.7, 0.88)
  fill.groundColor = new Color3(0.12, 0.1, 0.085)
  fill.specular = new Color3(0.05, 0.05, 0.06)
  fill.intensity = 0.72
  // The lamp: a warm pool under the shade, about a metre and a half across on the desk, with soft shadows, falling
  // off before the walls; and a dim glow from the chimney's top for the ceiling above it.
  const pool = new SpotLight('study-lamp-pool', new Vector3(lampAt.x, flameY, lampAt.z), new Vector3(0, -1, 0), 2.4, 1.6, scene)
  pool.diffuse = new Color3(1, 0.72, 0.42)
  pool.specular = new Color3(0.5, 0.38, 0.25)
  pool.intensity = 2.2
  pool.range = 2.4
  const lamp = new PointLight('study-lamp', new Vector3(lampAt.x, top + 0.5, lampAt.z), scene)
  lamp.diffuse = new Color3(1, 0.72, 0.42)
  lamp.specular = new Color3(0.2, 0.15, 0.1)
  lamp.intensity = 0.9
  lamp.range = 3

  const merged = mergeStatics(scene)
  tagZones(scene, before)
  let shadows: ShadowGenerator | null = null
  if (quality.shadows) {
    shadows = new ShadowGenerator(quality.shadows, moon)
    shadows.usePercentageCloserFiltering = true
    shadows.filteringQuality = quality.shadows >= 2048 ? ShadowGenerator.QUALITY_MEDIUM : ShadowGenerator.QUALITY_LOW
    shadows.bias = 0.002
    shadows.getShadowMap()!.refreshRate = RenderTargetTexture.REFRESHRATE_RENDER_ONCE
    for (const mesh of merged) {
      // Walls, ceiling, shelving, the desk: the ceiling casts too, so moonlight comes in only through the window.
      if (mesh.metadata.zone === 'study' && !/parquet|carpet/.test(mesh.name)) shadows.addShadowCaster(mesh)
    }
    for (const mesh of [...commode.meshes, ...drawerMeshes, ledger, ...chair.getChildMeshes()]) shadows.addShadowCaster(mesh)
    for (const mesh of lampParts) shadows.addShadowCaster(mesh)
    // The west wall is the library's and is not in this map: moonlight travelling east passed through it and drew a
    // hard diagonal across the north frieze. A solid slab where that wall stands casts here only (layer mask 0: the
    // camera never draws it; shadow maps do not check layer masks). It also closes the doorway, rightly: the library
    // beyond it is roofed, so no moonlight comes through the door.
    const slab = CreateBox('study-shadow-wall', { width: WALL, height: 4.2, depth: 8.4 }, scene)
    slab.position.set(x0 - WALL / 2, 2.1, 0)
    slab.layerMask = 0
    slab.isPickable = false
    slab.metadata = { zone: 'study' }
    shadows.addShadowCaster(slab)
  }
  // The lamp's pool: soft shadows of what stands on the desk, the desk on the floor and the chair; drawn once and
  // again only when something in the study moves (the drawer). The lamp itself casts nothing (its light is inside).
  let poolShadows: ShadowGenerator | null = null
  if (quality.shadows) {
    poolShadows = new ShadowGenerator(1024, pool)
    poolShadows.usePercentageCloserFiltering = true
    poolShadows.filteringQuality = ShadowGenerator.QUALITY_MEDIUM
    poolShadows.bias = 0.004
    poolShadows.getShadowMap()!.refreshRate = RenderTargetTexture.REFRESHRATE_RENDER_ONCE
    const onDesk = [...inkstand.getChildMeshes(), ...book.getChildMeshes(), pen, ...chair.getChildMeshes(), ...drawerMeshes,
      ...merged.filter((m) => /mahogany|blotter|leather/.test(m.name))]
    for (const mesh of onDesk) poolShadows.addShadowCaster(mesh)
  }
  for (const mesh of merged) if (mesh.checkCollisions) colliders.push(mesh)
  // Only what the detective works, searches or picks up can be aimed at (and walls, which block the aim); an ornament
  // that could be aimed at would stand in the way of searching the desk under it (interact.ts).
  const aimable = new Set<AbstractMesh>([deskHit, safeHit, windowHit, trayHit, sheet, ...drawerMeshes])
  for (const mesh of scene.meshes) if (!before.has(mesh) && !aimable.has(mesh) && !mesh.checkCollisions) mesh.isPickable = false
  onProgress(0.95)

  return {
    colliders: colliders.filter((m) => !m.isDisposed()),
    searchables: { writing_desk: [deskHit], study_safe: [safeHit], study_window: [windowHit], decanter_tray: [trayHit] },
    drawer: { node: drawerNode, contents, axis: new Vector3(1, 0, 0), travel: 0.46, meshes: drawerMeshes },
    inspectables: [
      { id: 'blotting_paper', grip: 'sheet', root: sheetRoot, meshes: [sheet], title: 'Blotting paper',
        text: 'The top sheet from the desk blotter, the ink picked up mirror-wise and broken. Held to the lamp it reads: '
          + '"the accounts are to be settled tonight, every one of them". Written in haste, and recently.' },
    ],
    lamp,
    pool,
    poolShadows,
    moon,
    fill,
    shadows,
    clock: clockAt.add(new Vector3(0, 0.2, 0)),
    body: { place: { x: 7.15, z: 0.3, yaw: 0.3 }, keepClear: [deskHit] },
  }
}
