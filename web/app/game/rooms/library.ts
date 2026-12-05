// The Library (9 x 8 m, 4.2 m ceiling) and the stretch of main hall beyond its door.
// Coordinates: x runs west (-) to east (+), z south (-) to north (+), y up; metres; the room centre is the origin.
import type { Scene } from '@babylonjs/core/scene'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreatePlane } from '@babylonjs/core/Meshes/Builders/planeBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreateSphere } from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import { Vector3, Vector4, Matrix, Quaternion } from '@babylonjs/core/Maths/math.vector'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { PointLight } from '@babylonjs/core/Lights/pointLight'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { SpotLight } from '@babylonjs/core/Lights/spotLight'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import { BoundingBox } from '@babylonjs/core/Culling/boundingBox'
import { RenderTargetTexture } from '@babylonjs/core/Materials/Textures/renderTargetTexture'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import { ParticleSystem } from '@babylonjs/core/Particles/particleSystem'
import '@babylonjs/core/Meshes/thinInstanceMesh'
import { plain, surface } from '../materials'
import { NORTH, WALL, blocker, box, collider, mergeStatics, model, tagZones, wall as wallOf, type Inspectable } from './parts'
import { STUDY, STUDY_HALL_DOOR } from './study'
import type { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { seeded } from '../random'
import type { QUALITY } from '../settings'

export const HEIGHT = 4.2
export const W = 4.5 // half width (x)
export const D = 4 // half depth (z)
/**
 * The main hall (ground floor), an L round the library: a wide arm west of it (the front door in its west wall, the
 * stair rising along its north wall) and a passage along the north of the library and the study, widening into a nook
 * north of the study where the study's hall door opens. Inner faces of its walls; the library's and the study's own
 * walls bound it on the inside of the L.
 */
export const MAIN_HALL = { x0: -10.5, z0: -3, north: 8.4, east: 11.7 }
/** The front door: a pair of leaves in the hall's west wall, set dressing (the storm keeps everyone in). */
const FRONT_DOOR = { z0: 0.45, z1: 1.95, height: 2.75 }
/** The stair to the upper gallery: along the hall's north wall, rising east from the west wall, through a stairwell. */
const STAIR = { x0: -10.5, z0: 7.1, steps: 23, rise: HEIGHT / 23, run: 0.28 }
export const LIBRARY_DOOR = { id: 'door_main_hall__library', x: -W, z0: 0.65, z1: 1.75, height: 2.3 }
export const STUDY_DOOR = { id: 'door_library__study', x: W, z0: -2.05, z1: -0.95, height: 2.3 }
const WINDOWS = [-2.1, 2.1] // x centres on the south wall
const WINDOW = { width: 1.3, sill: 0.85, top: 3.25 }

export interface HallLights { lantern: SpotLight; sconces: PointLight[] }

export interface LibraryParts {
  spawn: Vector3
  facing: number
  colliders: AbstractMesh[]
  searchables: Record<string, AbstractMesh[]> // backend object ID -> meshes the player can aim at
  door: DoorParts
  studyDoor: DoorParts
  /** The study's door to the main hall (in the study's north wall). */
  studyHallDoor: DoorParts
  drawer: { box: Mesh; closedZ: number }
  /** grip 'sheet': held up in the detective's hands to read (see hands.ts); other items float without hands. */
  inspectables: Inspectable[]
  fire: { light: PointLight; position: Vector3 }
  chandelier: HemisphericLight
  /** The chandelier's real light: a wide warm spot down from its shades (dark with the power cut, as the wash). */
  chandelierKey: SpotLight
  chandelierLamps: PBRMaterial | null
  /** Shadows of the room's lamps (the chandelier's and the reading lantern's, the hall's lantern): drawn once. */
  lampShadows: ShadowGenerator[]
  /** The main hall's own lights (they light only the hall). */
  hall: HallLights
  moon: DirectionalLight
  sky: StandardMaterial
  shadows: ShadowGenerator | null
}

type Quality = (typeof QUALITY)[keyof typeof QUALITY]

export interface DoorParts { pivot: TransformNode; slab: Mesh; handles: TransformNode[] }

/**
 * A door leaf in a west or east wall, turning on a hinge at `hinge` (the wall's centre line); the leaf runs from the
 * hinge along z towards `along` (+1 north, -1 south) for `width` metres. Lever handles on both faces near the free
 * edge point back towards the hinge and turn down about the leaf's normal (HingedDoor turns them).
 */
export function hingedDoor(scene: Scene, name: string, hinge: Vector3, width: number, height: number, along: 1 | -1,
                           wood: StandardMaterial | PBRMaterial, brass: StandardMaterial | PBRMaterial): DoorParts {
  const pivot = new TransformNode(`${name}-hinge`, scene)
  pivot.position.copyFrom(hinge)
  const slab = CreateBox(`${name}-slab`, { width: 0.06, height: height - 0.02, depth: width - 0.02 }, scene)
  slab.parent = pivot
  slab.position.set(0, height / 2, (along * width) / 2)
  slab.material = wood
  slab.checkCollisions = true
  slab.receiveShadows = true
  const handles: TransformNode[] = []
  for (const side of [-1, 1]) {
    const rose = CreateCylinder(`${name}-rose`, { height: 0.012, diameter: 0.055, tessellation: 14 }, scene)
    rose.rotation.z = Math.PI / 2
    rose.parent = slab
    rose.position.set(side * 0.036, 1.02 - height / 2, along * (width / 2 - 0.09))
    rose.material = brass
    rose.isPickable = false
    const lever = new TransformNode(`${name}-lever`, scene)
    lever.parent = slab
    lever.position.set(side * 0.06, 1.02 - height / 2, along * (width / 2 - 0.09))
    // The lever's own +z points back towards the hinge, so turning it about its x axis always presses it down; with
    // the half turn its x axis runs the other way, hence `k` for offsets across the leaf.
    lever.rotation.y = along === 1 ? Math.PI : 0
    const k = along === 1 ? -1 : 1
    const neck = CreateCylinder(`${name}-lever-neck`, { height: 0.05, diameter: 0.016, tessellation: 8 }, scene)
    neck.rotation.z = Math.PI / 2
    neck.parent = lever
    neck.position.set(-side * k * 0.013, 0, 0)
    neck.material = brass
    neck.isPickable = false
    const grip = CreateBox(`${name}-lever-grip`, { width: 0.018, height: 0.018, depth: 0.12 }, scene)
    grip.parent = lever
    grip.position.set(side * k * 0.01, 0, 0.055)
    grip.material = brass
    grip.isPickable = false
    handles.push(lever)
  }
  return { pivot, slab, handles }
}

function flameTexture(scene: Scene): DynamicTexture {
  const texture = new DynamicTexture('flame', 64, scene, false)
  const g = texture.getContext() as CanvasRenderingContext2D
  const gradient = g.createRadialGradient(32, 32, 2, 32, 32, 30)
  gradient.addColorStop(0, 'rgba(255,240,200,1)')
  gradient.addColorStop(0.35, 'rgba(255,150,40,0.8)')
  gradient.addColorStop(1, 'rgba(120,20,0,0)')
  g.fillStyle = gradient
  g.fillRect(0, 0, 64, 64)
  texture.hasAlpha = true
  texture.update()
  return texture
}

function skyTexture(scene: Scene): DynamicTexture {
  const texture = new DynamicTexture('sky', { width: 256, height: 512 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  const sky = g.createLinearGradient(0, 0, 0, 512)
  sky.addColorStop(0, '#0b1426')
  sky.addColorStop(0.6, '#1d2d4a')
  sky.addColorStop(1, '#0a0f18')
  g.fillStyle = sky
  g.fillRect(0, 0, 256, 512)
  const moon = g.createRadialGradient(170, 120, 4, 170, 120, 70)
  moon.addColorStop(0, 'rgba(220,232,255,0.95)')
  moon.addColorStop(0.15, 'rgba(160,190,230,0.45)')
  moon.addColorStop(1, 'rgba(60,80,120,0)')
  g.fillStyle = moon
  g.fillRect(0, 0, 256, 512)
  g.fillStyle = 'rgba(8,10,14,0.9)' // tree line
  for (let x = 0; x < 256; x += 6) g.fillRect(x, 430 - Math.abs(Math.sin(x * 0.07)) * 50, 7, 90)
  texture.update()
  return texture
}

/** A dark oil landscape for the frame above the mantel: stormy sky, a hill, a lone house with one lit window. */
/**
 * A door casing on one face of a wall: two uprights and a head, 7 cm wide and standing 2 cm off the face (`side` is
 * the way the face looks, +1 or -1 along the axis across the wall). `axis` is the wall's own direction ('z': a west or
 * east wall, `fixed` is its face's x).
 */
function casing(scene: Scene, name: string, axis: 'x' | 'z', fixed: number, a: number, b: number, height: number,
                side: 1 | -1, material: StandardMaterial | PBRMaterial) {
  const w = 0.07
  const d = 0.02
  const at = (along: number, y: number): [number, number, number] =>
    axis === 'z' ? [fixed + (side * d) / 2, y, along] : [along, y, fixed + (side * d) / 2]
  const size = (across: number, tall: number): [number, number, number] => (axis === 'z' ? [d, tall, across] : [across, tall, d])
  box(scene, `${name}-casing`, size(w, height + w), at(a - w / 2, (height + w) / 2), material, false)
  box(scene, `${name}-casing`, size(w, height + w), at(b + w / 2, (height + w) / 2), material, false)
  box(scene, `${name}-casing`, size(b - a + 2 * w, w), at((a + b) / 2, height + w / 2), material, false)
}

/** A family portrait in oils, darkened with age: a figure in black against a brown ground, a pale face and hands. */
function portraitTexture(scene: Scene, k: number): DynamicTexture {
  const texture = new DynamicTexture(`portrait-${k}`, { width: 256, height: 320 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  const random = seeded(101 + k)
  const ground = g.createRadialGradient(128, 110, 20, 128, 160, 220)
  ground.addColorStop(0, ['#4a3a28', '#3d3427', '#45302a', '#33352b'][k % 4]!)
  ground.addColorStop(1, '#120e0a')
  g.fillStyle = ground
  g.fillRect(0, 0, 256, 320)
  for (let i = 0; i < 300; i++) {
    g.fillStyle = `rgba(${60 + random() * 50},${45 + random() * 35},${30 + random() * 25},0.05)`
    g.fillRect(random() * 256, random() * 320, 10 + random() * 30, 2 + random() * 5)
  }
  // Shoulders and coat (or gown), the head, a white collar.
  g.fillStyle = '#0c0a09'
  g.beginPath()
  g.moveTo(40, 320); g.quadraticCurveTo(50, 205, 128, 190); g.quadraticCurveTo(206, 205, 216, 320); g.fill()
  g.fillStyle = '#b39a80'
  g.beginPath(); g.ellipse(128, 132, 34, 44, 0, 0, Math.PI * 2); g.fill()
  g.fillStyle = 'rgba(40,28,20,0.55)'
  g.beginPath(); g.ellipse(128, 104, 38, 26, 0, Math.PI, Math.PI * 2); g.fill()
  g.fillStyle = '#d8d0c0'
  g.fillRect(112, 186, 32, 8)
  texture.update()
  return texture
}

function paintingTexture(scene: Scene): DynamicTexture {
  const texture = new DynamicTexture('painting', { width: 512, height: 384 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  const sky = g.createLinearGradient(0, 0, 0, 384)
  sky.addColorStop(0, '#1b1a1e')
  sky.addColorStop(0.55, '#4a3f35')
  sky.addColorStop(1, '#16130f')
  g.fillStyle = sky
  g.fillRect(0, 0, 512, 384)
  for (let i = 0; i < 900; i++) {
    g.fillStyle = `rgba(${90 + Math.random() * 60},${70 + Math.random() * 40},${50 + Math.random() * 30},0.06)`
    g.fillRect(Math.random() * 512, Math.random() * 240, 20 + Math.random() * 40, 3 + Math.random() * 6)
  }
  g.fillStyle = '#0e0c0a'
  g.beginPath()
  g.moveTo(0, 300)
  g.quadraticCurveTo(180, 220, 330, 260)
  g.quadraticCurveTo(430, 285, 512, 250)
  g.lineTo(512, 384)
  g.lineTo(0, 384)
  g.fill()
  g.fillStyle = '#17120e'
  g.fillRect(300, 205, 46, 50)
  g.beginPath()
  g.moveTo(294, 207); g.lineTo(323, 183); g.lineTo(352, 207); g.fill()
  g.fillStyle = 'rgba(255,190,90,0.85)'
  g.fillRect(318, 222, 7, 9)
  texture.update()
  return texture
}

/**
 * Writing paper: warm off-white with fibres, edges a little darker with age, a crease where it was folded in three,
 * and the letter in brown-black ink that varies slightly from line to line. The right-hand strip (beyond x = 512) is
 * blank paper, used for the back of the sheet and its edges.
 */
function paperTexture(scene: Scene, lines: string[]): DynamicTexture {
  const texture = new DynamicTexture('letter', { width: 640, height: 680 }, scene, true)
  const g = texture.getContext() as CanvasRenderingContext2D
  const rand = seeded(7)
  g.fillStyle = '#e6dcc4'
  g.fillRect(0, 0, 640, 680)
  for (let i = 0; i < 900; i++) {
    g.fillStyle = `rgba(${110 + rand() * 30},${85 + rand() * 20},${50 + rand() * 20},${0.04 + rand() * 0.05})`
    g.fillRect(rand() * 640, rand() * 680, 1 + rand() * 3, 1 + rand() * 2)
  }
  for (const [x0, w] of [[0, 512], [512, 128]] as const) {
    // Age: the edges of each panel are a shade darker than the middle.
    const edge = g.createRadialGradient(x0 + w / 2, 340, 120, x0 + w / 2, 340, 420)
    edge.addColorStop(0, 'rgba(120,90,40,0)')
    edge.addColorStop(1, 'rgba(120,90,40,0.22)')
    g.fillStyle = edge
    g.fillRect(x0, 0, w, 680)
  }
  // Folded in three: a soft shadow below each crease and a highlight above it.
  for (const y of [227, 453]) {
    g.fillStyle = 'rgba(90,70,40,0.14)'
    g.fillRect(0, y, 640, 3)
    g.fillStyle = 'rgba(255,250,235,0.35)'
    g.fillRect(0, y - 2, 640, 2)
  }
  g.font = 'italic 26px Georgia, serif'
  lines.forEach((line, i) => {
    g.fillStyle = `rgba(${38 + rand() * 12},${28 + rand() * 8},${20 + rand() * 6},${0.86 + rand() * 0.1})`
    g.fillText(line, 42 + rand() * 4, 80 + i * 40 + rand() * 2)
  })
  texture.update()
  return texture
}

export async function buildLibrary(scene: Scene, quality: Quality, onProgress: (k: number) => void): Promise<LibraryParts> {
  scene.clearColor = new Color4(0.01, 0.012, 0.02, 1)
  const before = new Set(scene.meshes)
  const rand = seeded(42)
  const colliders: AbstractMesh[] = []

  // Materials
  // Walnut, not orange: the texture's colour about 30 % less saturated and 25 % darker (the tint is worked out from
  // its average, sRGB 0.65 / 0.40 / 0.21, to 0.44 / 0.31 / 0.21), and matt enough that the wide shine goes.
  const walnut = { tint: new Color3(0.44, 0.6, 1.03), fixedRoughness: 0.55, bump: 0.6 }
  const parquet = surface(scene, 'diagonal_parquet', { tile: [4, 3.5], ...walnut })
  const hallFloor = surface(scene, 'diagonal_parquet', { tile: [1.4, 3.5], ...walnut })
  const panelling = surface(scene, 'dark_paneled_wood', { tile: [6, 0.6], tint: new Color3(0.7, 0.62, 0.55) })
  const panellingZ = surface(scene, 'dark_paneled_wood', { tile: [5, 0.6], tint: new Color3(0.7, 0.62, 0.55) })
  const paper = surface(scene, 'decrepit_wallpaper', { tile: [3, 1.2], tint: new Color3(0.62, 0.36, 0.3), bump: 0.5 })
  const plaster = surface(scene, 'white_plaster_02', { tile: [3, 3], tint: new Color3(0.75, 0.72, 0.66) })
  const carpet = surface(scene, 'dirty_carpet', { tile: [1, 1], tint: new Color3(0.6, 0.3, 0.28) })
  const marble = surface(scene, 'marble_01', { tile: [1, 1], roughness: 0.6, tint: new Color3(0.62, 0.58, 0.54) })
  const brick = surface(scene, 'red_brick', { tile: [1.5, 1], tint: new Color3(0.4, 0.3, 0.28) })
  const curtain = surface(scene, 'floral_jacquard', { tile: [1, 3], tint: new Color3(0.45, 0.14, 0.16) })
  const doorWood = surface(scene, 'dark_paneled_wood', { tile: [1, 2], tint: new Color3(0.5, 0.36, 0.26) })
  const trim = plain(scene, 'trim', new Color3(0.16, 0.09, 0.05), 0.55)
  const brass = plain(scene, 'brass', new Color3(0.88, 0.68, 0.34), 0.32, 0.8) // the butler's buttons' brass (it read white)
  const soot = plain(scene, 'soot', new Color3(0.03, 0.025, 0.02), 0.95)
  onProgress(0.1)

  // Floor, ceiling, rug
  colliders.push(box(scene, 'floor', [2 * W, 0.1, 2 * D], [0, -0.05, 0], parquet))
  box(scene, 'ceiling', [2 * W, 0.1, 2 * D], [0, HEIGHT + 0.05, 0], plaster, false)
  const rug = box(scene, 'rug', [4.4, 0.012, 3.2], [0.2, 0.006, 0.6], carpet, false)
  rug.receiveShadows = true

  // Walls with openings: two windows south, fireplace north, door to the hall west, door to the study east.
  const windows = WINDOWS.map((x) => ({ a: x - WINDOW.width / 2, b: x + WINDOW.width / 2, bottom: WINDOW.sill, top: WINDOW.top }))
  colliders.push(...wallOf(scene, 'south', 'x', -D - WALL / 2, -W - WALL, W + WALL, windows, paper, HEIGHT))
  colliders.push(...wallOf(scene, 'north', 'x', D + WALL / 2, -W - WALL, W + WALL, [], paper, HEIGHT))
  colliders.push(...wallOf(scene, 'west', 'z', -W - WALL / 2, -D, D,
    [{ a: LIBRARY_DOOR.z0, b: LIBRARY_DOOR.z1, bottom: 0, top: LIBRARY_DOOR.height }], paper, HEIGHT))
  colliders.push(...wallOf(scene, 'east', 'z', W + WALL / 2, -D, D,
    [{ a: STUDY_DOOR.z0, b: STUDY_DOOR.z1, bottom: 0, top: STUDY_DOOR.height },
      // no opening: a cut where the study's north wall meets it (north of it the wall faces the hall's nook)
      { a: NORTH.study, b: NORTH.study, bottom: 0, top: HEIGHT }], paper, HEIGHT))

  // Wainscot to 1.1 m and a cornice, on the inside faces, skipping the openings.
  const wains = (name: string, axis: 'x' | 'z', fixed: number, from: number, to: number, gaps: [number, number][]) => {
    let cursor = from
    const segments: [number, number][] = []
    for (const [a, b] of [...gaps].sort((p, q) => p[0] - q[0])) {
      segments.push([cursor, a])
      cursor = b
    }
    segments.push([cursor, to])
    for (const [a, b] of segments) {
      if (b - a < 0.05) continue
      const size: [number, number, number] = axis === 'x' ? [b - a, 1.1, 0.04] : [0.04, 1.1, b - a]
      const at: [number, number, number] = axis === 'x' ? [(a + b) / 2, 0.55, fixed] : [fixed, 0.55, (a + b) / 2]
      box(scene, `${name}-wainscot`, size, at, axis === 'x' ? panelling : panellingZ, false)
      const rail: [number, number, number] = axis === 'x' ? [b - a, 0.06, 0.07] : [0.07, 0.06, b - a]
      box(scene, `${name}-rail`, rail, axis === 'x' ? [(a + b) / 2, 1.12, fixed] : [fixed, 1.12, (a + b) / 2], trim, false)
    }
    const cornice: [number, number, number] = axis === 'x' ? [to - from, 0.18, 0.14] : [0.14, 0.18, to - from]
    box(scene, `${name}-cornice`, cornice, axis === 'x' ? [(from + to) / 2, HEIGHT - 0.09, fixed] : [fixed, HEIGHT - 0.09, (from + to) / 2], trim, false)
  }
  wains('south', 'x', -D + 0.02, -W, W, WINDOWS.map((x) => [x - WINDOW.width / 2, x + WINDOW.width / 2]))
  wains('north', 'x', D - 0.02, -W, W, [[-1.1, 1.1]])
  wains('west', 'z', -W + 0.02, -D, D, [[LIBRARY_DOOR.z0, LIBRARY_DOOR.z1]])
  wains('east', 'z', W - 0.02, -D, D, [[STUDY_DOOR.z0, STUDY_DOOR.z1]])
  onProgress(0.25)

  // Windows: frames, mullions, glass, curtains, and a night sky outside that flashes with lightning.
  const sky = new StandardMaterial('night', scene)
  sky.disableLighting = true
  sky.emissiveTexture = skyTexture(scene)
  const glass = plain(scene, 'glass', new Color3(0.08, 0.1, 0.14), 0.05)
  glass.alpha = 0.25
  for (const x of WINDOWS) {
    const backdrop = CreatePlane('sky', { width: 2.6, height: 3.6 }, scene)
    backdrop.position.set(x, 2.1, -D - 1.4)
    backdrop.rotation.y = Math.PI
    backdrop.material = sky
    backdrop.isPickable = false
    const pane = CreatePlane('glass', { width: WINDOW.width, height: WINDOW.top - WINDOW.sill }, scene)
    pane.position.set(x, (WINDOW.top + WINDOW.sill) / 2, -D - 0.05)
    pane.material = glass
    pane.isPickable = false
    for (const dx of [-WINDOW.width / 2, 0, WINDOW.width / 2]) {
      box(scene, 'mullion', [0.06, WINDOW.top - WINDOW.sill, 0.08], [x + dx, (WINDOW.top + WINDOW.sill) / 2, -D - 0.05], trim, false)
    }
    for (const y of [1.65, 2.45]) box(scene, 'transom', [WINDOW.width, 0.05, 0.08], [x, y, -D - 0.05], trim, false)
    box(scene, 'sill', [WINDOW.width + 0.2, 0.06, 0.28], [x, WINDOW.sill, -D + 0.06], marble, false)
    for (const side of [-1, 1]) {
      box(scene, 'curtain', [0.42, 3.3, 0.12], [x + side * (WINDOW.width / 2 + 0.25), 1.85, -D + 0.18], curtain, false)
    }
    box(scene, 'pelmet', [WINDOW.width + 1.2, 0.3, 0.2], [x, 3.45, -D + 0.2], trim, false)
  }

  // Fireplace on the north wall: marble surround, brick firebox, logs and fire.
  const hearthZ = D - 0.3
  colliders.push(box(scene, 'mantel-left', [0.45, 1.3, 0.55], [-0.85, 0.65, hearthZ], marble))
  colliders.push(box(scene, 'mantel-right', [0.45, 1.3, 0.55], [0.85, 0.65, hearthZ], marble))
  box(scene, 'mantel-lintel', [2.15, 0.35, 0.55], [0, 1.22, hearthZ], marble, false)
  const shelf = box(scene, 'mantel-shelf', [2.4, 0.08, 0.7], [0, 1.43, hearthZ - 0.05], marble, false)
  box(scene, 'firebox', [1.25, 1.05, 0.05], [0, 0.52, D - 0.02], brick, false)
  box(scene, 'firebox-side-l', [0.05, 1.05, 0.5], [-0.62, 0.52, hearthZ], brick, false)
  box(scene, 'firebox-side-r', [0.05, 1.05, 0.5], [0.62, 0.52, hearthZ], brick, false)
  box(scene, 'hearth', [2.4, 0.06, 0.8], [0, 0.03, hearthZ - 0.4], marble, false)
  for (const [dx, ry] of [[-0.15, 0.3], [0.12, -0.25], [0, 1.5]] as const) {
    const log = CreateCylinder('log', { height: 0.7, diameter: 0.12 }, scene)
    log.rotation.set(Math.PI / 2, ry, Math.PI / 2)
    log.position.set(dx, 0.13 + (ry > 1 ? 0.1 : 0), hearthZ)
    log.material = soot
  }
  const fireCollider = CreateBox('fireplace-hit', { width: 2.4, height: 1.5, depth: 0.7 }, scene)
  fireCollider.position.set(0, 0.75, hearthZ)
  fireCollider.isVisible = false
  fireCollider.isPickable = true
  const firePosition = new Vector3(0, 0.45, hearthZ)
  const fireLight = new PointLight('fire', firePosition.add(new Vector3(0, 0.1, -0.4)), scene)
  fireLight.diffuse = new Color3(1, 0.55, 0.25)
  fireLight.intensity = 14
  fireLight.range = 11
  const flames = new ParticleSystem('flames', quality.flames, scene)
  flames.particleTexture = flameTexture(scene)
  flames.emitter = firePosition.clone()
  flames.minEmitBox = new Vector3(-0.3, 0, -0.08)
  flames.maxEmitBox = new Vector3(0.3, 0.05, 0.08)
  flames.color1 = new Color4(1, 0.6, 0.2, 1)
  flames.color2 = new Color4(1, 0.35, 0.05, 1)
  flames.colorDead = new Color4(0.2, 0.02, 0, 0)
  flames.minSize = 0.1
  flames.maxSize = 0.24
  flames.minLifeTime = 0.25
  flames.maxLifeTime = 0.65
  flames.emitRate = quality.flames * 1.6
  flames.blendMode = ParticleSystem.BLENDMODE_ADD
  flames.gravity = new Vector3(0, 1.4, 0)
  flames.direction1 = new Vector3(-0.08, 1, 0)
  flames.direction2 = new Vector3(0.08, 1, 0)
  flames.minEmitPower = 0.25
  flames.maxEmitPower = 0.6
  flames.start()
  onProgress(0.35)

  // Light: fire, moonlight through the windows, a dim fill so dark corners stay readable.
  const moon = new DirectionalLight('moon', new Vector3(0.25, -0.55, 1).normalize(), scene)
  moon.position = new Vector3(-1, 7, -9)
  moon.diffuse = new Color3(0.55, 0.68, 0.95)
  moon.intensity = 2.8
  let shadows: ShadowGenerator | null = null
  if (quality.shadows) {
    shadows = new ShadowGenerator(quality.shadows, moon)
    shadows.usePercentageCloserFiltering = true
    shadows.filteringQuality = ShadowGenerator.QUALITY_MEDIUM
    shadows.bias = 0.002
    // Moonlight and furniture do not move: draw the shadow map once, and again only while a door or drawer moves.
    shadows.getShadowMap()!.refreshRate = RenderTargetTexture.REFRESHRATE_RENDER_ONCE
  }

  // Bookshelves along the west and east walls, filled with instanced book spines.
  const shelfZWest = [-3.3, -2.2, -1.1, 2.9]
  const shelfZEast = [0.2, 1.3, 2.4]
  const shelfMeshes: AbstractMesh[] = []
  const book = CreateBox('book', { size: 1 }, scene)
  const bookMat = plain(scene, 'books', new Color3(1, 1, 1), 0.75)
  book.material = bookMat
  book.isPickable = false
  const matrices: number[] = []
  const colours: number[] = []
  // Old leather: oxblood, bottle green, tan, navy, brown and a faded calf, each about 40 % less saturated and darker
  // than bright cloth (linear colours). Some spines carry thin gilt bands.
  const leather = (c: number[]) => {
    const l = 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!
    return c.map((x) => (x + 0.4 * (l - x)) * 0.62)
  }
  const spines = [[0.32, 0.07, 0.06], [0.1, 0.18, 0.12], [0.36, 0.26, 0.12], [0.09, 0.1, 0.2], [0.24, 0.2, 0.16], [0.42, 0.36, 0.28]].map(leather)
  const gilt = CreateBox('book-gilt', { size: 1 }, scene)
  gilt.material = plain(scene, 'gilt', new Color3(0.55, 0.4, 0.16), 0.38, 0.85)
  gilt.isPickable = false
  const bands: number[] = []
  const placeShelf = async (x: number, z: number, facing: number) => {
    const { root, meshes } = await model(scene, 'Shelf_01', [x, 0, z], facing)
    // The source shelf is pale pine; stain it to match the panelling.
    for (const mesh of meshes) {
      const material = mesh.material as { albedoColor?: Color3 } | null
      if (material?.albedoColor) material.albedoColor = new Color3(0.32, 0.2, 0.12)
    }
    shelfMeshes.push(collider(scene, 'bookshelves-hit', meshes))
    shadows?.addShadowCaster(root as AbstractMesh, true)
    // Four rows of books, leaving one deliberate gap (the "missing volume").
    for (let row = 0; row < 4; row++) {
      let offset = -0.45
      while (offset < 0.44) {
        const w = 0.03 + rand() * 0.035
        const h = 0.2 + rand() * 0.09
        if (!(row === 2 && x < 0 && z < -2 && offset > 0 && offset < 0.12)) {
          const along = new Vector3(Math.cos(facing), 0, -Math.sin(facing))
          const centre = new Vector3(x, 0.14 + row * 0.5 + h / 2, z).add(along.scale(offset))
          const tilt = (rand() - 0.5) * 0.05
          const turn = Quaternion.FromEulerAngles(0, facing + tilt, 0)
          Matrix.Compose(new Vector3(w, h, 0.17), turn, centre).toArray(matrices, matrices.length)
          colours.push(...spines[Math.floor(rand() * spines.length)]!, 1)
          if (rand() < 0.35) {
            // Two thin gilt bands across the spine, standing a millimetre proud of it.
            for (const at of [0.32, 0.36]) {
              const band = centre.add(new Vector3(0, h * at, 0))
              Matrix.Compose(new Vector3(w * 1.02, 0.005, 0.172), turn, band).toArray(bands, bands.length)
            }
          }
        }
        offset += w + 0.004
      }
    }
  }
  for (const z of shelfZWest) await placeShelf(-W + 0.16, z, Math.PI / 2)
  for (const z of shelfZEast) await placeShelf(W - 0.16, z, -Math.PI / 2)
  book.thinInstanceSetBuffer('matrix', new Float32Array(matrices), 16)
  book.thinInstanceSetBuffer('color', new Float32Array(colours), 4)
  gilt.thinInstanceSetBuffer('matrix', new Float32Array(bands), 16)
  shadows?.addShadowCaster(book)
  onProgress(0.55)

  // Furniture
  const searchables: Record<string, AbstractMesh[]> = { bookshelves: shelfMeshes, library_fireplace: [fireCollider] }
  const desk = await model(scene, 'ClassicConsole_01', [2.0, 0, -1.6], Math.PI)
  const deskHit = collider(scene, 'reading-desk-hit', desk.meshes)
  searchables.reading_desk = [deskHit]
  const lantern = await model(scene, 'Lantern_01', [1.5, 0.95, -1.6], 0.4)
  // The lantern's light comes from a small flame inside its glass (the glow layer and the bloom catch the flame).
  const lampFlameAt = new Vector3(1.5, 0.95 + 0.09, -1.6)
  const lamp = new PointLight('desk-lamp', lampFlameAt, scene)
  lamp.diffuse = new Color3(1, 0.72, 0.42)
  lamp.intensity = 4
  lamp.range = 5
  const lampFlame = CreateSphere('desk-lamp-flame-bulb', { diameter: 0.018, segments: 10 }, scene)
  lampFlame.scaling.y = 1.8
  lampFlame.position.copyFrom(lampFlameAt)
  const flameGlow = new StandardMaterial('lamp-flame', scene)
  flameGlow.emissiveColor = new Color3(1, 0.72, 0.38)
  flameGlow.disableLighting = true
  lampFlame.material = flameGlow
  lampFlame.isPickable = false
  const goblets = await model(scene, 'brass_goblets', [2.45, 0.95, -1.55], 0.2, 0.55)
  const books = await model(scene, 'book_encyclopedia_set_01', [2.1, 0.95, -1.45], Math.PI + 0.1)

  // Drawer in the desk front: slides towards the player (south, -z).
  const drawerBox = CreateBox('desk-drawer', { width: 0.62, height: 0.11, depth: 0.42 }, scene)
  drawerBox.material = doorWood
  drawerBox.position.set(2.0, 0.8, -1.7) // front flush with the desk front
  drawerBox.receiveShadows = true
  const knob = CreateSphere('drawer-knob', { diameter: 0.035, segments: 6 }, scene)
  knob.material = brass
  knob.parent = drawerBox
  knob.position.set(0, 0, -0.22)
  knob.isPickable = false

  const armchair = await model(scene, 'ArmChair_01', [-1.6, 0, 2.0], Math.PI * 0.82)
  searchables.library_armchair = [collider(scene, 'armchair-hit', armchair.meshes)]
  const sofa = await model(scene, 'Sofa_01', [1.5, 0, 1.3], -Math.PI * 0.85)
  colliders.push(collider(scene, 'sofa-hit', sofa.meshes))
  const table = await model(scene, 'WoodenTable_01', [0, 0, 1.1], 0.1, 0.62)
  colliders.push(collider(scene, 'table-hit', table.meshes))
  await model(scene, 'chess_set', [0, 0.34, 1.1], 0.6)
  const rocker = await model(scene, 'Rockingchair_01', [-2.7, 0, -2.6], -0.6)
  colliders.push(collider(scene, 'rocker-hit', rocker.meshes))
  const cabinet = await model(scene, 'GothicCabinet_01', [3.3, 0, 3.35], Math.PI)
  colliders.push(collider(scene, 'cabinet-hit', cabinet.meshes))
  const candles = await model(scene, 'brass_candleholders', [0, 1.47, hearthZ - 0.1], Math.PI, 0.9)
  // The candelabra's flames are modelled: lit from within (the glow layer and the bloom catch them).
  for (const mesh of candles.meshes) {
    const flame = mesh.material as PBRMaterial | null
    if (flame && /flame/i.test(flame.name)) {
      flame.emissiveColor = new Color3(1, 0.7, 0.36)
      flame.emissiveIntensity = 2.5
      mesh.name = `${mesh.name}-flame-bulb`
    }
  }
  await model(scene, 'fancy_picture_frame_01', [0, 2.3, D - 0.02], Math.PI, 1.6)
  const canvasPlane = CreatePlane('painting', { width: 0.6 * 1.6 * 0.86, height: 0.46 * 1.6 * 0.84 }, scene)
  canvasPlane.position.set(0, 2.3 - 0.23 * 1.6 + 0.46 * 1.6 / 2, D - 0.035)
  const oil = plain(scene, 'painting', new Color3(1, 1, 1), 0.7)
  oil.albedoTexture = paintingTexture(scene)
  canvasPlane.material = oil
  canvasPlane.isPickable = false
  const chandelierModel = await model(scene, 'Chandelier_01', [0, HEIGHT, 0.4], 0, 1.3)
  // Its shades glow faintly while the power is on (the runtime turns them dark with the light in act III).
  const chandelierLamps = chandelierModel.meshes.map((m) => m.material).find((m) => m?.name.startsWith('lamps')) as PBRMaterial | undefined
  if (chandelierLamps) chandelierLamps.emissiveColor = new Color3(0.5, 0.36, 0.2)
  // The chandelier is lit while the house still has power (acts I and II). Its light is a warm wash from above:
  // a hemispheric light costs a fraction of a room-wide point light on integrated graphics (measured: about 7 ms of
  // GPU time per frame less on Iris Xe), and the fire stays the key light.
  const chandelier = new HemisphericLight('chandelier', new Vector3(0, 1, 0), scene)
  chandelier.diffuse = new Color3(1, 0.78, 0.55)
  // About a tenth more than before, and more bounce from below, so the far wall and the corners keep their shape.
  chandelier.groundColor = new Color3(0.22, 0.15, 0.1)
  chandelier.specular = new Color3(0.15, 0.12, 0.08)
  chandelier.intensity = 0.62
  // A real light under it as well (the target is the development PC since 5 December 2026, PHASE5.md): a wide warm
  // spot down from the shades, with soft shadows that harden where things meet the floor, drawn once. The wash above
  // stays, lower, as the light thrown back from the ceiling; the room keeps the fire as its key and stays dark.
  const chandelierKey = new SpotLight('chandelier-key', new Vector3(0, HEIGHT - 0.95, 0.4), new Vector3(0, -1, 0), 2.5, 1.6, scene)
  chandelierKey.diffuse = new Color3(1, 0.76, 0.5)
  chandelierKey.specular = new Color3(0.25, 0.19, 0.12)
  chandelierKey.intensity = 3.5
  chandelierKey.range = 9
  chandelier.intensity = 0.42
  void shelf
  onProgress(0.8)

  // The main hall: an L round the library (MAIN_HALL). Marble underfoot with a runner, the red paper above panelling,
  // the front door, the stair foot, the clock, portraits along the passage; lit low by a hanging lantern and two
  // sconces, so it reads as the house around the rooms and stays darker than them.
  const H = MAIN_HALL
  const westEdge = -W - WALL // the library's west wall, outer face
  // A darker stone than the library's mantel marble: the hall is the dim house round the rooms.
  const hallMarble = surface(scene, 'marble_01', { tile: [3, 6], roughness: 0.5, tint: new Color3(0.34, 0.31, 0.28) })
  const floors: [number, number, number, number][] = [
    [H.x0, westEdge, H.z0, H.north], // the west arm
    [westEdge, H.east, D + WALL, H.north], // the passage north of the library (and on, north of the study)
    [W + WALL, H.east, NORTH.study + WALL, D + WALL], // the nook north of the study
  ]
  const stairwell = { x0: STAIR.x0 + 12 * STAIR.run, x1: STAIR.x0 + STAIR.steps * STAIR.run, z0: STAIR.z0, z1: H.north }
  for (const [i, [x0, x1, z0, z1]] of floors.entries()) {
    colliders.push(box(scene, `hall-floor-${i}`, [x1 - x0, 0.1, z1 - z0], [(x0 + x1) / 2, -0.05, (z0 + z1) / 2], hallMarble))
    if (i === 0) {
      // The west arm's ceiling, with the stairwell cut out of its north-east corner and the passage's.
      box(scene, 'hall-ceiling-0', [x1 - x0, 0.1, stairwell.z0 - z0], [(x0 + x1) / 2, HEIGHT + 0.05, (z0 + stairwell.z0) / 2], plaster, false)
      box(scene, 'hall-ceiling-0n', [stairwell.x0 - x0, 0.1, z1 - stairwell.z0], [(x0 + stairwell.x0) / 2, HEIGHT + 0.05, (stairwell.z0 + z1) / 2], plaster, false)
    } else if (i === 1) {
      box(scene, 'hall-ceiling-1', [x1 - x0, 0.1, stairwell.z0 - z0], [(x0 + x1) / 2, HEIGHT + 0.05, (z0 + stairwell.z0) / 2], plaster, false)
      box(scene, 'hall-ceiling-1n', [x1 - stairwell.x1, 0.1, z1 - stairwell.z0], [(stairwell.x1 + x1) / 2, HEIGHT + 0.05, (stairwell.z0 + z1) / 2], plaster, false)
    } else {
      box(scene, `hall-ceiling-${i}`, [x1 - x0, 0.1, z1 - z0], [(x0 + x1) / 2, HEIGHT + 0.05, (z0 + z1) / 2], plaster, false)
    }
  }
  // The stairwell: the stair goes up into the dark of the floor above (a shaft, unlit at this hour).
  const dark = plain(scene, 'stairwell-dark', new Color3(0.01, 0.008, 0.007), 0.95)
  box(scene, 'stairwell-top', [stairwell.x1 - stairwell.x0 + 0.4, 0.1, stairwell.z1 - stairwell.z0 + 0.2], [(stairwell.x0 + stairwell.x1) / 2, HEIGHT + 2.2, (stairwell.z0 + stairwell.z1) / 2], dark, false)
  box(scene, 'stairwell-side', [stairwell.x1 - stairwell.x0 + 0.4, 2.2, 0.1], [(stairwell.x0 + stairwell.x1) / 2, HEIGHT + 1.1, stairwell.z0 - 0.05], dark, false)
  box(scene, 'stairwell-end', [0.1, 2.2, stairwell.z1 - stairwell.z0], [stairwell.x1 + 0.15, HEIGHT + 1.1, (stairwell.z0 + stairwell.z1) / 2], dark, false)
  // Walls: west (with the front door), south, north, and east beyond the study.
  colliders.push(...wallOf(scene, 'hall-west', 'z', H.x0 - WALL / 2, H.z0 - WALL, H.north + WALL,
    [{ a: FRONT_DOOR.z0, b: FRONT_DOOR.z1, bottom: 0, top: FRONT_DOOR.height }], paper, HEIGHT))
  colliders.push(...wallOf(scene, 'hall-south', 'x', H.z0 - WALL / 2, H.x0 - WALL, westEdge, [], paper, HEIGHT))
  colliders.push(...wallOf(scene, 'hall-north', 'x', H.north + WALL / 2, H.x0 - WALL, H.east + WALL, [], paper, HEIGHT))
  colliders.push(...wallOf(scene, 'hall-east', 'z', H.east + WALL / 2, NORTH.study, H.north, [], paper, HEIGHT))
  // The study's north wall is green frieze through: on the hall's side it gets the hall's paper (the panelling below).
  for (const [a, b] of [[W + WALL, STUDY_HALL_DOOR.x0 - 0.08], [STUDY_HALL_DOOR.x1 + 0.08, H.east]]) {
    box(scene, 'hall-study-north-paper', [b! - a!, STUDY.height, 0.012], [(a! + b!) / 2, STUDY.height / 2, NORTH.study + WALL + 0.006], paper, false)
  }
  box(scene, 'hall-study-north-paper', [STUDY_HALL_DOOR.x1 - STUDY_HALL_DOOR.x0 + 0.16, STUDY.height - STUDY_HALL_DOOR.height - 0.08, 0.012],
    [(STUDY_HALL_DOOR.x0 + STUDY_HALL_DOOR.x1) / 2, (STUDY.height + STUDY_HALL_DOOR.height + 0.08) / 2, NORTH.study + WALL + 0.006], paper, false)
  // The study is lower than the hall: above its north wall, the hall's wall goes on up to the hall's ceiling.
  box(scene, 'hall-over-study', [H.east + WALL - (W + WALL), HEIGHT - STUDY.height, WALL], [(W + WALL + H.east + WALL) / 2, (STUDY.height + HEIGHT) / 2, NORTH.study + WALL / 2], paper)
  wains('hall-west', 'z', H.x0 + 0.02, H.z0, H.north, [[FRONT_DOOR.z0, FRONT_DOOR.z1]])
  wains('hall-south', 'x', H.z0 + 0.02, H.x0, westEdge, [])
  wains('hall-north', 'x', H.north - 0.02, STAIR.x0 + STAIR.steps * STAIR.run, H.east, [])
  wains('hall-lib-west', 'z', westEdge - 0.02, H.z0, D + WALL, [[LIBRARY_DOOR.z0, LIBRARY_DOOR.z1]])
  wains('hall-lib-north', 'x', D + WALL + 0.02, westEdge, W + WALL, [])
  wains('hall-study-north', 'x', NORTH.study + WALL + 0.02, W + WALL, H.east, [[STUDY_HALL_DOOR.x0, STUDY_HALL_DOOR.x1]])
  wains('hall-east', 'z', H.east - 0.02, NORTH.study + WALL, H.north, [])
  // A runner down the west arm, from the front door to the library's door, and along the passage.
  const runnerMat = surface(scene, 'dirty_carpet', { tile: [1, 4], tint: new Color3(0.42, 0.16, 0.15) })
  box(scene, 'hall-runner', [1.6, 0.012, H.north - H.z0 - 1.2], [(H.x0 + westEdge) / 2 + 0.3, 0.006, (H.z0 + H.north) / 2 - 0.3], runnerMat, false).receiveShadows = true
  box(scene, 'hall-runner-passage', [H.east - westEdge - 1.0, 0.012, 1.4], [(westEdge + H.east) / 2 + 0.3, 0.006, (D + WALL + STAIR.z0) / 2 - 0.15], runnerMat, false).receiveShadows = true

  // The front door: two panelled leaves, a fanlight over them (dark, the night outside), brass knobs, a threshold.
  const doorX = H.x0 + 0.03
  const leaf = (FRONT_DOOR.z1 - FRONT_DOOR.z0) / 2
  for (const k of [0, 1]) {
    const z = FRONT_DOOR.z0 + leaf * (k + 0.5)
    box(scene, 'front-door-leaf', [0.07, FRONT_DOOR.height - 0.5, leaf - 0.01], [H.x0 - WALL / 2, (FRONT_DOOR.height - 0.5) / 2, z], doorWood)
    for (const y of [0.55, 1.45]) {
      box(scene, 'front-door-panel', [0.02, 0.62, leaf - 0.16], [doorX, y, z], trim, false)
    }
    const knob = CreateSphere('front-door-knob', { diameter: 0.06, segments: 8 }, scene)
    knob.position.set(doorX + 0.02, 1.05, z + (k === 0 ? 0.24 : -0.24))
    knob.material = brass
    knob.isPickable = false
  }
  const fanlight = plain(scene, 'fanlight', new Color3(0.03, 0.04, 0.06), 0.1)
  box(scene, 'front-door-fanlight', [0.04, 0.44, FRONT_DOOR.z1 - FRONT_DOOR.z0 - 0.06], [H.x0 - WALL / 2, FRONT_DOOR.height - 0.25, (FRONT_DOOR.z0 + FRONT_DOOR.z1) / 2], fanlight, false)
  box(scene, 'front-door-transom', [0.1, 0.06, FRONT_DOOR.z1 - FRONT_DOOR.z0], [doorX, FRONT_DOOR.height - 0.5, (FRONT_DOOR.z0 + FRONT_DOOR.z1) / 2], trim, false)
  casing(scene, 'front-door', 'z', H.x0 + 0.01, FRONT_DOOR.z0, FRONT_DOOR.z1, FRONT_DOOR.height, 1, trim)

  // The stair foot: solid oak steps rising east along the north wall, a closed string, balusters and a handrail on the
  // open side, a newel post at the foot. The detective does not go up (an invisible block over its footprint).
  const oakStair = plain(scene, 'stair-oak', new Color3(0.2, 0.12, 0.07), 0.5)
  const stairWidth = H.north - STAIR.z0
  for (let i = 0; i < STAIR.steps; i++) {
    const top = STAIR.rise * (i + 1)
    box(scene, 'stair-step', [STAIR.run, top, stairWidth], [STAIR.x0 + STAIR.run * (i + 0.5), top / 2, (STAIR.z0 + H.north) / 2], oakStair, false)
    box(scene, 'stair-nosing', [STAIR.run + 0.03, 0.03, stairWidth], [STAIR.x0 + STAIR.run * (i + 0.5) + 0.015, top - 0.015, (STAIR.z0 + H.north) / 2], trim, false)
    const baluster = CreateCylinder('stair-baluster', { height: 0.9, diameter: 0.035, tessellation: 6 }, scene)
    baluster.position.set(STAIR.x0 + STAIR.run * (i + 0.5), top + 0.45, STAIR.z0 + 0.06)
    baluster.material = trim
    baluster.isPickable = false
    baluster.metadata = { static: true }
  }
  const length = STAIR.run * STAIR.steps
  const slope = Math.atan2(HEIGHT, length)
  const rail = CreateBox('stair-handrail', { width: Math.hypot(length, HEIGHT) + 0.1, height: 0.07, depth: 0.08 }, scene)
  rail.position.set(STAIR.x0 + length / 2, HEIGHT / 2 + 0.9 + STAIR.rise / 2, STAIR.z0 + 0.06)
  rail.rotation.z = slope
  rail.material = trim
  rail.isPickable = false
  box(scene, 'stair-newel', [0.14, 1.25, 0.14], [STAIR.x0 + 0.12, 0.62, STAIR.z0 + 0.06], trim, false)
  box(scene, 'stair-newel-cap', [0.2, 0.06, 0.2], [STAIR.x0 + 0.12, 1.27, STAIR.z0 + 0.06], trim, false)
  blocker(scene, 'stair-block', length + 0.2, stairWidth + 0.2, new Vector3(STAIR.x0 + length / 2, 0, (STAIR.z0 + H.north) / 2))

  // The clock (moved into the bigger hall, against its west wall), and portraits of the family along the passage.
  const clock = box(scene, 'grandfather-clock', [0.4, 2.1, 0.55], [H.x0 + 0.25, 1.05, 4.2], doorWood)
  colliders.push(clock)
  const clockFace = CreateCylinder('clock-face', { height: 0.02, diameter: 0.36 }, scene)
  clockFace.rotation.z = Math.PI / 2
  clockFace.position.set(H.x0 + 0.46, 1.7, 4.2)
  clockFace.material = plain(scene, 'clock-face', new Color3(0.85, 0.8, 0.68), 0.5)
  const frameGilt = plain(scene, 'portrait-frame', new Color3(0.34, 0.24, 0.11), 0.4, 0.6)
  for (const [k, x] of [-1.2, 1.4, 4.0, 6.6].entries()) {
    const size = { width: 0.75, height: 0.95 }
    const canvas = CreatePlane('portrait', size, scene)
    canvas.position.set(x, 1.85, H.north - 0.03) // a plane faces -z: out from the north wall into the hall
    const oil = plain(scene, `portrait-${k}`, new Color3(1, 1, 1), 0.6)
    oil.albedoTexture = portraitTexture(scene, k)
    canvas.material = oil
    canvas.isPickable = false
    for (const side of [-1, 1]) {
      box(scene, 'portrait-frame', [0.08, size.height + 0.16, 0.05], [x + side * (size.width / 2 + 0.04), 1.85, H.north - 0.03], frameGilt, false)
      box(scene, 'portrait-frame', [size.width, 0.08, 0.05], [x, 1.85 + side * (size.height / 2 + 0.04), H.north - 0.03], frameGilt, false)
    }
  }

  // Light: a lantern hanging in the west arm (its light down, soft shadows), two sconces (by the front door and in
  // the nook). Warm and low.
  const bulb = new StandardMaterial('bulb', scene)
  bulb.emissiveColor = new Color3(1, 0.75, 0.45)
  const lanternAt = new Vector3((H.x0 + westEdge) / 2, HEIGHT - 1.0, 2.6)
  const hallLantern = new SpotLight('hall-lantern', lanternAt, new Vector3(0, -1, 0), 2.3, 1.5, scene)
  hallLantern.diffuse = new Color3(1, 0.72, 0.45)
  hallLantern.specular = new Color3(0.25, 0.18, 0.11)
  hallLantern.intensity = 5
  hallLantern.range = 9
  const lanternBody = CreateCylinder('hall-lantern-body', { height: 0.42, diameterTop: 0.24, diameterBottom: 0.2, tessellation: 6 }, scene)
  lanternBody.position.copyFrom(lanternAt.add(new Vector3(0, 0.12, 0)))
  lanternBody.material = plain(scene, 'hall-lantern-metal', new Color3(0.06, 0.05, 0.04), 0.4, 0.7)
  lanternBody.isPickable = false
  const lanternChain = CreateCylinder('hall-lantern-chain', { height: HEIGHT - lanternAt.y - 0.33, diameter: 0.02, tessellation: 4 }, scene)
  lanternChain.position.set(lanternAt.x, (HEIGHT + lanternAt.y + 0.33) / 2, lanternAt.z)
  lanternChain.material = lanternBody.material
  lanternChain.isPickable = false
  const lanternFlame = CreateSphere('hall-lantern-flame-bulb', { diameter: 0.05, segments: 8 }, scene)
  lanternFlame.scaling.y = 1.6
  lanternFlame.position.copyFrom(lanternAt.add(new Vector3(0, 0.08, 0)))
  lanternFlame.material = bulb
  lanternFlame.isPickable = false
  const sconces: PointLight[] = []
  // By the front door, in the nook, and half way along the passage between the portraits (x, z of the wall plate, and
  // which way the lamp stands out from the wall).
  for (const [x, z, ox, oz] of [[H.x0 + 0.25, -1.4, 1, 0], [H.east - 0.25, 3.3, -1, 0], [2.7, H.north - 0.25, 0, -1]] as const) {
    const sconce = new PointLight('sconce', new Vector3(x + ox * 0.15, 2.3, z + oz * 0.15), scene)
    sconce.diffuse = new Color3(1, 0.7, 0.45)
    sconce.intensity = 3
    sconce.range = 6
    const glow = CreateSphere('sconce-bulb', { diameter: 0.1, segments: 8 }, scene)
    glow.position.copyFrom(sconce.position)
    glow.material = bulb
    glow.isPickable = false
    box(scene, 'sconce-bracket', ox ? [0.15, 0.05, 0.05] : [0.05, 0.05, 0.15], [x + ox * 0.075, 2.22, z + oz * 0.075], brass, false)
    sconces.push(sconce)
  }

  // Doors on hinges, worked by hand (mechanisms.ts): the hall door turns on its south edge and swings into the hall;
  // the study door turns on its north edge and swings into the study. Lever handles on both faces, pointing to the
  // hinge, turn down before the leaf moves.
  const hallDoor = hingedDoor(scene, 'door', new Vector3(-W - WALL / 2, 0, LIBRARY_DOOR.z0), LIBRARY_DOOR.z1 - LIBRARY_DOOR.z0,
    LIBRARY_DOOR.height, 1, doorWood, brass)
  const studyDoor = hingedDoor(scene, 'study-door', new Vector3(W + WALL / 2, 0, STUDY_DOOR.z1), STUDY_DOOR.z1 - STUDY_DOOR.z0,
    STUDY_DOOR.height, -1, doorWood, brass)
  // The study's door to the hall, in the study's north wall: hinged at its west edge, swinging out into the hall's
  // nook. Built along z like the others and turned a quarter (its frame), so the mechanism turns it as it does them.
  const hd = STUDY_HALL_DOOR
  const hallDoorFrame = new TransformNode('study-hall-door-frame', scene)
  hallDoorFrame.position.set(hd.x0, 0, NORTH.study + WALL / 2)
  hallDoorFrame.rotation.y = Math.PI / 2
  const studyHallDoor = hingedDoor(scene, 'study-hall-door', Vector3.Zero(), hd.x1 - hd.x0, hd.height, 1, doorWood, brass)
  studyHallDoor.pivot.parent = hallDoorFrame
  for (const x of [hd.x0, hd.x1]) box(scene, 'door-lining', [0.02, hd.height, WALL + 0.01], [x, hd.height / 2, NORTH.study + WALL / 2], trim, false)
  box(scene, 'door-lining', [hd.x1 - hd.x0, 0.02, WALL + 0.01], [(hd.x0 + hd.x1) / 2, hd.height, NORTH.study + WALL / 2], trim, false)
  casing(scene, 'study-hall-door', 'x', NORTH.study + WALL + 0.01, hd.x0, hd.x1, hd.height, 1, trim)
  // The doorways' linings (the wall's own depth) and a casing on each face: the old jambs were 26 cm blocks centred on
  // the library's face, standing 13 cm into the room and stopping short of the study's and the hall's faces.
  for (const [door, x] of [[LIBRARY_DOOR, -W - WALL / 2], [STUDY_DOOR, W + WALL / 2]] as const) {
    for (const z of [door.z0, door.z1]) box(scene, 'door-lining', [WALL + 0.01, door.height, 0.02], [x, door.height / 2, z], trim, false)
    box(scene, 'door-lining', [WALL + 0.01, 0.02, door.z1 - door.z0], [x, door.height, (door.z0 + door.z1) / 2], trim, false)
  }
  casing(scene, 'library-door', 'z', -W + 0.01, LIBRARY_DOOR.z0, LIBRARY_DOOR.z1, LIBRARY_DOOR.height, 1, trim)
  casing(scene, 'library-door-hall', 'z', -W - WALL - 0.01, LIBRARY_DOOR.z0, LIBRARY_DOOR.z1, LIBRARY_DOOR.height, -1, trim)
  casing(scene, 'study-door', 'z', W - 0.01, STUDY_DOOR.z0, STUDY_DOOR.z1, STUDY_DOOR.height, -1, trim)

  // Something to pick up and turn over: an unfinished letter on the desk.
  const letterRoot = new TransformNode('letter', scene)
  letterRoot.position.set(1.7, 0.965, -1.7)
  letterRoot.rotation.set(Math.PI / 2, 0.35, 0)
  // A real sheet (0.6 mm thick): the written face toward -Z, blank paper on the back and along the edges.
  const written = new Vector4(0, 0, 512 / 640, 1)
  const blank = new Vector4(530 / 640, 0.05, 620 / 640, 0.95)
  const letter = CreateBox('letter-sheet', { width: 0.21, height: 0.28, depth: 0.0006,
    faceUV: [blank, written, blank, blank, blank, blank] }, scene)
  letter.parent = letterRoot
  const ink = new StandardMaterial('letter-ink', scene)
  ink.diffuseTexture = paperTexture(scene, ['My dear Pembroke,', '', 'I have decided. The new will', 'is to be signed tonight, before', 'the household is any the wiser.', 'Burn the old one. Tell no one,', 'least of all', ''])
  ink.specularColor = new Color3(0.04, 0.04, 0.035) // matt paper: no plastic shine
  ink.specularPower = 8
  letter.material = ink

  // Merge the static architecture, then rebuild the collider list from the merged meshes; every piece gets its zone
  // (hall stretch, library, or the walls between) so portal culling can hide what cannot be seen.
  const merged = mergeStatics(scene)
  tagZones(scene, before)
  const finalColliders = [...merged.filter((m) => m.checkCollisions), ...colliders.filter((m) => !m.isDisposed())]

  // Each small lamp lights only what is near it, so most surfaces shade fewer lights per pixel.
  const near = (m: AbstractMesh, centre: Vector3, radius: number) => {
    const b = m.getBoundingInfo().boundingBox
    return BoundingBox.IntersectsSphere(b.minimumWorld, b.maximumWorld, centre, radius)
  }
  lamp.includedOnlyMeshes = scene.meshes.filter((m) => near(m, lamp.position, 3.2))
  // The hall stretch has no window: no moonlight there (its walls need not cast for it, so the moon's shadow map holds
  // only the library and stays valid whether or not the hall is being drawn).
  moon.excludedMeshes = scene.meshes.filter((m) => m.metadata?.zone === 'hall')

  if (shadows) {
    shadows.filteringQuality = quality.shadows >= 2048 ? ShadowGenerator.QUALITY_MEDIUM : ShadowGenerator.QUALITY_LOW
    for (const mesh of merged) {
      // Not floors or the rug. The ceiling does cast: without it the moon shone through the roof onto the walls, and
      // the window wall's shadow drew a hard diagonal across them. Now moonlight comes in only through the panes.
      if (!/parquet|carpet/.test(mesh.name) && mesh.metadata.zone !== 'hall') shadows.addShadowCaster(mesh)
    }
    for (const mesh of [...desk.meshes, ...armchair.meshes, ...sofa.meshes, ...cabinet.meshes, ...rocker.meshes,
      hallDoor.slab, studyDoor.slab, drawerBox]) {
      shadows.addShadowCaster(mesh)
    }
  }
  // The lamps' shadows (only with shadows on in the quality preset): the chandelier's soft and hardening at contact;
  // the lantern's on a cube map (point light: Babylon softens those by Poisson sampling). Both drawn once, and again
  // only while a door or drawer moves (the runtime's shadow maps).
  const lampShadows: ShadowGenerator[] = []
  if (quality.shadows) {
    const furniture = [...desk.meshes, ...armchair.meshes, ...sofa.meshes, ...cabinet.meshes, ...rocker.meshes, ...table.meshes,
      hallDoor.slab, studyDoor.slab, drawerBox]
    const key = new ShadowGenerator(quality.shadows, chandelierKey)
    key.useContactHardeningShadow = true
    key.contactHardeningLightSizeUVRatio = 0.05
    key.filteringQuality = ShadowGenerator.QUALITY_MEDIUM
    key.bias = 0.0015
    key.getShadowMap()!.refreshRate = RenderTargetTexture.REFRESHRATE_RENDER_ONCE
    for (const mesh of merged) if (!/parquet|carpet|ceiling/.test(mesh.name) && mesh.metadata.zone !== 'hall') key.addShadowCaster(mesh)
    for (const mesh of furniture) key.addShadowCaster(mesh)
    lampShadows.push(key)
    const lantern = new ShadowGenerator(512, lamp)
    lantern.usePoissonSampling = true
    lantern.bias = 0.004
    lantern.getShadowMap()!.refreshRate = RenderTargetTexture.REFRESHRATE_RENDER_ONCE
    for (const mesh of [...desk.meshes, ...goblets.meshes, ...books.meshes, drawerBox, ...sofa.meshes, ...armchair.meshes]) lantern.addShadowCaster(mesh)
    lampShadows.push(lantern)
  }
  chandelierKey.excludedMeshes = scene.meshes.filter((m) => m.metadata?.zone === 'hall')
  // The hall's lights light only the hall (and the hall's faces of the walls it shares with the rooms).
  const inHall = scene.meshes.filter((m) => String(m.metadata?.zone ?? '').split('|').includes('hall'))
  hallLantern.includedOnlyMeshes = inHall
  for (const sconce of sconces) sconce.includedOnlyMeshes = inHall.filter((m) => near(m, sconce.position, 4))
  if (quality.shadows) {
    const hallShadows = new ShadowGenerator(1024, hallLantern)
    hallShadows.useContactHardeningShadow = true
    hallShadows.contactHardeningLightSizeUVRatio = 0.05
    hallShadows.filteringQuality = ShadowGenerator.QUALITY_MEDIUM
    hallShadows.bias = 0.002
    hallShadows.getShadowMap()!.refreshRate = RenderTargetTexture.REFRESHRATE_RENDER_ONCE
    for (const mesh of merged) if (/merged-hall/.test(mesh.name) && !/marble|carpet/.test(mesh.name)) hallShadows.addShadowCaster(mesh)
    hallShadows.addShadowCaster(clock)
    hallShadows.addShadowCaster(hallDoor.slab)
    lampShadows.push(hallShadows)
  }
  onProgress(0.95)

  return {
    spawn: new Vector3(-3.6, 0.02, -0.2),
    facing: Math.PI * 0.55,
    colliders: finalColliders,
    searchables,
    door: hallDoor,
    studyDoor,
    studyHallDoor,
    drawer: { box: drawerBox, closedZ: -1.7 },
    inspectables: [
      { id: 'unfinished_letter', grip: 'sheet', root: letterRoot, meshes: [letter], title: 'An unfinished letter',
        text: 'Written in a firm hand and abandoned mid-sentence. The ink on the last line is still fresh.' },
      { id: 'brass_goblets', root: goblets.root as unknown as TransformNode, meshes: goblets.meshes, title: 'Brass goblets',
        text: 'A pair of goblets. One has a faint sticky ring of port; the other is spotless, as if it was wiped.' },
    ],
    fire: { light: fireLight, position: firePosition },
    chandelier,
    chandelierKey,
    chandelierLamps: chandelierLamps ?? null,
    lampShadows,
    hall: { lantern: hallLantern, sconces },
    moon,
    sky,
    shadows,
  }
}
