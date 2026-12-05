// The victim's body where they fell: the model (art/blender/build_body.py), its landmarks (head, waistcoat pocket,
// cuffs, elbows on the posed body's surface), a low box the player aims at and cannot walk through, and the trace found
// in the cuff once the case engine reports it.
import type { Scene } from '@babylonjs/core/scene'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import type { Mesh } from '@babylonjs/core/Meshes/mesh'
import { CreateDecal } from '@babylonjs/core/Meshes/Builders/decalBuilder'
import { Ray } from '@babylonjs/core/Culling/ray'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { makeTrace, traceKind } from './evidence'
import { blocker } from './rooms/parts'
import { Detail, splitCopies } from './detail'

const BASE = '/assets/mansion/characters'
/** Space left between the body (fingertips included) and furniture it must not reach into. */
const CLEARANCE = 0.12

type Landmark = 'head' | 'pocket' | 'cuff_l' | 'cuff_r' | 'elbow_l' | 'elbow_r'

export interface Bounds { minX: number; maxX: number; minZ: number; maxZ: number }

export class Victim {
  private trace: TransformNode | null = null
  private wounds: Mesh[] = []
  private woundAt: Vector3 | null = null
  /** The lighter copies of the parts (detail.ts). */
  copies: AbstractMesh[] = []
  /** Which version is drawn: the lighter copy from 4.2 m, full again within 3.6 m (paired at load). */
  readonly detail = new Detail(() => this.root.position, 4.2, 3.6)

  private constructor(
    readonly root: TransformNode,
    private readonly model: AbstractMesh,
    readonly collider: Mesh,
    private readonly meshes: AbstractMesh[],
    private readonly marks: Record<Landmark, TransformNode>,
    private readonly scene: Scene,
  ) {}

  /**
   * Loads the body (a woman's or a man's), lays it at `place` and then slides it along x, if needed, so no part of it
   * reaches into the furniture in `keepClear` (the bookshelves along a wall).
   */
  static async load(scene: Scene, female: boolean, place: { x: number; z: number; yaw: number },
                    keepClear: AbstractMesh[]): Promise<Victim> {
    const id = female ? 'victim_female' : 'victim_male'
    const [result, landmarks] = await Promise.all([
      ImportMeshAsync(`${BASE}/${id}.glb`, scene),
      fetch(`${BASE}/${id}.landmarks.json`).then((r) => r.json() as Promise<{ space: 'gltf'; points: Record<Landmark, [number, number, number]> }>),
    ])
    const root = new TransformNode('victim', scene)
    const gltfRoot = result.meshes[0]!
    gltfRoot.parent = root
    // Landmarks are in glTF space: under the loader's root node they get its handedness conversion, like the meshes.
    const marks = {} as Record<Landmark, TransformNode>
    for (const [name, [x, y, z]] of Object.entries(landmarks.points) as [Landmark, [number, number, number]][]) {
      const node = new TransformNode(`victim-${name}`, scene)
      node.parent = gltfRoot
      node.position.set(x, y, z)
      marks[name] = node
    }
    // The full parts, and their lighter copies for seeing the body from further away (detail.ts).
    const { parts, copies } = splitCopies(result.meshes.filter((m) => m.getTotalVertices() > 0))
    const meshes = parts
    for (const mesh of [...meshes, ...copies]) {
      mesh.isPickable = false
      mesh.receiveShadows = true
      // A skinned mesh's bounds do not follow its joints (the 3d-animation skill's rule): never culled by them.
      if (mesh.skeleton) mesh.alwaysSelectAsActiveMesh = true
      // Room for the examination light beside the room's own five.
      if (mesh.material && 'maxSimultaneousLights' in mesh.material) (mesh.material as { maxSimultaneousLights: number }).maxSimultaneousLights = 6
    }

    // The aim-and-collision box covers the torso and legs (not the outflung arms), in the body's own frame.
    const local = Victim.boundsOf(root, meshes)
    const collider = CreateBox('victim-hit', { width: 0.62, height: 0.32, depth: local.maxZ - local.minZ }, scene)
    collider.parent = root
    collider.position.set((local.minX + local.maxX) / 2, 0.16, (local.minZ + local.maxZ) / 2)
    collider.isVisible = false
    collider.checkCollisions = false // aimed at, not stood on: a taller box on the same footprint stops the detective
    collider.isPickable = true
    blocker(scene, 'victim-block', 0.62, local.maxZ - local.minZ, new Vector3(collider.position.x, 0, collider.position.z), root)

    root.position.set(place.x, 0, place.z)
    root.rotation.y = place.yaw
    const body = Victim.boundsOf(root, meshes)
    let shift = 0
    for (const obstacle of keepClear) {
      obstacle.computeWorldMatrix(true)
      const box = obstacle.getBoundingInfo().boundingBox
      const overlapsZ = box.minimumWorld.z < body.maxZ + CLEARANCE && box.maximumWorld.z > body.minZ - CLEARANCE
      if (!overlapsZ) continue
      if (box.centerWorld.x > place.x) shift = Math.min(shift, box.minimumWorld.x - CLEARANCE - body.maxX)
      else shift = Math.max(shift, box.maximumWorld.x + CLEARANCE - body.minX)
    }
    root.position.x += shift
    const victim = new Victim(root, gltfRoot, collider, meshes, marks, scene)
    victim.copies = copies
    victim.detail.pair(meshes, copies)
    return victim
  }

