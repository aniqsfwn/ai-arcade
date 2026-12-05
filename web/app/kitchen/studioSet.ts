// The Fridge Wars studio set, shared by the phase 2 prototype (/games/kitchen/prototype) and the game
// (/games/kitchen): the three-part light, the look (tone mapping, bloom, vignette), the dressing (dressing.ts), the
// station, the fridge with its hinged door, the food models and the bins' stand-ins.
import type { Scene } from '@babylonjs/core/scene'
import type { Camera } from '@babylonjs/core/Cameras/camera'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { PointLight } from '@babylonjs/core/Lights/pointLight'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import { HDRCubeTexture } from '@babylonjs/core/Materials/Textures/hdrCubeTexture'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { DefaultRenderingPipeline } from '@babylonjs/core/PostProcesses/RenderPipeline/Pipelines/defaultRenderingPipeline'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import '@babylonjs/loaders/glTF'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { VertexBuffer } from '@babylonjs/core/Buffers/buffer'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { InstancedMesh } from '@babylonjs/core/Meshes/instancedMesh'
import type { TransformNode } from '@babylonjs/core/Meshes/transformNode'
import type { Material } from '@babylonjs/core/Materials/material'
import type { Node } from '@babylonjs/core/node'
import { StandIns, dressStudio, type Dressing } from './dressing'

export const ASSETS = '/assets/kitchen/'
export const FRIDGE_X = -3.7
export const FRIDGE_Z = 0.2

export interface Shot {
  target: Vector3
  alpha: number
  beta: number
  radius: number
  /** Where the target sits across the picture, as a share of its width from the centre (-1/6: a third from the left). */
  screenX?: number
}

export const FILL: Record<string, string[]> = {
  slot_bin_0_0: ['peach'], slot_bin_0_1: ['corn'], slot_bin_0_2: ['cucumber'], slot_bin_0_3: ['carrot'],
  slot_bin_1_0: ['orange'], slot_bin_1_1: ['lemon'], slot_bin_1_2: ['tomato'], slot_bin_1_3: ['egg'],
  slot_crisper_0: ['tomato'], slot_crisper_1: ['carrot'],
}
// radius of a round food; for long foods, radius across and half length
export const FOOD_SIZE: Record<string, { r: number; half?: number }> = {
  orange: { r: 0.048 }, lemon: { r: 0.042 }, tomato: { r: 0.05 }, egg: { r: 0.032 }, peach: { r: 0.047 },
  corn: { r: 0.035, half: 0.1 }, cucumber: { r: 0.026, half: 0.11 }, carrot: { r: 0.028, half: 0.085 },
}
const CLEAR = new Set(['BinPlastic', 'ShelfGlass'])

/** Meshes can only be merged when they share one set of vertex attributes: give vertex colours (white) to the
 * parts that lack them, and drop any other attribute not every part has (tangents fall back to the shader's own). */
export function unifyAttributes(meshes: Mesh[]): void {
  const sets = meshes.map((m) => new Set(m.getVerticesDataKinds()))
  const all = new Set(sets.flatMap((set) => [...set]))
  for (const kind of all) {
    if (sets.every((set) => set.has(kind))) continue
    meshes.forEach((mesh, i) => {
      if (sets[i]!.has(kind)) {
        if (kind !== VertexBuffer.ColorKind) mesh.removeVerticesData(kind)
      } else if (kind === VertexBuffer.ColorKind) {
        mesh.setVerticesData(kind, new Array(mesh.getTotalVertices() * 4).fill(1))
      }
    })
  }
}

/** Ease in and out (cubic), for camera moves. */
export function ease(t: number): number {
  return t < 0.5 ? 4 * t * t * t : 1 - (-2 * t + 2) ** 3 / 2
}

/** The studio's lights and look; returns the key light's shadow generator. A three-part light that keeps
 * skin clean: a warm key from the front left above the camera (it casts the shadows), a soft fill from the right at
 * about a third of the key, a cool rim from behind, and a hemisphere ambient high enough that no face goes muddy.
 * The fridge has its own two small lamps inside. */
