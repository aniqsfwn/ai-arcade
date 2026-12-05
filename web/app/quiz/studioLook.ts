// The studio's look, for the target PC (i5-10400F, RTX 3060 12 GB,
// 2560 x 1440 at 165 Hz; the rule is 60 frames a second with the 60 cap in the busiest view and the 95th-percentile
// frame under 20 ms): soft shadows from the key light, a softly reflecting stage floor, a little bloom on the light
// strips, the lighting rig over the stage and a dim studio audience on tiers either side, seen as dark shapes with a
// cyan edge from the rim light. Nothing here flashes or pulses (the flashing rule: never more than three flashes a
// second over a quarter of the screen; there are none).
import type { Scene } from '@babylonjs/core/scene'
import type { Camera } from '@babylonjs/core/Cameras/camera'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import type { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { Mesh } from '@babylonjs/core/Meshes/mesh'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreateDisc } from '@babylonjs/core/Meshes/Builders/discBuilder'
import { CreateSphere } from '@babylonjs/core/Meshes/Builders/sphereBuilder'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { MirrorTexture } from '@babylonjs/core/Materials/Textures/mirrorTexture'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import { DefaultRenderingPipeline } from '@babylonjs/core/PostProcesses/RenderPipeline/Pipelines/defaultRenderingPipeline'
import '@babylonjs/core/PostProcesses/RenderPipeline/postProcessRenderPipelineManagerSceneComponent'
import '@babylonjs/core/Meshes/thinInstanceMesh'
import { Plane } from '@babylonjs/core/Maths/math.plane'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { Matrix, Quaternion, Vector3 } from '@babylonjs/core/Maths/math.vector'

export type StudioLook = { shadows: ShadowGenerator, mirror: MirrorTexture, pipeline: DefaultRenderingPipeline }

/** The layer of the set dressing only the wide shot sees (the audience and the lighting rig): in the tight question
 * and host shots, a long lens would make them big dark shapes and a tower a post through the frame, so those shots
 * keep the plain dark backdrop, as a broadcast frames a clean close shot. The cameras' masks are set in setShot. */
export const WIDE_ONLY = 0x10000000

export function dressStudio(scene: Scene, camera: Camera, set: {
  floor: Mesh, floorMaterial: PBRMaterial, key: DirectionalLight,
  casters: AbstractMesh[], receivers: AbstractMesh[], reflected: AbstractMesh[],
}): StudioLook {
  // soft shadows: percentage-closer filtering on a 2048 map from the key light, half dark, so faces stay readable
  const shadows = new ShadowGenerator(2048, set.key)
  shadows.usePercentageCloserFiltering = true
  shadows.filteringQuality = ShadowGenerator.QUALITY_MEDIUM
  shadows.bias = 0.002
  shadows.normalBias = 0.02
  shadows.darkness = 0.45
  set.key.autoCalcShadowZBounds = true
  for (const mesh of set.casters) shadows.addShadowCaster(mesh, false)
  for (const mesh of set.receivers) mesh.receiveShadows = true

  // the floor: a half-resolution mirror, blurred, kept faint (the floor stays a dark stage, not a mirror)
  const mirror = new MirrorTexture('floor_mirror', { ratio: 0.5 }, scene, true)
  mirror.mirrorPlane = new Plane(0, -1, 0, 0.0)
  mirror.renderList = set.reflected
  mirror.adaptiveBlurKernel = 28
  mirror.level = 0.5
  set.floorMaterial.reflectionTexture = mirror
  set.floorMaterial.roughness = 0.45

  // a little bloom on the bright strips and rings; colours and contrast left as the materials make them
  const pipeline = new DefaultRenderingPipeline('show', true, scene, [camera])
  pipeline.samples = 4 // the canvas's own antialiasing does not reach a post-processed frame
  pipeline.imageProcessingEnabled = false
  pipeline.fxaaEnabled = false
  pipeline.bloomEnabled = true
  pipeline.bloomThreshold = 0.62
  pipeline.bloomWeight = 0.28
  pipeline.bloomKernel = 48
  pipeline.bloomScale = 0.5

  lightingRig(scene)
  audience(scene)
  return { shadows, mirror, pipeline }
}

/** The lighting rig: a truss over the front of the stage, a truss high behind the arch on two towers at the sides
 * (the wide shot sees these), with lamps aimed at the stage: their lenses glow, they do not change. */