  /** World-space extent on the floor of the given meshes, after their parents' current transforms. */
  private static boundsOf(root: TransformNode, meshes: AbstractMesh[]): Bounds {
    root.computeWorldMatrix(true)
    const bounds = { minX: Infinity, maxX: -Infinity, minZ: Infinity, maxZ: -Infinity }
    for (const mesh of meshes) {
      mesh.computeWorldMatrix(true)
      const box = mesh.getBoundingInfo().boundingBox
      bounds.minX = Math.min(bounds.minX, box.minimumWorld.x)
      bounds.maxX = Math.max(bounds.maxX, box.maximumWorld.x)
      bounds.minZ = Math.min(bounds.minZ, box.minimumWorld.z)
      bounds.maxZ = Math.max(bounds.maxZ, box.maximumWorld.z)
    }
    return bounds
  }

  /** The body's meshes with the marks and the trace shown on it so far. */
  get allMeshes(): AbstractMesh[] {
    return [...this.meshes, ...this.wounds, ...(this.trace?.getChildMeshes() ?? [])]
  }

  /** The body's footprint as it lies now (for tests and the debug view). */
  get bounds(): Bounds {
    return Victim.boundsOf(this.root, this.meshes)
  }

  /** Where a landmark is in the room. */
  point(name: Landmark): Vector3 {
    this.root.computeWorldMatrix(true)
    this.model.computeWorldMatrix(true)
    return this.marks[name].computeWorldMatrix(true).getTranslation()
  }

  /** The cuff on the side towards the middle of the room, where the player kneels. */
  private get side(): 'l' | 'r' {
    const l = this.point('cuff_l')
    const r = this.point('cuff_r')
    return Math.hypot(l.x, l.z) < Math.hypot(r.x, r.z) ? 'l' : 'r'
  }

  /** What each examination looks at first: the head (0; then the wound, once read), the waistcoat pocket (1), the cuff (2). */
  focus(layer: number): Vector3 {
    if (layer <= 0) return this.point('head')
    if (layer === 1) return this.point('pocket')
    return this.point(`cuff_${this.side}`)
  }

  /** The height of the body's surface straight below (x, z) from above, or null if nothing is there. */
  /**
   * The middle of the bare throat: searching down the body from the face landmark (near the nose), the skin just
   * above where the collar begins. A fixed 20 cm put the mark half under the collar, where it could not be seen.
   */
  private throat(head: Vector3, up: Vector3): Vector3 {
    let collar = 0
    for (let t = 0.1; t <= 0.3; t += 0.005) {
      const p = head.subtract(up.scale(t))
      const top = new Ray(new Vector3(p.x, 1.5, p.z), Vector3.Down(), 2).intersectsMeshes(this.meshes as Mesh[])[0]
      if (top?.pickedMesh && !top.pickedMesh.name.toLowerCase().startsWith('human_hands')) {
        collar = t
        break
      }
    }
    return head.subtract(up.scale(collar ? collar - 0.025 : 0.175))
  }