export function lightAndLook(scene: Scene, camera: Camera): ShadowGenerator {
  scene.clearColor = new Color4(0.08, 0.07, 0.12, 1)
  const env = new HDRCubeTexture(`${ASSETS}env/studio.hdr`, scene, 256, false, true, false, true)
  scene.environmentTexture = env
  scene.environmentIntensity = 0.55

  const ambient = new HemisphericLight('ambient', new Vector3(0, 1, 0.25), scene)
  ambient.intensity = 0.62
  ambient.diffuse = Color3.FromHexString('#FFF1E2')
  ambient.groundColor = Color3.FromHexString('#8A6248')
  ambient.specular = Color3.Black()

  // the camera looks back along -z, so the screen's left is the world's +x
  const key = new DirectionalLight('key', new Vector3(-0.42, -0.78, -0.62), scene)
  key.position = new Vector3(5, 8, 7)
  key.intensity = 2.0
  key.diffuse = Color3.FromHexString('#FFE6C4')
  // soft shadows that harden where they touch (percentage-closer soft shadows): room for them on the target PC
  const shadows = new ShadowGenerator(4096, key)
  shadows.useContactHardeningShadow = true
  shadows.contactHardeningLightSizeUVRatio = 0.03
  shadows.filteringQuality = ShadowGenerator.QUALITY_HIGH
  shadows.bias = 0.0008
  shadows.normalBias = 0.015
  shadows.darkness = 0.3

  const fill = new DirectionalLight('fill', new Vector3(0.75, -0.3, -0.55), scene)
  fill.intensity = 0.7
  fill.diffuse = Color3.FromHexString('#F4F0FF')
  fill.specular = Color3.Black()

  const rim = new DirectionalLight('rim', new Vector3(0.15, -0.45, 0.88), scene)
  rim.intensity = 1.3
  rim.diffuse = Color3.FromHexString('#9CC8FF')
  rim.specular = Color3.FromHexString('#9CC8FF').scale(0.5)

  // the fridge interior: bright and high-key, but filled from the front so nothing burns out
  const fridgeLamp = new PointLight('fridge_lamp', new Vector3(FRIDGE_X, 1.65, FRIDGE_Z + 0.25), scene)
  fridgeLamp.intensity = 0.9
  fridgeLamp.diffuse = Color3.FromHexString('#F4F7FF')
  fridgeLamp.specular = Color3.FromHexString('#F4F7FF').scale(0.3)
  fridgeLamp.range = 1.3
  const fridgeFill = new PointLight('fridge_fill', new Vector3(FRIDGE_X + 0.1, 1.3, FRIDGE_Z + 1.4), scene)
  fridgeFill.intensity = 1.2
  fridgeFill.diffuse = Color3.FromHexString('#FFF6EA')
  fridgeFill.specular = Color3.Black()
  fridgeFill.range = 2.6

  const ip = scene.imageProcessingConfiguration
  ip.toneMappingEnabled = true
  ip.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES
  ip.exposure = 1.0
  ip.contrast = 1.08

  const pipeline = new DefaultRenderingPipeline('look', true, scene, [camera])
  pipeline.samples = 4
  pipeline.fxaaEnabled = true
  pipeline.bloomEnabled = true
  pipeline.bloomThreshold = 0.95
  pipeline.bloomWeight = 0.12
  pipeline.bloomKernel = 48
  pipeline.imageProcessing.vignetteEnabled = true
  pipeline.imageProcessing.vignetteWeight = 1.1
  pipeline.imageProcessing.vignetteColor = new Color4(0.14, 0.05, 0.1, 1)
  return shadows
}

/** The loaded set: the station, the fridge (body and door merged by material), the food models. */
export class StudioSet {
  readonly food = new Map<string, Mesh>()
  doorHinge: TransformNode | null = null
  /** The fridge's root node (its base on the floor), for squashing it when the door slams. */
  fridgeRoot: TransformNode | null = null
  /** The fridge's own meshes (body and door), for picking. */
  fridgeMeshes: AbstractMesh[] = []
  /** The chopping board on the worktop (world position), where picked food lands. */
  boardAt: Vector3 | null = null
  /** The food packed in the fridge's bins: it casts no shadow (it sits in the fridge's own), and the game hides it
   * while the door is shut, where nobody can see it. */
  readonly fridgeFood: InstancedMesh[] = []
  /** Simple coloured shapes for food without a model (the bins, the worktop). */
  standIns!: StandIns
  dressing!: Dressing

