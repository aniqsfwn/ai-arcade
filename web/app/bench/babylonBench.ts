// Babylon.js version of the benchmark scene.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { UniversalCamera } from '@babylonjs/core/Cameras/universalCamera'
import { Vector3, Matrix, Quaternion } from '@babylonjs/core/Maths/math.vector'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { SpotLight } from '@babylonjs/core/Lights/spotLight'
import { PointLight } from '@babylonjs/core/Lights/pointLight'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import { CreateBox } from '@babylonjs/core/Meshes/Builders/boxBuilder'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { CreateCylinder } from '@babylonjs/core/Meshes/Builders/cylinderBuilder'
import { CreateTorusKnot } from '@babylonjs/core/Meshes/Builders/torusKnotBuilder'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import '@babylonjs/core/Meshes/thinInstanceMesh'
import { BOOKS, CANDLES, FrameRecorder, ROOM, books, gpuName, heapMB, props, proceduralTexture, walk, type BenchResult } from './spec'

export async function runBabylon(canvas: HTMLCanvasElement, startedAt: number): Promise<BenchResult> {
  const engine = new Engine(canvas, true, { preserveDrawingBuffer: false, stencil: true }, false)
  engine.setHardwareScalingLevel(1)
  const scene = new Scene(engine)
  scene.clearColor = new Color4(0.03, 0.04, 0.07, 1)
  scene.fogMode = Scene.FOGMODE_EXP2
  scene.fogDensity = 0.035
  scene.fogColor = new Color3(0.05, 0.06, 0.09)
  scene.imageProcessingConfiguration.toneMappingEnabled = true
  scene.imageProcessingConfiguration.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES

  const camera = new UniversalCamera('eye', new Vector3(0, 1.65, 0), scene)
  camera.fov = (70 * Math.PI) / 180
  camera.minZ = 0.05

  new HemisphericLight('sky', new Vector3(0, 1, 0), scene).intensity = 0.25
  const spot = new SpotLight('lamp', new Vector3(0, 3.9, 0), new Vector3(0.1, -1, 0.05), Math.PI / 2.2, 2, scene)
  spot.intensity = 60
  spot.diffuse = new Color3(1, 0.86, 0.68)
  const shadows = new ShadowGenerator(1024, spot)
  shadows.usePercentageCloserFiltering = true
  const candles = CANDLES.map(([x, y, z], i) => {
    const light = new PointLight(`candle${i}`, new Vector3(x, y + 0.25, z), scene)
    light.diffuse = new Color3(1, 0.62, 0.3)
    light.intensity = 3
    light.range = 6
    return light
  })

  const material = (name: string, texture?: HTMLCanvasElement, color?: [number, number, number], roughness = 0.8) => {
    const m = new PBRMaterial(name, scene)
    m.metallic = 0
    m.roughness = roughness
    m.maxSimultaneousLights = 8
    if (texture) {
      const dt = new DynamicTexture(`${name}-tex`, texture, scene, true)
      dt.update()
      m.albedoTexture = dt
    }
    if (color) m.albedoColor = new Color3(...color)
    return m
  }
  const plaster = material('plaster', proceduralTexture('plaster'))
  const planks = material('planks', proceduralTexture('planks'), undefined, 0.65)
  const wood = material('wood', undefined, [0.25, 0.14, 0.07], 0.6)

  const floor = CreateGround('floor', { width: ROOM.width, height: ROOM.depth }, scene)
  floor.material = planks
  floor.receiveShadows = true
  const ceiling = CreateGround('ceiling', { width: ROOM.width, height: ROOM.depth }, scene)
  ceiling.position.y = ROOM.height
  ceiling.rotation.x = Math.PI
  ceiling.material = plaster
  const walls = [
    { w: ROOM.width, x: 0, z: -ROOM.depth / 2, ry: 0 },
    { w: ROOM.width, x: 0, z: ROOM.depth / 2, ry: Math.PI },
    { w: ROOM.depth, x: -ROOM.width / 2, z: 0, ry: Math.PI / 2 },
    { w: ROOM.depth, x: ROOM.width / 2, z: 0, ry: -Math.PI / 2 },
  ]
  for (const [i, wall] of walls.entries()) {
    const mesh = CreateBox(`wall${i}`, { width: wall.w, height: ROOM.height, depth: 0.2 }, scene)
    mesh.position.set(wall.x, ROOM.height / 2, wall.z)
    mesh.rotation.y = wall.ry
    mesh.material = plaster
    mesh.receiveShadows = true
  }
  for (const side of [-1, 1]) {
    const shelf = CreateBox(`shelf${side}`, { width: 8.2, height: 3.4, depth: 0.35 }, scene)
    shelf.position.set(0, 1.7, side * (ROOM.depth / 2 - 0.3))
    shelf.material = wood
    shelf.receiveShadows = true
  }
  const desk = CreateBox('desk', { width: 2, height: 0.08, depth: 1 }, scene)
  desk.position.y = 0.78
  desk.material = wood
  shadows.addShadowCaster(desk)

  // 600 books as thin instances of one box, each with its own colour.
  const book = CreateBox('book', { size: 1 }, scene)
  const bookMat = new StandardMaterial('book', scene)
  bookMat.specularColor = new Color3(0.05, 0.05, 0.05)
  bookMat.maxSimultaneousLights = 8
  book.material = bookMat
  const matrices = new Float32Array(BOOKS * 16)
  const colors = new Float32Array(BOOKS * 4)
  books().forEach((b, i) => {
    Matrix.Compose(new Vector3(b.w, b.h, b.d), Quaternion.FromEulerAngles(0, b.ry, 0), new Vector3(b.x, b.y, b.z))
      .copyToArray(matrices, i * 16)
    colors.set([...b.color, 1], i * 4)
  })
  book.thinInstanceSetBuffer('matrix', matrices, 16)
  book.thinInstanceSetBuffer('color', colors, 4)
  shadows.addShadowCaster(book)

  const brass = material('brass', undefined, [0.7, 0.5, 0.2], 0.35)
  brass.metallic = 0.9
  const spinning = props().map((p, i) => {
    const knot = CreateTorusKnot(`prop${i}`, { radius: 1, tube: 0.3, radialSegments: 96, tubularSegments: 12 }, scene)
    knot.position.set(p.x, p.y, p.z)
    knot.scaling.setAll(p.scale)
    knot.material = brass
    shadows.addShadowCaster(knot)
    return knot
  })
  for (const [x, y, z] of CANDLES) {
    const candle = CreateCylinder('candle', { height: 0.25, diameter: 0.06 }, scene)
    candle.position.set(x, y, z)
    const flame = new StandardMaterial('flame', scene)
    flame.emissiveColor = new Color3(1, 0.7, 0.3)
    candle.material = flame
  }

  const instrumentation = new SceneInstrumentation(scene)
  instrumentation.captureFrameTime = true
  const recorder = new FrameRecorder()
  let startupMs = 0
  let t = 0
  engine.runRenderLoop(() => {
    const cpuStart = performance.now()
    t += engine.getDeltaTime() / 1000
    const pose = walk(t)
    camera.position.set(...pose.position)
    camera.setTarget(new Vector3(...pose.target))
    candles.forEach((light, i) => { light.intensity = 3 + Math.sin(t * 9 + i * 1.7) * 0.4 })
    spinning.forEach((mesh, i) => { if (i % 10 === 0) mesh.rotation.y += 0.01 })
    scene.render()
    if (!startupMs) startupMs = performance.now() - startedAt
    recorder.frame(performance.now() - cpuStart)
  })
  await recorder.done
  const summary = recorder.summary()
  const result: BenchResult = {
    engine: 'Babylon.js 9.38.1',
    startupMs: Math.round(startupMs),
    ...summary,
    drawCalls: instrumentation.drawCallsCounter.current,
    triangles: Math.round(scene.getActiveIndices() / 3),
    heapMB: heapMB(),
    gpu: gpuName(engine._gl),
    resolution: `${engine.getRenderWidth()}x${engine.getRenderHeight()}`,
  }
  engine.stopRenderLoop()
  scene.dispose()
  engine.dispose()
  return result
}
