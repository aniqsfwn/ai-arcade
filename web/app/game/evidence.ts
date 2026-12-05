// Evidence the player finds, as small objects in the room: the trace caught in the victim's cuff and the weapon where it
// was hidden. Both are made here from simple shapes at real-world size (metres), so any case can show its own.
// They appear only once the case engine has reported the find; which one is chosen from text the player has already
// been shown (the clue's own words, or the weapon's id), so nothing here can reveal the solution.
import type { Scene } from '@babylonjs/core/scene'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreateSphere } from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import { CreateIcoSphere } from '@babylonjs/core/Meshes/Builders/icoSphereBuilder'
import { CreateLathe } from '@babylonjs/core/Meshes/Builders/latheBuilder'
import { CreateTorus } from '@babylonjs/core/Meshes/Builders/torusBuilder'
import { CreateTube } from '@babylonjs/core/Meshes/Builders/tubeBuilder'
import { CreateDisc } from '@babylonjs/core/Meshes/Builders/discBuilder'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import type { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { plain } from './materials'

type Part = Mesh

/** Materials shared by every prop of one scene, made on first use. */
class Palette {
  private made = new Map<string, PBRMaterial>()
  constructor(private readonly scene: Scene) {}

  get(name: string, color: [number, number, number], roughness: number, metallic = 0): PBRMaterial {
    let material = this.made.get(name)
    if (!material) {
      material = plain(this.scene, `evidence-${name}`, new Color3(...color), roughness, metallic)
      this.made.set(name, material)
    }
    return material
  }

  brass() { return this.get('brass', [0.88, 0.68, 0.34], 0.32, 0.8) } // as the butler's buttons (art/blender/costume.py)
  bronze() { return this.get('bronze', [0.24, 0.16, 0.09], 0.45, 0.8) } // dark statuary bronze, highlights from the lamp
  // Polished metal mirrors a dark room and goes nearly black; a little roughness lets it catch the lamp instead.
  silver() { return this.get('silver', [0.9, 0.9, 0.92], 0.4, 0.75) }
  steel() { return this.get('steel', [0.7, 0.71, 0.73], 0.38, 0.7) }
  iron() { return this.get('iron', [0.12, 0.12, 0.13], 0.55, 1) }
  wood() { return this.get('dark-wood', [0.18, 0.09, 0.05], 0.6) }

  /** A paper label with printed words, for tins and bottles. */
  label(name: string, lines: string[], ink: string, paper: string): PBRMaterial {
    let material = this.made.get(`label-${name}`)
    if (!material) {
      const texture = new DynamicTexture(`label-${name}`, { width: 512, height: 256 }, this.scene, true)
      const ctx = texture.getContext() as CanvasRenderingContext2D
      ctx.fillStyle = paper
      ctx.fillRect(0, 0, 512, 256)
      ctx.strokeStyle = ink
      ctx.lineWidth = 6
      ctx.strokeRect(18, 18, 476, 220)
      ctx.fillStyle = ink
      ctx.textAlign = 'center'
      ctx.translate(512, 0) // a cylinder's texture runs the other way round: draw mirrored so it reads correctly
      ctx.scale(-1, 1)
      lines.forEach((line, i) => {
        ctx.font = `${i === 0 ? 'bold 64' : '34'}px Georgia, serif`
        ctx.fillText(line, 256, 98 + i * 62)
      })
      texture.update()
      material = plain(this.scene, `evidence-label-${name}`, Color3.White(), 0.8)
      material.albedoTexture = texture
      this.made.set(`label-${name}`, material)
    }
    return material
  }

  /** White lace: a scalloped edge and small holes, drawn once and cut out with alpha. */
  lace(): PBRMaterial {
    let material = this.made.get('lace')
    if (!material) {
      const texture = new DynamicTexture('lace', { width: 256, height: 256 }, this.scene, true)
      const ctx = texture.getContext() as CanvasRenderingContext2D
      ctx.clearRect(0, 0, 256, 256)
      ctx.fillStyle = '#f4f1ea'
      ctx.fillRect(0, 0, 256, 200)
      for (let x = 0; x < 256; x += 32) {
        ctx.beginPath()
        ctx.arc(x + 16, 200, 16, 0, Math.PI)
        ctx.fill()
      }
      ctx.globalCompositeOperation = 'destination-out'
      for (let y = 30; y < 190; y += 28) {
        for (let x = (y / 28) % 2 ? 14 : 28; x < 256; x += 28) {
          ctx.beginPath()
          ctx.arc(x, y, 6, 0, Math.PI * 2)
          ctx.fill()
        }
      }
      texture.update()
      texture.hasAlpha = true
      material = plain(this.scene, 'evidence-lace', Color3.White(), 0.85)
      material.albedoTexture = texture
      material.useAlphaFromAlbedoTexture = true
      material.transparencyMode = 1 // alpha test: crisp holes, no sorting
      material.backFaceCulling = false
      this.made.set('lace', material)
    }
    return material
  }
}

const palettes = new WeakMap<Scene, Palette>()
function paletteOf(scene: Scene) {
  let palette = palettes.get(scene)
  if (!palette) {
    palette = new Palette(scene)
    palettes.set(scene, palette)
  }
  return palette
}

function group(scene: Scene, name: string, parts: Part[]): TransformNode {
  const root = new TransformNode(name, scene)
  for (const part of parts) {
    part.parent = root
    part.isPickable = false
    part.receiveShadows = true
  }
  return root
}

function at<T extends Mesh>(mesh: T, position: [number, number, number], rotation: [number, number, number] = [0, 0, 0]): T {
  mesh.position.set(...position)
  mesh.rotation.set(...rotation)
  return mesh
}

/** A lathe from (radius, height) pairs, standing on y = 0 along +Y. */
function turned(scene: Scene, name: string, profile: [number, number][], tessellation = 24) {
  return CreateLathe(name, { shape: profile.map(([r, y]) => new Vector3(r, y, 0)), tessellation, cap: Mesh.CAP_ALL }, scene)
}

// ---------------------------------------------------------------------------------------------------------------------
// The trace caught in the cuff. Built lying flat around the origin, its length along +X.

export const TRACE_KINDS = ['button', 'thread', 'cork', 'smear', 'ash', 'pearl', 'handkerchief', 'clay', 'hairpin', 'ink',
  'cufflink', 'lace'] as const
export type TraceKind = typeof TRACE_KINDS[number]

/** Which object the found trace is, from the words of the clue the player was shown (first match wins). */
export function traceKind(clueText: string): TraceKind | null {
  const item = (clueText.split('(')[0] ?? '').toLowerCase()
  const words: [string, TraceKind][] = [
    ['handkerchief', 'handkerchief'], ['cufflink', 'cufflink'], ['button', 'button'], ['thread', 'thread'],
    ['cork', 'cork'], ['flour', 'smear'], ['cigar', 'ash'], ['pearl', 'pearl'], ['clay', 'clay'], ['hairpin', 'hairpin'],
    ['ink', 'ink'], ['lace', 'lace'],
  ]
  return words.find(([word]) => item.includes(word))?.[1] ?? null
}

export function makeTrace(scene: Scene, kind: TraceKind): TransformNode {
  const p = paletteOf(scene)
  const name = `trace-${kind}`
  switch (kind) {
    case 'button': {
      const face = at(CreateCylinder(`${name}-face`, { diameter: 0.019, height: 0.003, tessellation: 20 }, scene), [0, 0.0015, 0])
      const crest = at(CreateCylinder(`${name}-crest`, { diameter: 0.01, height: 0.0012, tessellation: 12 }, scene), [0, 0.0035, 0])
      const shank = at(CreateTorus(`${name}-shank`, { diameter: 0.006, thickness: 0.0016, tessellation: 10 }, scene), [0.004, 0.001, 0], [0, 0, Math.PI / 2])
      for (const m of [face, crest, shank]) m.material = p.brass()
      return group(scene, name, [face, crest, shank])
    }
    case 'cufflink': {
      const face = at(CreateCylinder(`${name}-face`, { diameter: 0.016, height: 0.003, tessellation: 20 }, scene), [0, 0.0015, 0])
      face.scaling.z = 0.75
      const post = at(CreateCylinder(`${name}-post`, { diameter: 0.003, height: 0.012, tessellation: 8 }, scene), [0.008, 0.002, 0], [0, 0, Math.PI / 2])
      const bar = at(CreateBox(`${name}-bar`, { width: 0.003, height: 0.003, depth: 0.012 }, scene), [0.0145, 0.002, 0])
      for (const m of [face, post, bar]) m.material = p.silver()
      return group(scene, name, [face, post, bar])
    }
    case 'pearl': {
      const pearl = at(CreateSphere(name, { diameter: 0.009, segments: 16 }, scene), [0, 0.0045, 0])
      pearl.material = p.get('pearl', [0.93, 0.91, 0.86], 0.12)
      return group(scene, name, [pearl])
    }
    case 'cork': {
      const cork = at(CreateCylinder(name, { diameterTop: 0.011, diameterBottom: 0.0135, height: 0.016, tessellation: 16 }, scene), [0, 0.0062, 0], [0, 0, Math.PI / 2])
      cork.material = p.get('cork', [0.62, 0.45, 0.26], 0.9)
      const stain = at(CreateDisc(`${name}-stain`, { radius: 0.0056, tessellation: 16 }, scene), [-0.0081, 0.0062, 0], [0, Math.PI / 2, 0])
      stain.material = p.get('amber', [0.55, 0.28, 0.05], 0.4)
      return group(scene, name, [cork, stain])
    }
    case 'thread':
    case 'hairpin': {
      const path = kind === 'thread'
        ? Array.from({ length: 24 }, (_, i) => new Vector3(-0.035 + i * 0.003, 0.0012, Math.sin(i * 0.7) * 0.006))
        : [...Array.from({ length: 10 }, (_, i) => new Vector3(-0.03 + i * 0.006, 0.0018, 0.004)),
          ...Array.from({ length: 7 }, (_, i) => new Vector3(0.03 + Math.sin((i / 6) * Math.PI) * 0.004, 0.0018, 0.004 - (i / 6) * 0.008)),
          ...Array.from({ length: 10 }, (_, i) => new Vector3(0.03 - (i + 1) * 0.0058, 0.0018 + i * 0.0002, -0.004 - i * 0.0003))]
      const tube = CreateTube(name, { path, radius: kind === 'thread' ? 0.0007 : 0.0011, tessellation: 6, cap: Mesh.CAP_ALL }, scene)
      tube.material = kind === 'thread' ? p.get('emerald-silk', [0.05, 0.42, 0.22], 0.35) : p.get('jet', [0.02, 0.02, 0.025], 0.15, 0.2)
      return group(scene, name, [tube])
    }
    case 'smear':
    case 'ink': {
      const blot = at(CreateDisc(name, { radius: kind === 'smear' ? 0.022 : 0.014, tessellation: 9 }, scene), [0, 0.0008, 0], [Math.PI / 2, 0, 0])
      blot.scaling.set(1.35, 0.8, 1)
      blot.material = kind === 'smear' ? p.get('flour', [0.86, 0.83, 0.74], 0.95) : p.get('violet-ink', [0.24, 0.06, 0.36], 0.25)
      return group(scene, name, [blot])
    }
    case 'ash': {
      const parts: Mesh[] = []
      for (let i = 0; i < 5; i += 1) {
        const flake = at(CreateIcoSphere(`${name}-${i}`, { radius: 0.004 + (i % 2) * 0.002, subdivisions: 1 }, scene),
          [-0.012 + i * 0.006, 0.0015, (i % 3 - 1) * 0.004])
        flake.scaling.y = 0.35
        flake.material = p.get('ash', [0.42, 0.41, 0.39], 1)
        parts.push(flake)
      }
      const band = at(CreateTorus(`${name}-band`, { diameter: 0.014, thickness: 0.0035, tessellation: 16 }, scene), [0.014, 0.0018, 0.006])
      band.scaling.y = 0.5
      band.material = p.get('cigar-band', [0.62, 0.1, 0.08], 0.5)
      const gold = at(CreateTorus(`${name}-gold`, { diameter: 0.014, thickness: 0.0012, tessellation: 16 }, scene), [0.014, 0.0032, 0.006])
      gold.material = p.brass()
      return group(scene, name, [...parts, band, gold])
    }
    case 'clay': {
      const lump = at(CreateIcoSphere(name, { radius: 0.011, subdivisions: 2 }, scene), [0, 0.005, 0])
      lump.scaling.set(1.3, 0.55, 1)
      const positions = lump.getVerticesData('position')!
      for (let i = 0; i < positions.length; i += 3) {
        const wobble = 1 + Math.sin(positions[i]! * 900 + positions[i + 2]! * 700) * 0.18
        positions[i] = positions[i]! * wobble
        positions[i + 2] = positions[i + 2]! * wobble
      }
      lump.updateVerticesData('position', positions)
      lump.material = p.get('red-clay', [0.5, 0.2, 0.12], 0.95)
      return group(scene, name, [lump])
    }
    case 'handkerchief':
    case 'lace': {
      const size = kind === 'handkerchief' ? 0.075 : 0.045
      const cloth = at(CreateBox(name, { width: size, height: 0.0015, depth: size * (kind === 'lace' ? 0.55 : 0.8) }, scene), [0, 0.001, 0], [0, 0.35, 0.04])
      cloth.material = kind === 'handkerchief' ? p.get('lavender', [0.66, 0.6, 0.82], 0.9) : p.lace()
      const parts = [cloth]
      if (kind === 'handkerchief') {
        const edge = at(CreateBox(`${name}-edge`, { width: size + 0.01, height: 0.001, depth: size * 0.8 + 0.01 }, scene), [0, 0.0005, 0], [0, 0.35, 0.04])
        edge.material = p.lace()
        parts.push(edge)
      }
      return group(scene, name, parts)
    }
  }
}

// ---------------------------------------------------------------------------------------------------------------------
// Weapons, lying on their side where they were found. Built along +X with the lowest point on y = 0.

export function makeWeapon(scene: Scene, weaponId: string): TransformNode | null {
  const p = paletteOf(scene)
  const name = `weapon-${weaponId}`
  const lay = (mesh: Mesh, radius: number) => { mesh.rotation.z = -Math.PI / 2; mesh.position.y = radius; return mesh }
  switch (weaponId) {
    case 'candlestick': {
      const stick = turned(scene, name, [[0, 0], [0.055, 0], [0.056, 0.012], [0.03, 0.02], [0.016, 0.04], [0.012, 0.12],
        [0.02, 0.15], [0.011, 0.18], [0.011, 0.24], [0.034, 0.255], [0.036, 0.265], [0.014, 0.27], [0.012, 0.285], [0, 0.285]])
      stick.material = p.brass()
      lay(stick, 0.056)
      stick.rotation.y = 0.15
      return group(scene, name, [stick])
    }
    case 'poker': {
      const shaft = at(CreateCylinder(`${name}-shaft`, { diameter: 0.014, height: 0.72, tessellation: 12 }, scene), [0, 0.008, 0], [0, 0, Math.PI / 2])
      const handle = at(CreateTorus(`${name}-handle`, { diameter: 0.06, thickness: 0.012, tessellation: 20 }, scene), [-0.39, 0.007, 0])
      const hook = at(CreateCylinder(`${name}-hook`, { diameterTop: 0.003, diameterBottom: 0.012, height: 0.06, tessellation: 10 }, scene), [0.35, 0.008, 0.025], [Math.PI / 2, 0, 0])
      for (const m of [shaft, handle, hook]) m.material = p.iron()
      return group(scene, name, [shaft, handle, hook])
    }
    case 'bust': {
      // A small bronze bust of a bearded gentleman, standing on its turned socle where it was pushed (a bust reads by
      // its upright silhouette): shoulders, neck, head with swept-back hair, brow, nose, beard and ears; face towards +Z.
      const socle = turned(scene, `${name}-socle`, [[0, 0], [0.05, 0], [0.05, 0.012], [0.038, 0.02], [0.03, 0.05], [0.042, 0.062], [0.042, 0.07], [0, 0.07]], 24)
      const ellipsoid = (part: string, size: [number, number, number], position: [number, number, number]) => {
        const mesh = at(CreateSphere(`${name}-${part}`, { diameter: 1, segments: 20 }, scene), position)
        mesh.scaling.set(...size)
        return mesh
      }
      const shoulders = ellipsoid('shoulders', [0.2, 0.11, 0.1], [0, 0.12, 0])
      const neck = at(CreateCylinder(`${name}-neck`, { diameter: 0.05, height: 0.06, tessellation: 16 }, scene), [0, 0.19, 0])
      const head = ellipsoid('head', [0.095, 0.12, 0.11], [0, 0.255, 0])
      const hair = ellipsoid('hair', [0.1, 0.085, 0.1], [0, 0.285, -0.012])
      const brow = ellipsoid('brow', [0.07, 0.018, 0.025], [0, 0.275, 0.046])
      const nose = ellipsoid('nose', [0.016, 0.032, 0.026], [0, 0.255, 0.054])
      const beard = ellipsoid('beard', [0.07, 0.06, 0.05], [0, 0.22, 0.034])
      const ears = [-1, 1].map((side) => ellipsoid(`ear-${side}`, [0.012, 0.03, 0.022], [side * 0.048, 0.255, 0]))
      const parts = [socle, shoulders, neck, head, hair, brow, nose, beard, ...ears]
      for (const m of parts) m.material = p.bronze()
      return group(scene, name, parts)
    }
    case 'letter_opener': {
      const blade = at(CreateBox(`${name}-blade`, { width: 0.15, height: 0.003, depth: 0.017 }, scene), [0.075, 0.009, 0])
      const tip = at(CreateCylinder(`${name}-tip`, { diameterTop: 0, diameterBottom: 0.017, height: 0.03, tessellation: 3 }, scene), [0.165, 0.009, 0], [0, 0, -Math.PI / 2])
      tip.scaling.x = 0.18 // the blade's thickness (the cone's local x is world y once it lies along +X)
      const handle = turned(scene, `${name}-handle`, [[0, 0], [0.008, 0], [0.01, 0.02], [0.007, 0.05], [0.009, 0.075], [0.012, 0.085], [0, 0.09]], 16)
      lay(handle, 0.009)
      handle.position.x = -0.09
      for (const m of [blade, tip, handle]) m.material = p.silver()
      return group(scene, name, [blade, tip, handle])
    }
    case 'kitchen_knife': {
      const blade = at(CreateBox(`${name}-blade`, { width: 0.2, height: 0.0025, depth: 0.036 }, scene), [0.1, 0.012, 0.004])
      const tip = at(CreateCylinder(`${name}-tip`, { diameterTop: 0, diameterBottom: 0.036, height: 0.05, tessellation: 3 }, scene), [0.225, 0.012, 0.004], [0, 0, -Math.PI / 2])
      tip.scaling.x = 0.07
      const bolster = at(CreateBox(`${name}-bolster`, { width: 0.012, height: 0.02, depth: 0.03 }, scene), [-0.006, 0.012, 0])
      const handle = at(CreateBox(`${name}-handle`, { width: 0.115, height: 0.022, depth: 0.026 }, scene), [-0.07, 0.012, 0])
      blade.material = p.steel()
      tip.material = p.steel()
      bolster.material = p.steel()
      handle.material = p.wood()
      return group(scene, name, [blade, tip, bolster, handle])
    }
    case 'rat_poison': {
      const tin = lay(CreateCylinder(`${name}-tin`, { diameter: 0.075, height: 0.095, tessellation: 28 }, scene), 0.0375)
      tin.material = p.label('rat-poison', ['POISON', 'Rat Destroyer', 'contains ARSENIC'], '#7a1212', '#e8dcc0')
      const lid = lay(CreateCylinder(`${name}-lid`, { diameter: 0.078, height: 0.012, tessellation: 28 }, scene), 0.039)
      lid.position.x = 0.05
      lid.material = p.get('tin', [0.55, 0.55, 0.52], 0.4, 1)
      return group(scene, name, [tin, lid])
    }
    case 'laudanum': {
      const bottle = turned(scene, `${name}-bottle`, [[0, 0], [0.024, 0], [0.025, 0.07], [0.02, 0.085], [0.009, 0.095], [0.009, 0.112], [0, 0.112]])
      bottle.material = p.get('brown-glass', [0.24, 0.11, 0.04], 0.12)
      lay(bottle, 0.025)
      const label = lay(CreateCylinder(`${name}-label`, { diameter: 0.0515, height: 0.04, tessellation: 24 }, scene), 0.0258)
      label.position.x = 0.035
      label.material = p.label('laudanum', ['LAUDANUM', 'Tincture of opium', 'Not to be taken'], '#2b1b0e', '#efe6cf')
      const cork = lay(CreateCylinder(`${name}-cork`, { diameter: 0.016, height: 0.016, tessellation: 12 }, scene), 0.025)
      cork.position.x = 0.118
      cork.material = p.get('cork', [0.62, 0.45, 0.26], 0.9)
      return group(scene, name, [bottle, label, cork])
    }
    case 'curtain_cord': {
      const path = Array.from({ length: 60 }, (_, i) => {
        const t = (i / 59) * Math.PI * 2.4
        const r = 0.12 + i * 0.0018
        return new Vector3(Math.cos(t) * r, 0.01, Math.sin(t) * r * 0.75)
      })
      const cord = CreateTube(`${name}-cord`, { path, radius: 0.0095, tessellation: 10, cap: Mesh.CAP_ALL }, scene)
      cord.material = p.get('crimson-silk', [0.3, 0.025, 0.04], 0.75)
      const end = path[path.length - 1]!
      const tassel = at(CreateCylinder(`${name}-tassel`, { diameterTop: 0.02, diameterBottom: 0.05, height: 0.1, tessellation: 16 }, scene), [end.x + 0.05, 0.025, end.z], [0, 0, -Math.PI / 2])
      tassel.material = p.get('gold-thread', [0.75, 0.55, 0.2], 0.6, 0.6)
      return group(scene, name, [cord, tassel])
    }
    default:
      return null
  }
}

/**
 * Builds every weapon and trace once, out of sight under the floor, so their shaders compile while the house loads
 * (Babylon does not draw a mesh until its material is ready, so a find would otherwise appear a moment late). Call the
 * returned `done` after the scene is ready: it removes the copies and keeps the compiled materials. The copies' meshes
 * must be lit by the same lights as the real finds will be, or the real ones compile a different shader after all.
 */
export function warmUpEvidence(scene: Scene, weaponIds: readonly string[]): { meshes: Mesh[]; done: () => void } {
  const copies = [
    ...weaponIds.map((id) => makeWeapon(scene, id)).filter((n): n is TransformNode => n !== null),
    ...TRACE_KINDS.map((kind) => makeTrace(scene, kind)),
  ]
  for (const copy of copies) copy.position.y = -20
  return {
    meshes: copies.flatMap((copy) => copy.getChildMeshes() as Mesh[]),
    done: () => { for (const copy of copies) copy.dispose(false, false) },
  }
}
