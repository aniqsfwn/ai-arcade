// Fridge Wars cast bench (development only): the four characters side by side in one lit scene with shadows, either
// as built (every part its own mesh and material) or as merged at export (at most three meshes on one atlas
// material), to measure draw calls and frame time before and after the merge. Every motion is
// delta-time based.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { ArcRotateCamera } from '@babylonjs/core/Cameras/arcRotateCamera'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { ShadowGenerator } from '@babylonjs/core/Lights/Shadows/shadowGenerator'
import '@babylonjs/core/Lights/Shadows/shadowGeneratorSceneComponent'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { ImportMeshAsync } from '@babylonjs/core/Loading/sceneLoader'
import { SceneInstrumentation } from '@babylonjs/core/Instrumentation/sceneInstrumentation'
import { EngineInstrumentation } from '@babylonjs/core/Instrumentation/engineInstrumentation'
import '@babylonjs/core/Engines/Extensions/engine.query'
import '@babylonjs/core/Engines/AbstractEngine/abstractEngine.timeQuery'
import '@babylonjs/core/Morph/morphTargetManager'
import '@babylonjs/loaders/glTF'
import type { AbstractMesh } from '@babylonjs/core/Meshes/abstractMesh'
import { CAST, NO_SHADOW, castUrl, type CastSet } from './cast'


export interface BenchReport {
  set: CastSet
  meshes: number
  skinned: number
  materials: number
  drawCalls: number
  activeMeshes: number
  triangles: number
  vertices: number
  frames: number
  frameMs: number
  p95Ms: number
  fps: number
  cpuFrameMs: number
  cpuRenderMs: number
  gpuFrameMs: number | null
}

export class KitchenCastBench {
  readonly engine: Engine
  readonly scene: Scene
  private meshes: AbstractMesh[] = []
  private frameTimes: number[] = []
  private readonly sceneInst: SceneInstrumentation
  private readonly engineInst: EngineInstrumentation
  ready: Promise<void>

  constructor(canvas: HTMLCanvasElement, readonly set: CastSet) {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true, stencil: true, antialias: true })
    this.engine.setHardwareScalingLevel(1 / Math.min(window.devicePixelRatio || 1, 1.5))
    this.scene = new Scene(this.engine)
    this.scene.clearColor = new Color4(0.23, 0.16, 0.21, 1)
    const camera = new ArcRotateCamera('cam', Math.PI / 2 - 0.25, 1.32, 7.4, new Vector3(0, 0.95, 0), this.scene)
    camera.fov = 0.55
    camera.minZ = 0.05
    const fill = new HemisphericLight('fill', new Vector3(0, 1, 0.2), this.scene)
    fill.intensity = 0.55
    fill.groundColor = Color3.FromHexString('#6A4A3A')
    const key = new DirectionalLight('key', new Vector3(0.5, -1, -0.8), this.scene)
    key.position = new Vector3(-3, 6, 5)
    key.intensity = 2.2
    key.diffuse = Color3.FromHexString('#FFE8CC')
    const shadows = new ShadowGenerator(1024, key)
    shadows.usePercentageCloserFiltering = true
    shadows.darkness = 0.3
    const ip = this.scene.imageProcessingConfiguration
    ip.toneMappingEnabled = true
    ip.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES
    const floor = CreateGround('floor', { width: 10, height: 6 }, this.scene)
    const floorMat = new PBRMaterial('floor_mat', this.scene)
    floorMat.albedoColor = Color3.FromHexString('#8A5A36')
    floorMat.roughness = 0.7
    floorMat.metallic = 0
    floor.material = floorMat
    floor.receiveShadows = true
    this.sceneInst = new SceneInstrumentation(this.scene)
    this.sceneInst.captureFrameTime = true
    this.sceneInst.captureRenderTime = true
    this.engineInst = new EngineInstrumentation(this.engine)
    this.engineInst.captureGPUFrameTime = true
    this.ready = this.load(shadows)
    this.scene.onAfterRenderObservable.add(() => {
      this.frameTimes.push(this.engine.getDeltaTime())
      if (this.frameTimes.length > 1200) this.frameTimes.shift()
    })
    this.engine.runRenderLoop(() => this.scene.render())
  }

  private async load(shadows: ShadowGenerator): Promise<void> {
    const results = await Promise.all(CAST.map((who) => ImportMeshAsync(castUrl(this.set, who), this.scene)))
    results.forEach((result, i) => {
      result.meshes[0]!.position.x = 1.15 * (i - (CAST.length - 1) / 2)
      for (const mesh of result.meshes) {
        if (mesh.getTotalVertices() === 0) continue
        this.meshes.push(mesh)
        if (!NO_SHADOW.test(mesh.name)) shadows.addShadowCaster(mesh, false)
        // a skinned mesh is culled by its rest-pose bounds: keep it drawn when a pose moves it past them
        if (mesh.skeleton) mesh.alwaysSelectAsActiveMesh = true
      }
    })
    await this.scene.whenReadyAsync()
  }

  /** Frame statistics over the given seconds from now; the CPU and GPU times are the last second's averages.
   * The browser caps the frame rate at the display's (60 here), so frameMs is about 16.7 while there is room. */
  async measure(seconds: number): Promise<BenchReport> {
    this.frameTimes = []
    await new Promise((resolve) => setTimeout(resolve, seconds * 1000))
    const times = [...this.frameTimes]
    const sorted = [...times].sort((a, b) => a - b)
    const round = (x: number) => Math.round(x * 100) / 100
    const gpu = this.engineInst.gpuFrameTimeCounter
    return {
      set: this.set,
      meshes: this.meshes.length,
      skinned: this.meshes.filter((m) => m.skeleton).length,
      materials: new Set(this.meshes.flatMap((m) => m.material ? [m.material] : [])).size,
      drawCalls: this.sceneInst.drawCallsCounter.current,
      activeMeshes: this.scene.getActiveMeshes().length,
      triangles: Math.round(this.scene.getActiveIndices() / 3),
      vertices: this.scene.getTotalVertices(),
      frames: times.length,
      frameMs: round(times.reduce((a, b) => a + b, 0) / Math.max(1, times.length)),
      p95Ms: round(sorted[Math.floor(sorted.length * 0.95)] ?? 0),
      fps: Math.round(this.engine.getFps()),
      cpuFrameMs: round(this.sceneInst.frameTimeCounter.lastSecAverage),
      cpuRenderMs: round(this.sceneInst.renderTimeCounter.lastSecAverage),
      gpuFrameMs: gpu.count > 0 ? round(gpu.lastSecAverage * 1e-6) : null,      // the counter is in nanoseconds
    }
  }

  dispose(): void {
    this.engine.stopRenderLoop()
    this.scene.dispose()
    this.engine.dispose()
  }
}