  constructor(private readonly scene: Scene, private readonly shadows: ShadowGenerator) {}

  async load(): Promise<void> {
    const scene = this.scene
    this.standIns = new StandIns(scene)
    this.dressing = await dressStudio(scene, this.shadows)
    const [station, food, fridge] = await Promise.all([
      ImportMeshAsync(`${ASSETS}station.glb`, scene),
      ImportMeshAsync(`${ASSETS}food.glb`, scene),
      ImportMeshAsync(`${ASSETS}fridge.glb`, scene),
    ])
    const fridgeRoot = fridge.meshes[0]!
    fridgeRoot.position = new Vector3(FRIDGE_X, 0, FRIDGE_Z)
    fridgeRoot.computeWorldMatrix(true)
    this.fridgeRoot = fridgeRoot
    this.doorHinge = (fridge.transformNodes.find((n) => n.name === 'fridge_door_hinge') ?? null) as TransformNode | null
    const clear = this.clearMaterial()
    for (const mesh of [...station.meshes, ...fridge.meshes]) {
      if (mesh.material && CLEAR.has(mesh.material.name)) mesh.material = clear
    }
    const board = station.transformNodes.find((n) => n.name === 'socket_board')
    if (board) {
      board.computeWorldMatrix(true)
      this.boardAt = board.getAbsolutePosition().clone()
    }
    // The amber bin's chrome dome stood right behind Montague in the judges' shot; it is left out
    for (const m of station.meshes.filter((m) => m.name.startsWith('bin_amber'))) m.dispose()
    // merge static parts by material: a few dozen draw calls instead of hundreds
    this.mergeByMaterial(station.meshes.filter((m) => !m.isDisposed() && m.getTotalVertices() > 0), null)
    const doorMeshes = fridge.meshes.filter((m) => m.getTotalVertices() > 0 && isUnder(m, this.doorHinge))
    const bodyMeshes = fridge.meshes.filter((m) => m.getTotalVertices() > 0 && !isUnder(m, this.doorHinge))
    this.fillFridge(fridge.transformNodes, food.meshes)
    this.fridgeMeshes = [...this.mergeByMaterial(bodyMeshes, null), ...this.mergeByMaterial(doorMeshes, this.doorHinge)]
    // seven lights in the scene: let every material use them all (the default is four)
    for (const material of scene.materials) {
      if (material instanceof PBRMaterial) material.maxSimultaneousLights = 8
    }
  }

  /** Let a mesh cast the key light's shadow. */
  castShadow(mesh: AbstractMesh): void {
    this.shadows.addShadowCaster(mesh, false)
  }

  /** An instance of a food model (enabled, taking shadows and by default casting them), or null when there is no
   * such model. */
  placeInstance(kind: string, position: Vector3, yaw: number, name: string, roll = 0, castShadow = true):
  InstancedMesh | null {
    const source = this.food.get(kind)
    if (!source) return null
    const inst = source.createInstance(name)
    inst.position = position
    inst.rotation.y = yaw
    inst.rotation.z = roll
    inst.setEnabled(true)
    if (castShadow) this.shadows.addShadowCaster(inst, false)
    return inst
  }

  private clearMaterial(): PBRMaterial {
    // clear plastic: barely there, a little reflection; the solid lime rims carry the shape
    const mat = new PBRMaterial('clear_plastic', this.scene)
    mat.albedoColor = Color3.FromHexString('#F2F8FF')
    mat.alpha = 0.1
    mat.metallic = 0
    mat.roughness = 0.06
    mat.environmentIntensity = 0.8
    mat.backFaceCulling = false
    mat.maxSimultaneousLights = 8
    return mat
  }