  private surfaceAt(x: number, z: number, only?: (mesh: AbstractMesh) => boolean): number | null {
    const ray = new Ray(new Vector3(x, 1.5, z), Vector3.Down(), 2)
    const hits = ray.intersectsMeshes(this.meshes.filter((m) => !only || only(m)) as Mesh[])
    return hits[0]?.pickedPoint?.y ?? null
  }

  /**
   * Puts the found trace where the sleeve ends, lying across the wrist (so even a black hairpin shows against the
   * skin), resting on whatever is there. `clueText` is the clue the player was shown.
   */
  showTrace(clueText: string) {
    if (this.trace) return
    const kind = traceKind(clueText)
    if (!kind) return
    const side = this.side
    const cuff = this.point(`cuff_${side}`)
    const elbow = this.point(`elbow_${side}`)
    const along = new Vector3(elbow.x - cuff.x, 0, elbow.z - cuff.z).normalize()
    const spot = cuff.subtract(along.scale(0.035)) // just out of the cuff, on the back of the wrist
    this.trace = makeTrace(this.scene, kind)
    // Rest it on the highest point under its footprint, so it lies on a sloping hand instead of sinking into it.
    const heights = [[0, 0], [0.012, 0], [-0.012, 0], [0, 0.012], [0, -0.012]]
      .map(([dx, dz]) => this.surfaceAt(spot.x + dx!, spot.z + dz!))
      .filter((h): h is number => h !== null)
    this.trace.position.set(spot.x, (heights.length ? Math.max(...heights) : cuff.y) + 0.001, spot.z)
    // The trace's +X across the forearm (Babylon's rotation.y turns +X to (cos, 0, -sin)).
    this.trace.rotation.y = Math.atan2(-along.z, along.x) + Math.PI / 2
  }

  get traceShown(): boolean {
    return this.trace !== null
  }

  /** The trace is shown and its shaders are ready, so it is actually drawn. */
  get traceReady(): boolean {
    return this.trace !== null && this.trace.getChildMeshes().every((mesh) => mesh.isReady(true))
  }

  /**
   * Marks the wound the first examination describes (blood, a bruise, a ligature mark) where it is, and returns that
   * place for the detective to look at; null when nothing shows (poison). The wound is read from the clue text the
   * player was shown, so the body never shows more than the player has been told.
   */
  showWound(clueText: string): Vector3 | null {
    if (this.wounds.length) return this.woundAt
    const wound = woundFrom(clueText)
    if (!wound) return null
    const head = this.point('head')
    const pocket = this.point('pocket')
    const up = new Vector3(head.x - pocket.x, 0, head.z - pocket.z).normalize() // along the body towards the head
    const place = {
      chest: pocket.add(up.scale(0.13)),
      temple: head.add(up.scale(0.05)),
      crown: head.add(up.scale(0.1)),
      throat: this.throat(head, up),
    }[wound.at]
    const normal = wound.at === 'crown' ? up.add(new Vector3(0, 1.4, 0)).normalize() : Vector3.Up()
    const onSuit = wound.at === 'chest'
    const targets = this.meshes.filter((m) => {
      const name = m.name.toLowerCase()
      return onSuit ? name.includes('suit') : name.startsWith('human_hands') || /short|bob|hair/.test(name)
    }) as Mesh[]
    const top = this.surfaceAt(place.x, place.z, (m) => targets.includes(m as Mesh)) ?? place.y
    const position = new Vector3(place.x, top, place.z)
    const angle = Math.atan2(up.x, up.z)
    const material = woundMaterial(this.scene, wound.look)
    for (const target of targets) {
      const decal = CreateDecal(`wound-${wound.at}`, target, {
        position, normal, angle, size: new Vector3(wound.size[0], wound.size[1], 0.14),
      })
      decal.material = material
      decal.isPickable = false
      this.wounds.push(decal)
    }
    this.woundAt = position
    return position
  }
}

