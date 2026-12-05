// The studio's dressing for the show: a smaller floor, a back wall in two bold colours with the show's
// sign, one shelf of big simple props, the judges' table; simple stand-ins in each item's colour (round, long, jar,
// bottle, box, bunch) for food without a model of its own, so every pick puts something on the worktop; and soft
// contact shadows on the floor under the characters and the big pieces.
import type { Scene } from '@babylonjs/core/scene'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { InstancedMesh } from '@babylonjs/core/Meshes/instancedMesh'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreateSphere } from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import { CreateCapsule } from '@babylonjs/core/Meshes/Builders/capsuleBuilder'
import { CreateLathe } from '@babylonjs/core/Meshes/Builders/latheBuilder'
import { VertexBuffer } from '@babylonjs/core/Buffers/buffer'
import { VertexData } from '@babylonjs/core/Meshes/mesh.vertexData'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { CreatePlane } from '@babylonjs/core/Meshes/Builders/planeBuilder'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { Texture } from '@babylonjs/core/Materials/Textures/texture'
import type { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'

export type Shape = 'round' | 'long' | 'egg' | 'jar' | 'bottle' | 'box' | 'bunch'

/** How each fridge item without a food model stands in on the worktop: a shape in the item's colour. */
export const ITEM_LOOK: Record<string, [Shape, string]> = {
  'milk': ['bottle', '#F4F4EF'], 'orange-juice': ['bottle', '#F59A23'], 'ketchup': ['bottle', '#D7261E'],
  'soy-sauce': ['bottle', '#3B2418'], 'butter': ['box', '#F6D55C'], 'cheese': ['box', '#F2B233'],
  'yoghurt': ['jar', '#F7F3EA'], 'chicken': ['box', '#F2C3A6'], 'beef': ['box', '#B8352C'],
  'salmon': ['box', '#F4845F'], 'bacon': ['box', '#E8798A'], 'prawns': ['box', '#F79A7A'], 'tofu': ['box', '#F1EAD2'],
  'rice': ['jar', '#FAF7EE'], 'pasta': ['box', '#F2C75C'], 'bread': ['box', '#B9773A'],
  'peanut-butter': ['jar', '#A0632D'], 'pesto': ['jar', '#5C8F2E'], 'onion': ['round', '#9C5A7A'],
  'garlic': ['round', '#F1EADB'], 'potatoes': ['round', '#B98A52'], 'spinach': ['bunch', '#3C7A2E'],
  'mushrooms': ['round', '#D9C3A5'], 'pepper': ['round', '#D82E22'], 'chilli': ['long', '#E0291C'],
  'broccoli': ['bunch', '#3E8A35'], 'apples': ['round', '#D63A2F'], 'basil': ['bunch', '#3F9A3A'],
  'parsley': ['bunch', '#4FA83E'],
}
/** Base meshes for the stand-ins; each placement is an instance with its own colour (one draw call per shape). */
export class StandIns {
  private bases = new Map<Shape, Mesh>()

  constructor(scene: Scene) {
    const mat = new PBRMaterial('standin', scene)
    mat.albedoColor = Color3.White()
    mat.roughness = 0.55
    mat.metallic = 0
    mat.maxSimultaneousLights = 8
    // Chunky cartoon shapes with rounded edges, not plain blocks (each still one colour per instance)
    const lathe = (name: string, profile: [number, number][], tessellation = 24) =>
      CreateLathe(name, { shape: profile.map(([r, y]) => new Vector3(r, y, 0)), tessellation, cap: Mesh.NO_CAP,
        sideOrientation: Mesh.DOUBLESIDE }, scene)
    const make: Record<Shape, () => Mesh> = {
      round: () => {
        const body = CreateSphere('si_round_body', { diameter: 1, segments: 16 }, scene)
        body.scaling.set(1, 0.9, 1)
        const stalk = CreateCapsule('si_round_stalk', { radius: 0.06, height: 0.26, tessellation: 8 }, scene)
        stalk.position.y = 0.5
        stalk.rotation.z = 0.25
        return Mesh.MergeMeshes([body, stalk], true)!
      },
      egg: () => {
        const m = CreateSphere('si_egg', { diameter: 1, segments: 16 }, scene)
        m.scaling.set(0.78, 1, 0.78)
        m.bakeCurrentTransformIntoVertices()
        return m
      },
      long: () => CreateCapsule('si_long', { radius: 0.5, height: 3.2, tessellation: 16, subdivisions: 2,
        capSubdivisions: 6, orientation: new Vector3(1, 0, 0) }, scene),
      // a fat jar with rounded shoulders and a chunky lid band (0.6 of its height below and above the middle)
      jar: () => lathe('si_jar', [[0, -0.6], [0.42, -0.6], [0.5, -0.52], [0.52, 0.3], [0.46, 0.4], [0.47, 0.42],
        [0.53, 0.45], [0.53, 0.58], [0.48, 0.62], [0, 0.63]]),
      // a round-shouldered bottle with a neck and a cap
      bottle: () => lathe('si_bottle', [[0, -0.8], [0.44, -0.8], [0.5, -0.7], [0.5, 0.65], [0.42, 0.95],
        [0.22, 1.15], [0.2, 1.4], [0.26, 1.42], [0.26, 1.58], [0.2, 1.62], [0, 1.63]]),
      box: () => roundedBox(scene, 'si_box', 1.4, 0.7, 1, 0.3),
      bunch: () => {
        const parts = [[0, 0, 0], [0.35, 0.2, 0.1], [-0.3, 0.25, -0.1], [0.05, 0.45, 0.2]].map(([x, y, z], i) => {
          const leaf = CreateSphere(`si_bu${i}`, { diameter: 0.8, segments: 10 }, scene)
          leaf.position.set(x!, y!, z!)
          return leaf
        })
        const stem = CreateCapsule('si_bu_stem', { radius: 0.1, height: 0.7, tessellation: 8 }, scene)
        stem.position.y = -0.35
        return Mesh.MergeMeshes([...parts, stem], true)!
      },
    }
    for (const [shape, build] of Object.entries(make) as [Shape, () => Mesh][]) {
      const mesh = build()
      mesh.name = `standin_${shape}`
      mesh.material = mat
      mesh.registerInstancedBuffer('color', 4)
      mesh.instancedBuffers.color = new Color4(1, 1, 1, 1)
      mesh.receiveShadows = true
      mesh.isPickable = false
      mesh.setEnabled(false)
      this.bases.set(shape, mesh)
    }
  }

  /** A stand-in of `size` metres (its widest), resting on `at` (the bottom of the shape). */
  place(shape: Shape, colour: string, at: Vector3, size: number, yaw = 0, name = 'standin'): InstancedMesh {
    const inst = this.bases.get(shape)!.createInstance(name)
    const lift: Record<Shape, number> = { round: 0.5, egg: 0.5, long: 0.5, jar: 0.6, bottle: 0.8, box: 0.35,
      bunch: 0.4 }
    inst.position = at.add(new Vector3(0, size * lift[shape] * (shape === 'long' ? 1 / 3.2 : 1), 0))
    inst.scaling.setAll(shape === 'long' ? size / 3.2 : size)
    inst.rotation.y = yaw
    inst.instancedBuffers.color = Color4.FromHexString(`${colour}FF`)
    inst.isPickable = false
    inst.setEnabled(true)
    return inst
  }
}

/** A rounded box (a superellipsoid: a sphere pushed out towards its corners) of the given size; `round` from about 0.2
 * (nearly square edges) to 1 (a sphere). */
function roundedBox(scene: Scene, name: string, w: number, h: number, d: number, round: number): Mesh {
  const mesh = CreateSphere(name, { diameter: 1, segments: 14, updatable: true }, scene)
  const pos = mesh.getVerticesData(VertexBuffer.PositionKind)!
  const shape = (v: number) => Math.sign(v) * Math.abs(v) ** round
  for (let i = 0; i < pos.length; i += 3) {
    const len = Math.hypot(pos[i]!, pos[i + 1]!, pos[i + 2]!) || 1
    pos[i] = shape(pos[i]! / len) * w / 2
    pos[i + 1] = shape(pos[i + 1]! / len) * h / 2
    pos[i + 2] = shape(pos[i + 2]! / len) * d / 2
  }
  const normals: number[] = []
  VertexData.ComputeNormals(pos, mesh.getIndices()!, normals)
  mesh.updateVerticesData(VertexBuffer.PositionKind, pos)
  mesh.updateVerticesData(VertexBuffer.NormalKind, normals)
  mesh.refreshBoundingInfo()
  return mesh
}

function pbr(scene: Scene, name: string, hex: string, rough = 0.6, emissive?: string): PBRMaterial {
  const mat = new PBRMaterial(name, scene)
  mat.albedoColor = Color3.FromHexString(hex)
  mat.roughness = rough
  mat.metallic = 0
  mat.maxSimultaneousLights = 8
  if (emissive) mat.emissiveColor = Color3.FromHexString(emissive)
  return mat
}

/** The show's sign: the name in the display font, sunny yellow with a red outline on a dark rounded panel. */
async function sign(scene: Scene, text: string, width: number, height: number): Promise<Mesh> {
  try {
    await document.fonts.load('800 160px "Big Shoulders Display Variable"')
  } catch {
    // the system's narrow sans stands in
  }
  const tex = new DynamicTexture('sign_tex', { width: 1024, height: 256 }, scene, true)
  const ctx = tex.getContext() as CanvasRenderingContext2D
  ctx.fillStyle = '#2B1A1F'
  ctx.beginPath()
  ctx.roundRect(8, 8, 1008, 240, 60)
  ctx.fill()
  ctx.font = '800 170px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.lineWidth = 16
  ctx.strokeStyle = '#E2412E'
  ctx.strokeText(text, 512, 138)
  ctx.fillStyle = '#FFC83D'
  ctx.fillText(text, 512, 138)
  tex.update()
  tex.hasAlpha = true
  const mat = new PBRMaterial('sign_mat', scene)
  mat.albedoTexture = tex
  mat.emissiveTexture = tex
  mat.emissiveColor = new Color3(0.9, 0.9, 0.9)
  mat.useAlphaFromAlbedoTexture = true
  mat.roughness = 0.5
  mat.metallic = 0
  const plane = CreatePlane('show_sign', { width, height }, scene)
  plane.material = mat
  return plane
}

export interface Dressing {
  /** The judges' table's top centre (world) and the direction its judges face. */
  table: Vector3
  tableYaw: number
  /** The scoreboard beside the judges: blank until the critic scores. */
  showScore: (score: number | null, pass: number) => void
  /** Stand the scoreboard at `at` (its middle), its face turned towards `facing` (towards the judges'
   * camera, so it is never seen more than a little from the side). */
  placeScoreboard: (at: Vector3, facing: Vector3) => void
}

/** The judges stand on this riser behind their desk: their chests and hands clear the desk's top. */
export const RISER = 0.24

/** The scoreboard: a big dark panel on a post beside the judges' desk (not on the side wall, which no
 * camera on the judges sees from the front), the score in sunny yellow once it is given. Its face is lit by its own
 * glow and takes no shadow (the shadow map's grain showed as speckle along its top). */
async function scoreboard(scene: Scene): Promise<{ draw: (score: number | null, pass: number) => void,
  place: (at: Vector3, facing: Vector3) => void }> {
  const tex = new DynamicTexture('score_tex', { width: 768, height: 512 }, scene, true)
  const mat = new PBRMaterial('score_mat', scene)
  mat.albedoTexture = tex
  mat.emissiveTexture = tex
  mat.emissiveColor = new Color3(0.85, 0.85, 0.85)
  mat.roughness = 0.5
  mat.metallic = 0
  const holder = new TransformNode('scoreboard_holder', scene)
  const board = CreatePlane('scoreboard', { width: 1.5, height: 1.0 }, scene)
  board.parent = holder
  board.position.z = -0.04
  board.material = mat
  board.receiveShadows = false
  const frame = CreateBox('scoreboard_frame', { width: 1.62, height: 1.12, depth: 0.06 }, scene)
  frame.parent = holder
  frame.material = pbr(scene, 'score_frame_mat', '#FFC83D', 0.4)
  const post = CreateCylinder('scoreboard_post', { diameter: 0.09, height: 1.0, tessellation: 16 }, scene)
  post.parent = holder
  post.position.y = -1.05
  post.material = pbr(scene, 'score_post_mat', '#2E9188', 0.5)
  const place = (at: Vector3, facing: Vector3) => {
    holder.position.copyFrom(at)
    // a plane shows its face towards -z: turn it so -z points along `facing` (to the camera), level
    holder.rotation.y = Math.atan2(-facing.x, -facing.z)
    const height = Math.max(0.1, at.y - 0.56)    // from the floor to the frame's bottom edge
    post.scaling.y = height
    post.position.y = -0.56 - height / 2
  }
  const draw = (score: number | null, pass: number) => {
    const ctx = tex.getContext() as CanvasRenderingContext2D
    ctx.fillStyle = '#1D1420'
    ctx.fillRect(0, 0, 768, 512)
    ctx.textAlign = 'center'
    ctx.textBaseline = 'middle'
    ctx.fillStyle = '#E2412E'
    ctx.font = '800 72px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
    ctx.fillText("TONIGHT'S SCORE", 384, 82)
    ctx.fillStyle = score === null ? '#5A4A55' : '#FFC83D'
    ctx.font = '800 250px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
    ctx.fillText(score === null ? '–' : `${score}`, 330, 300)
    ctx.font = '800 96px "Big Shoulders Display Variable", "Arial Narrow", sans-serif'
    ctx.fillText('/10', 560, 330)
    ctx.fillStyle = '#9FD8A8'
    ctx.font = '700 46px "Atkinson Hyperlegible Next Variable", sans-serif'
    ctx.fillText(`PASS MARK ${pass}`, 384, 462)
    tex.update()
  }
  draw(null, 7)
  return { draw, place }
}

/** The studio's floor, walls, sign, shelf and judges' table. */
export async function dressStudio(scene: Scene, shadows: ShadowGenerator): Promise<Dressing> {
  const floor = CreateGround('floor', { width: 11, height: 7 }, scene)
  floor.position.set(-0.4, 0, 0.9)
  const floorMat = pbr(scene, 'floor_mat', '#FFFFFF', 0.55)
  const planks = new Texture('/assets/kitchen/textures/floor_planks.png', scene)
  planks.uScale = 11 / 1.2
  planks.vScale = 7 / 1.2
  floorMat.albedoTexture = planks
  floorMat.environmentIntensity = 0.5
  floor.material = floorMat
  floor.receiveShadows = true

  // the back wall in two bold colours: deep teal-blue above, tomato red below, a sunny stripe between
  const back = -2.55
  const upper = CreatePlane('wall_upper', { width: 11, height: 3.4 }, scene)
  upper.position.set(-0.4, 1.6 + 1.7, back)
  upper.rotation.y = Math.PI
  upper.material = pbr(scene, 'wall_upper_mat', '#1F4E79', 0.85)
  const lower = CreatePlane('wall_lower', { width: 11, height: 1.6 }, scene)
  lower.position.set(-0.4, 0.8, back + 0.01)
  lower.rotation.y = Math.PI
  lower.material = pbr(scene, 'wall_lower_mat', '#D8402C', 0.8)
  const stripe = CreateBox('wall_stripe', { width: 11, height: 0.12, depth: 0.05 }, scene)
  stripe.position.set(-0.4, 1.62, back + 0.03)
  stripe.material = pbr(scene, 'wall_stripe_mat', '#FFC83D', 0.5, '#3A2A00')
  for (const x of [-5.9, 5.1]) {
    const side = CreatePlane('wall_side', { width: 7, height: 5, sideOrientation: Mesh.DOUBLESIDE }, scene)
    side.position.set(x, 2.5, 0.9)
    side.rotation.y = x < 0 ? -Math.PI / 2 : Math.PI / 2
    side.material = pbr(scene, 'wall_side_mat', '#2A2F4A', 0.9)
  }
  const show = await sign(scene, 'FRIDGE WARS', 3.6, 0.9)
  show.position.set(-0.2, 2.75, back + 0.06)
  show.rotation.y = Math.PI

  // one shelf of big simple props on the back wall, left of the sign (screen right of it): jars, a pan, bottles
  const shelf = CreateBox('prop_shelf', { width: 2.2, height: 0.08, depth: 0.32 }, scene)
  shelf.position.set(-3.2, 2.0, back + 0.18)
  shelf.material = pbr(scene, 'shelf_mat', '#7A4A2C', 0.7)
  const propColours = ['#FFC83D', '#E2412E', '#2E9188', '#F4F1EA', '#E0559B']
  const propMats = propColours.map((hex, i) => pbr(scene, `prop_mat_${i}`, hex, 0.45))
  const props: [string, number, number, number][] = [   // shape, x, size, colour
    ['jar', -4.1, 0.32, 0], ['bottle', -3.75, 0.42, 1], ['jar', -3.4, 0.26, 2], ['pot', -2.95, 0.36, 4],
    ['bottle', -2.5, 0.36, 3], ['jar', -2.2, 0.3, 1],
  ]
  for (const [kind, x, size, c] of props) {
    const mesh = kind === 'pot'
      ? CreateCylinder('prop_pot', { diameter: size * 1.3, height: size * 0.7, tessellation: 12 }, scene)
      : kind === 'bottle'
        ? CreateCylinder('prop_bottle', { diameterTop: size * 0.4, diameterBottom: size * 0.7, height: size * 1.4,
          tessellation: 10 }, scene)
        : CreateCylinder('prop_jar', { diameter: size, height: size * 1.1, tessellation: 12 }, scene)
    const h = kind === 'pot' ? size * 0.7 : kind === 'bottle' ? size * 1.4 : size * 1.1
    mesh.position.set(x, 2.04 + h / 2, back + 0.18)
    mesh.material = propMats[c]!
  }

  // the judges' table beyond the station's left end (screen left), turned towards the station and the camera
  const table = new Vector3(3.05, 0.82, 0.95)
  const tableYaw = -0.55
  const top = CreateBox('judges_top', { width: 1.9, height: 0.08, depth: 0.75 }, scene)
  top.position = table.clone()
  top.rotation.y = tableYaw
  top.material = pbr(scene, 'judges_top_mat', '#FFC83D', 0.45)
  const front = CreateBox('judges_front', { width: 1.86, height: 0.78, depth: 0.06 }, scene)
  front.parent = top
  front.position.set(0, -0.43, 0.33)
  front.material = pbr(scene, 'judges_front_mat', '#D8402C', 0.6)
  const label = await sign(scene, 'JUDGES', 1.3, 0.32)
  label.parent = top
  label.position.set(0, -0.13, 0.37)           // high on the front, clear of the caption bar
  label.rotation.y = Math.PI
  for (const m of [floor, upper, lower, stripe, top, front]) m.receiveShadows = true

  for (const m of [top, front, shelf]) shadows.addShadowCaster(m, false)
  contactShadow(scene, new Vector3(table.x, 0, table.z), 2.3, 1.1, tableYaw)
  // the judges' riser behind the desk, in the utensil purple, with a sunny edge
  const riser = CreateBox('judges_riser', { width: 1.9, height: RISER, depth: 0.75 }, scene)
  riser.parent = top
  riser.position.set(0, RISER / 2 - table.y, -0.62)
  riser.material = pbr(scene, 'judges_riser_mat', '#6B4C8F', 0.6)
  const edge = CreateBox('judges_riser_edge', { width: 1.92, height: 0.04, depth: 0.04 }, scene)
  edge.parent = riser
  edge.position.set(0, RISER / 2 - 0.02, 0.37)
  edge.material = pbr(scene, 'judges_riser_edge_mat', '#FFC83D', 0.45)
  riser.receiveShadows = true
  shadows.addShadowCaster(riser, false)
  dressSideWall(scene)
  const score = await scoreboard(scene)
  return { table, tableYaw, showScore: score.draw, placeScoreboard: score.place }
}

/** The big side wall behind the judges: three framed food posters in the show's colours,
 * each with a chunky food standing out of it (a tomato with its green star, a lemon, a carrot with leaves). */
function dressSideWall(scene: Scene): void {
  const x = 5.08
  const posters: [number, string, string][] = [[-1.55, '#FFC83D', 'tomato'], [0.05, '#2E9188', 'lemon'],
    [1.65, '#E2412E', 'carrot']]
  for (const [z, frameHex, food] of posters) {
    const frame = CreateBox(`poster_frame_${food}`, { width: 0.06, height: 1.3, depth: 1.1 }, scene)
    frame.position.set(x - 0.02, 2.35, z)
    frame.material = pbr(scene, `poster_frame_${food}_mat`, frameHex, 0.45)
    const panel = CreateBox(`poster_panel_${food}`, { width: 0.02, height: 1.08, depth: 0.88 }, scene)
    panel.position.set(x - 0.06, 2.35, z)
    panel.material = pbr(scene, `poster_panel_${food}_mat`, '#FBF1DC', 0.7)
    const at = new Vector3(x - 0.24, 2.35, z)
    if (food === 'tomato') {
      const fruit = CreateSphere('poster_tomato', { diameter: 0.5, segments: 20 }, scene)
      fruit.scaling.set(0.82, 0.9, 1)
      fruit.position = at
      fruit.material = pbr(scene, 'poster_tomato_mat', '#E8412C', 0.35)
      for (let i = 0; i < 5; i++) {
        const leaf = CreateCapsule(`poster_tomato_leaf_${i}`, { radius: 0.025, height: 0.2, tessellation: 8 }, scene)
        const a = (i / 5) * Math.PI * 2
        leaf.position = at.add(new Vector3(-0.05, 0.22, 0)).add(new Vector3(0, 0, Math.cos(a) * 0.07))
        leaf.rotation.set(Math.sin(a) * 0.9, 0, Math.PI / 2 + Math.cos(a) * 0.9)
        leaf.material = pbr(scene, 'poster_leaf_mat', '#3F9A3A', 0.5)
      }
    } else if (food === 'lemon') {
      const fruit = CreateSphere('poster_lemon', { diameter: 0.46, segments: 20 }, scene)
      fruit.scaling.set(0.8, 0.82, 1.25)
      fruit.position = at
      fruit.material = pbr(scene, 'poster_lemon_mat', '#F5D03B', 0.35)
      const tip = CreateSphere('poster_lemon_tip', { diameter: 0.09, segments: 10 }, scene)
      tip.position = at.add(new Vector3(0, 0, 0.29))
      tip.material = fruit.material
    } else {
      const root = CreateCylinder('poster_carrot', { diameterTop: 0.2, diameterBottom: 0.02, height: 0.72,
        tessellation: 18 }, scene)
      root.position = at
      root.rotation.x = 0.35
      root.material = pbr(scene, 'poster_carrot_mat', '#F28A1F', 0.45)
      for (let i = 0; i < 3; i++) {
        const leaf = CreateCapsule(`poster_carrot_leaf_${i}`, { radius: 0.03, height: 0.32, tessellation: 8 }, scene)
        leaf.position = at.add(new Vector3(0, 0.43, -0.13 + (i - 1) * 0.06))
        leaf.rotation.x = 0.35 + (i - 1) * 0.35
        leaf.material = pbr(scene, 'poster_leaf_mat_2', '#3F9A3A', 0.5)
      }
    }
  }
}

/** A soft dark pool on the floor where something stands: the grounding a shadow map's soft edge alone misses. */
export function contactShadow(scene: Scene, at: Vector3, width: number, depth: number, yaw = 0): Mesh {
  let tex = scene.getTextureByName('contact_tex') as DynamicTexture | null
  if (!tex) {
    tex = new DynamicTexture('contact_tex', { width: 128, height: 128 }, scene, true)
    const ctx = tex.getContext() as CanvasRenderingContext2D
    const g = ctx.createRadialGradient(64, 64, 4, 64, 64, 64)
    g.addColorStop(0, 'rgba(0,0,0,0.55)')
    g.addColorStop(0.55, 'rgba(0,0,0,0.25)')
    g.addColorStop(1, 'rgba(0,0,0,0)')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, 128, 128)
    tex.update()
    tex.hasAlpha = true
  }
  let mat = scene.getMaterialByName('contact_mat') as PBRMaterial | null
  if (!mat) {
    mat = new PBRMaterial('contact_mat', scene)
    mat.albedoColor = Color3.Black()
    mat.opacityTexture = tex
    mat.unlit = true
    mat.disableDepthWrite = true
  }
  const plane = CreateGround('contact_shadow', { width, height: depth }, scene)
  plane.position = at.add(new Vector3(0, 0.004, 0))
  plane.rotation.y = yaw
  plane.material = mat
  plane.isPickable = false
  return plane
}
