// Portal culling: the room the detective stands in is drawn as usual (Babylon culls what is outside the view). A room
// seen through an open doorway is drawn only where it shows through that doorway: its pieces are tested against the
// view narrowed to the doorway's outline on screen, and a room beyond a further open doorway against the overlap of
// both outlines. Everything else is hidden. Hiding keeps collisions (Babylon collides with hidden meshes, not with
// disabled ones), so a shared wall still stops the detective when the room on its far side is not drawn.
// People move between rooms and are always drawn by Babylon (their skinned bounds are unreliable): they are tested
// here with a box around where they stand, which also hides them when they are behind the camera.
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { Camera } from '@babylonjs/core/Cameras/camera'
import { BoundingInfo } from '@babylonjs/core/Culling/boundingInfo'
import { Frustum } from '@babylonjs/core/Maths/math.frustum'
import { Plane } from '@babylonjs/core/Maths/math.plane'
import { Matrix, Vector3 } from '@babylonjs/core/Maths/math.vector'
import { roomAt, type Room } from './rooms/parts'

export interface Portal {
  id: string
  between: [Room, Room]
  /** The doorway, thick enough to hold the detective standing in it. */
  min: Vector3
  max: Vector3
  /** Open enough to see through. */
  open: () => boolean
}

const ROOMS: Room[] = ['hall', 'library', 'study']

/** A part of the screen, in normalised device coordinates (-1 to 1). */
interface Rect { x0: number; x1: number; y0: number; y1: number }
const FULL: Rect = { x0: -1, x1: 1, y0: -1, y1: 1 }

export class Zones {
  /** Meshes drawn while any of their rooms is drawn (a wall between two rooms has both). */
  private readonly members = new Map<AbstractMesh, Room[]>()
  /** Things that move between rooms (a walking butler): their room and their box are asked for each frame. */
  private readonly movers: { meshes: AbstractMesh[]; room: () => Room; box: BoundingInfo; at: () => Vector3 }[] = []
  private readonly boxes: BoundingInfo[]
  private shown = new Map<Room, Plane[] | null>(ROOMS.map((r) => [r, null]))
  /** Off: every room is drawn whole (for comparisons and before the house is warmed up). */
  enabled = false

  constructor(private readonly portals: Portal[]) {
    this.boxes = portals.map((p) => new BoundingInfo(p.min, p.max))
  }

  /** Registers every mesh that has a zone and is drawn now (hit boxes and colliders are never drawn: left alone). */
  scan(meshes: AbstractMesh[]) {
    for (const mesh of meshes) {
      const zone: string | undefined = mesh.metadata?.zone
      // A person's lighter copy (detail.ts) is drawn in its part's place, so it follows the part: not registered.
      if (zone && mesh.isVisible && !mesh.metadata?.copy) this.add([mesh], zone)
    }
  }

  add(meshes: AbstractMesh[], zone: string) {
    const rooms = zone.split('|') as Room[]
    for (const mesh of meshes) if (mesh.isVisible) this.members.set(mesh, rooms)
  }

  /** A person: drawn when their room is, and their standing box (`size` wide and tall) is in view. */
  track(meshes: AbstractMesh[], room: () => Room, at: () => Vector3, size = { width: 0.9, height: 1.95 }) {
    const half = size.width / 2
    const box = new BoundingInfo(new Vector3(-half, 0, -half), new Vector3(half, size.height, half))
    this.movers.push({ meshes: meshes.filter((m) => m.isVisible), room, box, at })
  }

  /** Everything registered as belonging to `room` (a wall between two rooms counts for both). */
  membersOf(room: Room): AbstractMesh[] {
    return [...this.members].filter(([, rooms]) => rooms.includes(room)).map(([mesh]) => mesh)
  }

  /** The rooms being drawn. */
  get rooms(): Room[] {
    return ROOMS.filter((r) => this.shown.has(r))
  }

  isShown(room: Room) {
    return this.shown.has(room)
  }

  /** Drawn with all its pieces shown (the room the camera is in, or every room while culling is off). */
  isWhole(room: Room) {
    return this.shown.has(room) && this.shown.get(room) === null
  }