type WoundLook = 'blood' | 'bruise'
interface Wound { at: 'chest' | 'temple' | 'crown' | 'throat'; look: WoundLook; size: [number, number] }

/** What the first examination's words say can be seen on the body (data/WEAPONS "visible"), in order of precedence. */
function woundFrom(text: string): Wound | null {
  const t = text.toLowerCase()
  if (t.includes('soaked dark red')) return { at: 'chest', look: 'blood', size: [0.24, 0.2] }
  if (t.includes('stain spreads')) return { at: 'chest', look: 'blood', size: [0.11, 0.09] }
  // Sizes are [across the body, along it].
  if (t.includes('bloody line')) return { at: 'crown', look: 'blood', size: [0.13, 0.03] }
  if (t.includes('blood matted')) return { at: 'temple', look: 'blood', size: [0.08, 0.07] }
  if (t.includes('badly bruised')) return { at: 'temple', look: 'bruise', size: [0.08, 0.07] }
  if (t.includes('livid marks')) return { at: 'throat', look: 'bruise', size: [0.15, 0.06] } // a band, not a line
  return null
}

const woundMaterials = new WeakMap<Scene, Map<WoundLook, StandardMaterial>>()

/** A soft-edged blotch drawn once per look: dark dried blood, or a purple-brown bruise. */
function woundMaterial(scene: Scene, look: WoundLook): StandardMaterial {
  let made = woundMaterials.get(scene)
  if (!made) {
    made = new Map()
    woundMaterials.set(scene, made)
  }
  let material = made.get(look)
  if (!material) {
    const texture = new DynamicTexture(`wound-${look}`, { width: 256, height: 256 }, scene, true)
    const ctx = texture.getContext() as CanvasRenderingContext2D
    ctx.clearRect(0, 0, 256, 256)
    const [r, g, b] = look === 'blood' ? [58, 4, 6] : [72, 34, 70]
    for (let i = 0; i < 7; i += 1) { // a few overlapping soft spots make an irregular edge
      const x = 128 + Math.cos(i * 2.4) * 34 * (i % 3 === 0 ? 0 : 1)
      const y = 128 + Math.sin(i * 2.4) * 30 * (i % 3 === 0 ? 0 : 1)
      const spot = ctx.createRadialGradient(x, y, 4, x, y, 62 + (i % 2) * 18)
      spot.addColorStop(0, `rgba(${r},${g},${b},0.85)`)
      spot.addColorStop(0.6, `rgba(${r},${g},${b},0.45)`)
      spot.addColorStop(1, `rgba(${r},${g},${b},0)`)
      ctx.fillStyle = spot
      ctx.fillRect(0, 0, 256, 256)
    }
    texture.update()
    texture.hasAlpha = true
    material = new StandardMaterial(`wound-${look}`, scene)
    material.diffuseTexture = texture
    material.useAlphaFromDiffuseTexture = true
    material.specularColor = look === 'blood' ? new Color3(0.06, 0.02, 0.02) : Color3.Black() // dried: almost matte
    material.zOffset = -2
    material.backFaceCulling = false
    made.set(look, material)
  }
  return material
}

/** A tiny box per wound look, out of sight, so their shaders compile with the house; `done` once it is ready. */
export function warmUpWounds(scene: Scene): { meshes: Mesh[]; done: () => void } {
  const boxes = (['blood', 'bruise'] as WoundLook[]).map((look) => {
    const box = CreateBox(`warm-${look}`, { size: 0.01 }, scene)
    box.position.y = -20
    box.material = woundMaterial(scene, look)
    return box
  })
  return { meshes: boxes, done: () => { for (const box of boxes) box.dispose(false, false) } }
}