function lightingRig(scene: Scene): void {
  const metal = new PBRMaterial('truss', scene)
  metal.albedoColor = Color3.FromHexString('#3A3550').toLinearSpace()
  metal.metallic = 0.6
  metal.roughness = 0.45
  const beams: Mesh[] = []
  const beam = (from: Vector3, to: Vector3) => {
    const length = Vector3.Distance(from, to)
    const box = CreateBox('truss_beam', { width: 0.16, height: 0.16, depth: length }, scene)
    box.position = from.add(to).scale(0.5)
    box.lookAt(to)
    beams.push(box)
  }
  const front = { y: 5.0, z: -1.6 }
  const back = { y: 5.5, z: 4.9 }
  for (const y of [0, 0.32]) { // each truss is two beams, one above the other
    beam(new Vector3(-5.2, front.y + y, front.z), new Vector3(5.2, front.y + y, front.z))
    beam(new Vector3(-6.4, back.y + y, back.z), new Vector3(6.4, back.y + y, back.z))
  }
  for (const x of [-6.4, 6.4]) { // the towers, two uprights each
    beam(new Vector3(x - 0.16, 0, back.z), new Vector3(x - 0.16, back.y + 0.4, back.z))
    beam(new Vector3(x + 0.16, 0, back.z), new Vector3(x + 0.16, back.y + 0.4, back.z))
  }
  const truss = Mesh.MergeMeshes(beams, true)!
  truss.name = 'lighting_truss'
  truss.material = metal
  truss.isPickable = false
  truss.layerMask = WIDE_ONLY

  // lamps: a dark can with a glowing lens at its open end, each aimed at a point on the stage
  const can = CreateCylinder('lamp_can', { height: 0.34, diameterTop: 0.2, diameterBottom: 0.26, tessellation: 16 }, scene)
  can.material = metal
  const lens = CreateDisc('lamp_lens', { radius: 0.11, tessellation: 16 }, scene)
  lens.rotation.x = Math.PI / 2 // facing down the can's axis (local -y)
  lens.position.y = -0.18
  lens.bakeCurrentTransformIntoVertices()
  const lensMat = new StandardMaterial('lamp_lens', scene)
  lensMat.disableLighting = true
  lensMat.emissiveColor = Color3.FromHexString('#FFE9C8')
  lens.material = lensMat
  const matrices: number[] = []
  const lamps: { at: Vector3, aim: Vector3 }[] = []
  for (let i = 0; i < 9; i++) {
    const x = -4.4 + i * 1.1
    lamps.push({ at: new Vector3(x, front.y - 0.25, front.z), aim: new Vector3(x * 0.35, 1.2, 0.4) })
  }
  for (let i = 0; i < 9; i++) {
    const x = -5.6 + i * 1.4
    lamps.push({ at: new Vector3(x, back.y - 0.25, back.z), aim: new Vector3(x * 0.3, 1.0, -1.0) })
  }
  for (const x of [-6.4, 6.4]) { // three on each tower, aimed across the stage
    for (const y of [1.6, 2.9, 4.2]) lamps.push({ at: new Vector3(x * 0.96, y, back.z - 0.25), aim: new Vector3(-x * 0.2, 1.2, 0) })
  }
  const turn = new Quaternion()
  for (const lamp of lamps) {
    Quaternion.FromUnitVectorsToRef(new Vector3(0, -1, 0), lamp.aim.subtract(lamp.at).normalize(), turn)
    Matrix.Compose(Vector3.One(), turn, lamp.at).copyToArray(matrices, matrices.length)
  }
  const buffer = new Float32Array(matrices)
  can.thinInstanceSetBuffer('matrix', buffer, 16, true)
  lens.thinInstanceSetBuffer('matrix', buffer.slice(), 16, true)
  can.isPickable = false
  lens.isPickable = false
  can.layerMask = WIDE_ONLY
  lens.layerMask = WIDE_ONLY
}

/** A seated studio audience in rising rows either side of the stage, beyond its edge: one shape (a body and a head)
 * drawn many times as a flat dark silhouette against the backdrop; the tiers themselves are left in the dark. Seats
 * are jittered so the rows are not exact. */
function audience(scene: Scene): void {
  const body = CreateCylinder('audience_body', { height: 0.62, diameterTop: 0.34, diameterBottom: 0.44, tessellation: 12 }, scene)
  body.position.y = 0.31
  const head = CreateSphere('audience_head', { diameter: 0.25, segments: 8 }, scene)
  head.position.y = 0.78
  const person = Mesh.MergeMeshes([body, head], true)!
  person.name = 'audience'
  // flat and unlit, a little darker than the studio's backdrop: shapes against it, never lit people
  const dark = new StandardMaterial('audience', scene)
  dark.disableLighting = true
  dark.emissiveColor = Color3.FromHexString('#08060F')
  person.material = dark
  person.isPickable = false
  person.layerMask = WIDE_ONLY
  const matrices: number[] = []
  let seed = 7
  const jitter = () => {
    seed = (seed * 16807) % 2147483647
    return seed / 2147483647 - 0.5
  }
  for (const side of [-1, 1]) {
    for (let row = 0; row < 5; row++) {
      const radius = 7.9 + row * 0.85
      const floor = 0.35 + row * 0.42
      for (let seat = 0; seat < 13; seat++) {
        // from beside the stage's front edge round to behind its sides (angles from the stage's side axis)
        const a = (-4 + seat * 4.2 + row * 1.1) * (Math.PI / 180)
        const x = side * Math.cos(a) * radius + jitter() * 0.12
        const z = Math.sin(a) * radius + 0.6 + jitter() * 0.1
        const at = new Vector3(x, floor + 0.42, z) // seated: the body from the seat up
        const facing = Math.atan2(-x, -(z - 0.5)) // towards the stage centre
        const s = 0.92 + jitter() * 0.16
        Matrix.Compose(new Vector3(s, s, s), Quaternion.RotationYawPitchRoll(facing, 0, 0), at).copyToArray(matrices, matrices.length)
      }
    }
  }
  person.thinInstanceSetBuffer('matrix', new Float32Array(matrices), 16, true)
}