  /** Works out what can be seen from where the camera is and hides the rest. */
  update(camera: Camera) {
    const transform = camera.getTransformationMatrix()
    const full = Frustum.GetPlanes(transform)
    const here = roomAt(camera.globalPosition.x, camera.globalPosition.z)
    // Each room drawn, with the view it is seen through: null for the room the camera is in (drawn as usual).
    this.shown = this.enabled ? this.visibleFrom(here, transform, full) : new Map(ROOMS.map((r) => [r, null]))
    for (const [mesh, rooms] of this.members) {
      let visible = false
      for (const room of rooms) {
        if (!this.shown.has(room)) continue
        const planes = this.shown.get(room)
        if (!planes) {
          visible = true
          break
        }
        mesh.computeWorldMatrix()
        if (mesh.getBoundingInfo().isInFrustum(planes)) {
          visible = true
          break
        }
      }
      if (mesh.isVisible !== visible) mesh.isVisible = visible
    }
    for (const mover of this.movers) {
      const room = mover.room()
      let visible = this.shown.has(room)
      if (visible) {
        const at = mover.at()
        mover.box.update(Matrix.Translation(at.x, at.y, at.z))
        visible = mover.box.isInFrustum(this.shown.get(room) ?? full)
      }
      for (const mesh of mover.meshes) if (mesh.isVisible !== visible) mesh.isVisible = visible
    }
  }

  private visibleFrom(start: Room, transform: Matrix, full: Plane[]): Map<Room, Plane[] | null> {
    const seen = new Map<Room, Plane[] | null>([[start, null]])
    const queue: { room: Room; rect: Rect; planes: Plane[] }[] = [{ room: start, rect: FULL, planes: full }]
    while (queue.length) {
      const { room, rect, planes } = queue.shift()!
      this.portals.forEach((portal, i) => {
        if (!portal.between.includes(room) || !portal.open()) return
        const other = portal.between[0] === room ? portal.between[1] : portal.between[0]
        if (!this.boxes[i]!.isInFrustum(planes)) return
        const outline = this.outline(portal, transform, rect)
        if (!outline) return
        if (seen.has(other)) {
          // Seen through a second doorway as well (the hall, the library and the study join in a ring): one narrowed
          // view cannot hold both, so that room is drawn whole.
          seen.set(other, null)
          return
        }
        const narrowed = outline === rect && rect === FULL ? full : narrowPlanes(transform, outline, full)
        seen.set(other, narrowed === full ? null : narrowed)
        queue.push({ room: other, rect: outline, planes: narrowed })
      })
    }
    return seen
  }

  /**
   * The doorway's outline on screen, overlapped with `within`; `within` itself when the doorway reaches behind the eye
   * (standing in it), null when the overlap is empty.
   */
  private outline(portal: Portal, m: Matrix, within: Rect): Rect | null {
    const e = m.m
    let x0 = Infinity; let x1 = -Infinity; let y0 = Infinity; let y1 = -Infinity
    for (const x of [portal.min.x, portal.max.x]) {
      for (const y of [portal.min.y, portal.max.y]) {
        for (const z of [portal.min.z, portal.max.z]) {
          const w = x * e[3]! + y * e[7]! + z * e[11]! + e[15]!
          if (w < 0.05) return within
          const sx = (x * e[0]! + y * e[4]! + z * e[8]! + e[12]!) / w
          const sy = (x * e[1]! + y * e[5]! + z * e[9]! + e[13]!) / w
          x0 = Math.min(x0, sx); x1 = Math.max(x1, sx); y0 = Math.min(y0, sy); y1 = Math.max(y1, sy)
        }
      }
    }
    const rect = { x0: Math.max(x0, within.x0), x1: Math.min(x1, within.x1), y0: Math.max(y0, within.y0), y1: Math.min(y1, within.y1) }
    return rect.x0 < rect.x1 && rect.y0 < rect.y1 ? rect : null
  }
}

/** The view's planes with its four sides moved in to `rect` (near and far kept). Planes face inwards, as Babylon's. */
function narrowPlanes(transform: Matrix, rect: Rect, full: Plane[]): Plane[] {
  const e = transform.m
  const col = (i: number) => [e[i]!, e[i + 4]!, e[i + 8]!, e[i + 12]!] // the clip coordinate i of a point, as a plane
  const [cx, cy, cw] = [col(0), col(1), col(3)]
  const plane = (a: number[], b: number[], k: number, sign: 1 | -1) => {
    // sign 1: a - k b >= 0 (a >= k w); sign -1: k b - a >= 0 (a <= k w).
    const p = new Plane(sign * (a[0]! - k * b[0]!), sign * (a[1]! - k * b[1]!), sign * (a[2]! - k * b[2]!), sign * (a[3]! - k * b[3]!))
    p.normalize()
    return p
  }
  return [full[0]!, full[1]!, plane(cx, cw, rect.x0, 1), plane(cx, cw, rect.x1, -1), plane(cy, cw, rect.y1, -1), plane(cy, cw, rect.y0, 1)]
}