  private mergeByMaterial(meshes: AbstractMesh[], parent: TransformNode | null): Mesh[] {
    const groups = new Map<Material | null, Mesh[]>()
    for (const mesh of meshes) {
      if (!(mesh instanceof Mesh)) continue
      const list = groups.get(mesh.material) ?? []
      list.push(mesh)
      groups.set(mesh.material, list)
    }
    const out: Mesh[] = []
    for (const [material, list] of groups) {
      if (list.length > 1) unifyAttributes(list)
      const merged = list.length > 1 ? Mesh.MergeMeshes(list, true, true, undefined, false, false) : list[0]!
      if (!merged) continue
      merged.material = material
      const transparent = material !== null && (CLEAR.has(material.name) || material.name === 'clear_plastic')
      merged.receiveShadows = !transparent
      merged.isPickable = false                 // the game makes the fridge's own meshes pickable
      if (!transparent) this.shadows.addShadowCaster(merged, false)
      if (parent) merged.setParent(parent)
      out.push(merged)
    }
    return out
  }

  private loadFood(meshes: AbstractMesh[]): void {
    const byName = new Map<string, AbstractMesh[]>()
    for (const mesh of meshes) {
      const top = topFoodName(mesh)
      if (!top || mesh.getTotalVertices() === 0) continue
      byName.set(top, [...(byName.get(top) ?? []), mesh])
    }
    for (const [name, list] of byName) {
      unifyAttributes(list as Mesh[])
      const merged = Mesh.MergeMeshes(list as Mesh[], true, true, undefined, false, true)
      if (!merged) continue
      merged.name = `food_${name}`
      merged.receiveShadows = true
      merged.setEnabled(false)
      this.food.set(name, merged)
    }
    meshes[0]?.dispose(false, false)
  }

  private fillFridge(nodes: TransformNode[], foodMeshes: AbstractMesh[]): void {
    this.loadFood(foodMeshes)
    let seed = 7
    const random = () => ((seed = (seed * 16807) % 2147483647) / 2147483647)
    for (const node of nodes) {
      const kinds = FILL[node.name]
      if (!kinds) continue
      const extras = (node.metadata?.gltf?.extras ?? {}) as { size?: [number, number, number] }
      const [w, d] = extras.size ?? [0.16, 0.36, 0.15]
      node.computeWorldMatrix(true)
      const origin = node.getAbsolutePosition()
      const kind = kinds[0]!
      const size = FOOD_SIZE[kind] ?? { r: 0.045 }
      const long = size.half !== undefined
      // a packed bin: two layers, food filling about three quarters of the box
      const stepX = size.r * 1.85
      const stepZ = long ? size.half! * 1.9 : size.r * 1.85
      const cols = Math.max(1, Math.round(w / stepX))
      const rows = Math.max(1, Math.round(d / stepZ))
      for (let layer = 0; layer < 2; layer++) {
        const layerCols = layer === 0 ? cols : Math.max(1, cols - (long ? 0 : 1))
        const layerRows = layer === 0 ? rows : Math.max(1, rows - 1)
        for (let r = 0; r < layerRows; r++) {
          for (let c = 0; c < layerCols; c++) {
            const x = origin.x - (layerCols - 1) * stepX / 2 + c * stepX + (random() - 0.5) * 0.01
            const z = origin.z - (layerRows - 1) * stepZ / 2 + r * stepZ + (random() - 0.5) * 0.01
            const y = origin.y + size.r * (0.95 + layer * 1.6)
            const inst = this.placeInstance(kind, new Vector3(x, y, z), long ? Math.PI / 2 + (random() - 0.5) * 0.15
              : random() * Math.PI * 2, `${node.name}_${kind}_${layer}_${r}_${c}`, long ? (random() - 0.5) * 0.3 : 0,
            false)
            if (inst) this.fridgeFood.push(inst)
          }
        }
      }
    }
  }
}

function isUnder(node: Node, ancestor: Node | null): boolean {
  let current: Node | null = node.parent
  while (current) {
    if (current === ancestor) return true
    current = current.parent
  }
  return false
}

function topFoodName(mesh: AbstractMesh): string | null {
  let node: Node | null = mesh
  let name: string | null = null
  while (node) {
    const match = /^food_([a-z]+)$/.exec(node.name)
    if (match) name = match[1]!
    node = node.parent
  }
  return name
}
