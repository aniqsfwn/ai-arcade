// Building blocks shared by the rooms: boxes, walls with openings, loaded models, invisible colliders, merging the
// static architecture, and the zone each piece belongs to (for portal culling, zones.ts).
// Coordinates: x runs west (-) to east (+), z south (-) to north (+), y up; metres; the library's centre is the origin.
import type { Scene } from '@babylonjs/core/scene'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import type { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { Material } from '@babylonjs/core/Materials/material'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import { Vector3, Quaternion } from '@babylonjs/core/Maths/math.vector'
import '@babylonjs/loaders/glTF'

export const WALL = 0.2
/** Inner faces of the library's west and east walls: the main hall lies west of the first, the study east of the second. */
export const LIBRARY_X = { west: -4.5, east: 4.5 }
/**
 * Inner faces of the north walls: the library's and the study's. North of them runs the main hall's passage (the hall
 * is an L: a wide arm west of the library, and a passage along the north of the library and the study).
 */
export const NORTH = { library: 4, study: 2 }

/** Something small the detective picks up and turns over (runtime.ts); 'sheet' is held up in both hands to read. */
export interface Inspectable {
  id: string
  root: TransformNode
  meshes: AbstractMesh[]
  title: string
  text: string
  grip?: 'sheet'
}

/** The rooms built so far, west to east. */
export type Room = 'hall' | 'library' | 'study'

/**
 * The zone of a piece of the house from where its centre lies (x, and z for the hall's passage north of the rooms).
 * A wall between two rooms belongs to both ('library|study'): it must be drawn when either room is. A piece that
 * faces three rooms is given its zone where it is built (metadata.zone), which wins.
 */
export function zoneAt(x: number, z = 0): string {
  const e = 0.005
  if (x < LIBRARY_X.west - WALL - e) return 'hall'
  if (x <= LIBRARY_X.east + WALL + e) {
    // The library's column, with the hall's passage beyond its north wall.
    if (z > NORTH.library + WALL + e) return 'hall'
    if (z >= NORTH.library - e) return 'hall|library'
    if (x <= LIBRARY_X.west + e) return 'hall|library'
    if (x < LIBRARY_X.east - e) return 'library'
    return z > NORTH.study + WALL + e ? 'hall|library' : 'library|study'
  }
  if (z > NORTH.study + WALL + e) return 'hall'
  if (z >= NORTH.study - e) return 'hall|study'
  return 'study'
}

/** The room a point on the floor is in (the middle of a wall counts as the room on the far side of the doorway). */
export function roomAt(x: number, z = 0): Room {
  if (x < LIBRARY_X.west - WALL / 2) return 'hall'
  if (x <= LIBRARY_X.east + WALL / 2) return z > NORTH.library + WALL / 2 ? 'hall' : 'library'
  return z > NORTH.study + WALL / 2 ? 'hall' : 'study'
}

export function box(scene: Scene, name: string, size: [number, number, number], at: [number, number, number],
                    material: Material, collide = true): Mesh {
  const mesh = CreateBox(name, { width: size[0], height: size[1], depth: size[2] }, scene)
  mesh.position.set(...at)
  mesh.material = material
  mesh.checkCollisions = collide
  mesh.isPickable = collide
  mesh.receiveShadows = true
  mesh.metadata = { static: true } // merged with its neighbours after the room is built (fewer draw calls)
  return mesh
}

/**
 * Merges the static architecture built since the last merge into one mesh per material, collision flag and zone.
 * Hundreds of wall pieces, panels, rails and mullions become a few dozen draw calls; collisions and picking keep
 * working on the merged mesh.
 */
export function mergeStatics(scene: Scene): Mesh[] {
  const groups = new Map<string, Mesh[]>()
  for (const mesh of scene.meshes) {
    if (!(mesh instanceof Mesh) || !mesh.metadata?.static || mesh.metadata.merged || !mesh.material) continue
    mesh.computeWorldMatrix(true)
    const centre = mesh.getBoundingInfo().boundingBox.centerWorld
    const zone: string = mesh.metadata.zone ?? zoneAt(centre.x, centre.z)
    const key = `${zone}#${mesh.material.uniqueId}#${mesh.checkCollisions ? 1 : 0}`
    const list = groups.get(key) ?? []
    list.push(mesh)
    groups.set(key, list)
  }
  const merged: Mesh[] = []
  for (const [key, meshes] of groups) {
    const [zone, , collide] = key.split('#')
    const one = meshes.length === 1 ? meshes[0]! : Mesh.MergeMeshes(meshes, true, true, undefined, false, false)
    if (!one) continue
    one.name = `merged-${zone}-${one.material?.name ?? 'surface'}`
    one.checkCollisions = collide === '1'
    one.isPickable = collide === '1'
    one.receiveShadows = true
    one.metadata = { static: true, merged: true, zone }
    one.freezeWorldMatrix()
    merged.push(one)
  }
  return merged
}

/** A wall along x (south/north) or z (west/east) with rectangular openings cut as separate boxes. */
export function wall(scene: Scene, name: string, axis: 'x' | 'z', fixed: number, from: number, to: number,
                     openings: { a: number; b: number; bottom: number; top: number }[], material: Material, height: number): Mesh[] {
  const parts: Mesh[] = []
  const piece = (a: number, b: number, bottom: number, top: number) => {
    if (b - a < 0.01 || top - bottom < 0.01) return
    const size: [number, number, number] = axis === 'x' ? [b - a, top - bottom, WALL] : [WALL, top - bottom, b - a]
    const centre = (a + b) / 2
    const at: [number, number, number] = axis === 'x' ? [centre, (top + bottom) / 2, fixed] : [fixed, (top + bottom) / 2, centre]
    parts.push(box(scene, `${name}-${parts.length}`, size, at, material))
  }
  const sorted = [...openings].sort((p, q) => p.a - q.a)
  let cursor = from
  for (const o of sorted) {
    piece(cursor, o.a, 0, height)
    piece(o.a, o.b, 0, o.bottom)
    piece(o.a, o.b, o.top, height)
    cursor = o.b
  }
  piece(cursor, to, 0, height)
  return parts
}

export async function model(scene: Scene, file: string, at: [number, number, number], rotationY = 0, scale = 1) {
  const result = await ImportMeshAsync(`/assets/mansion/models/${file}.glb`, scene)
  const root = result.meshes[0]!
  root.position.set(...at)
  root.rotationQuaternion = Quaternion.FromEulerAngles(0, rotationY, 0)
  root.scaling.scaleInPlace(scale)
  for (const mesh of result.meshes) {
    mesh.isPickable = false
    mesh.receiveShadows = true
    if (mesh.material && 'maxSimultaneousLights' in mesh.material) (mesh.material as any).maxSimultaneousLights = 6
  }
  return { root, meshes: result.meshes.filter((m) => m.getTotalVertices() > 0) }
}

const BLOCK_HEIGHT = 1.9

/** An invisible box around a loaded model: it collides and is what the player aims at. */
export function collider(scene: Scene, name: string, meshes: AbstractMesh[], pad = 0.02): Mesh {
  let min = new Vector3(Infinity, Infinity, Infinity)
  let max = new Vector3(-Infinity, -Infinity, -Infinity)
  for (const mesh of meshes) {
    mesh.computeWorldMatrix(true)
    const b = mesh.getBoundingInfo().boundingBox
    min = Vector3.Minimize(min, b.minimumWorld)
    max = Vector3.Maximize(max, b.maximumWorld)
  }
  const size = max.subtract(min)
  // What the player aims at (search, inspect) is the piece's own box; what stops the detective is a taller box on the
  // same footprint. The collision ellipsoid slides up over anything low (it climbed the 35 cm table, then the sofa,
  // and stood there shaking as gravity and the collision fought each frame), so furniture blocks to head height.
  const hit = CreateBox(name, { width: size.x + pad, height: size.y + pad, depth: size.z + pad }, scene)
  hit.position = min.add(max).scale(0.5)
  hit.isVisible = false
  hit.checkCollisions = false
  hit.isPickable = true
  blocker(scene, `${name}-block`, size.x + pad, size.z + pad, new Vector3(hit.position.x, min.y, hit.position.z))
  return hit
}

/** An invisible box that only stops the detective walking: footprint as given, from `base` up to head height. */
export function blocker(scene: Scene, name: string, width: number, depth: number, base: Vector3, parent?: TransformNode): Mesh {
  const block = CreateBox(name, { width, height: BLOCK_HEIGHT, depth }, scene)
  block.position = base.add(new Vector3(0, BLOCK_HEIGHT / 2, 0))
  if (parent) block.parent = parent
  block.isVisible = false
  block.isPickable = false
  block.checkCollisions = true
  return block
}

/**
 * Gives every mesh made since `before` was taken its zone (from where its centre lies), unless it already has one.
 * Room builders call it last, so everything they made can be hidden with its room.
 */
export function tagZones(scene: Scene, before: Set<AbstractMesh>) {
  for (const mesh of scene.meshes) {
    if (before.has(mesh) || mesh.metadata?.zone) continue
    mesh.computeWorldMatrix(true)
    const centre = mesh.getBoundingInfo().boundingBox.centerWorld
    mesh.metadata = { ...(mesh.metadata ?? {}), zone: zoneAt(centre.x, centre.z) }
  }
}
