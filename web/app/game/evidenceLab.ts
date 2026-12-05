// The evidence gallery (development only): every weapon and every trace the cases can produce, made by the same code as
// the game (evidence.ts), on a floor with 10 cm squares, so all of them can be reviewed at once rather than only the
// one a random case happens to pick. pages/lab/evidence.vue is hidden unless dev tools are on.
import { Engine } from '@babylonjs/core/Engines/engine'
import { Scene } from '@babylonjs/core/scene'
import { UniversalCamera } from '@babylonjs/core/Cameras/universalCamera'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { PointLight } from '@babylonjs/core/Lights/pointLight'
import { CreateGround } from '@babylonjs/core/Meshes/Builders/groundBuilder'
import { StandardMaterial } from '@babylonjs/core/Materials/standardMaterial'
import { DynamicTexture } from '@babylonjs/core/Materials/Textures/dynamicTexture'
import { Color3, Color4 } from '@babylonjs/core/Maths/math.color'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import { ImageProcessingConfiguration } from '@babylonjs/core/Materials/imageProcessingConfiguration'
import { makeTrace, makeWeapon, TRACE_KINDS } from './evidence'

export const WEAPON_IDS = ['candlestick', 'poker', 'bust', 'letter_opener', 'kitchen_knife', 'rat_poison', 'laudanum', 'curtain_cord'] as const

/** Camera presets: [position, target]. Weapons lie in two rows of four; the traces on a dark sleeve-coloured cloth. */
const VIEWS = {
  weapons: [[0.63, 1.05, -0.05], [0.63, 0, 0.8]],
  traces: [[0.15, 0.4, -0.22], [0.15, 0, 0.1]],
} as const
export type EvidenceView = keyof typeof VIEWS

export class EvidenceLab {
  readonly engine: Engine
  readonly scene: Scene
  readonly camera: UniversalCamera
  private readonly lamp: PointLight
  ready = false

  constructor(canvas: HTMLCanvasElement) {
    this.engine = new Engine(canvas, true, { preserveDrawingBuffer: true }, true)
    this.scene = new Scene(this.engine)
    this.scene.clearColor = new Color4(0.08, 0.07, 0.07, 1)
    this.scene.imageProcessingConfiguration.toneMappingEnabled = true
    this.scene.imageProcessingConfiguration.toneMappingType = ImageProcessingConfiguration.TONEMAPPING_ACES
    this.camera = new UniversalCamera('evidence', Vector3.Zero(), this.scene)
    this.camera.fov = 0.8
    this.camera.minZ = 0.01
    // Dim room light, like the library at night, and the examination lamp beside the eye, as in the game.
    const room = new HemisphericLight('room', new Vector3(0.2, 1, -0.3), this.scene)
    room.intensity = 0.35
    room.groundColor = new Color3(0.12, 0.1, 0.09)
    this.lamp = new PointLight('lamp', Vector3.Zero(), this.scene)
    this.lamp.intensity = 0.9
    this.lamp.range = 3
    this.lamp.diffuse = new Color3(1, 0.9, 0.78)
    this.floor()
    this.cloth()
  }

  /** A dark floor with 10 cm squares, for scale. */
  private floor() {
    const ground = CreateGround('floor', { width: 4, height: 4 }, this.scene)
    const texture = new DynamicTexture('grid', 800, this.scene, true)
    const g = texture.getContext() as CanvasRenderingContext2D
    g.fillStyle = '#4a3527'
    g.fillRect(0, 0, 800, 800)
    for (let i = 0; i <= 40; i++) {
      g.strokeStyle = i % 10 === 0 ? 'rgba(0,0,0,0.6)' : 'rgba(0,0,0,0.25)'
      g.lineWidth = i % 10 === 0 ? 3 : 1
      g.beginPath(); g.moveTo(i * 20, 0); g.lineTo(i * 20, 800); g.stroke()
      g.beginPath(); g.moveTo(0, i * 20); g.lineTo(800, i * 20); g.stroke()
    }
    texture.update()
    const material = new StandardMaterial('floor', this.scene)
    material.diffuseTexture = texture
    material.specularColor = Color3.Black()
    ground.material = material
  }

  /** A strip of black suiting (the victim's sleeve) for the traces to lie on. */
  private cloth() {
    const cloth = CreateGround('sleeve', { width: 0.5, height: 0.36 }, this.scene)
    cloth.position.set(0.15, 0.001, 0.1)
    const material = new StandardMaterial('sleeve', this.scene)
    material.diffuseColor = new Color3(0.03, 0.03, 0.035)
    material.specularColor = new Color3(0.05, 0.05, 0.05)
    cloth.material = material
  }

  async start() {
    WEAPON_IDS.forEach((id, i) => {
      const weapon = makeWeapon(this.scene, id)
      weapon?.position.set((i % 4) * 0.42, 0, i < 4 ? 1.05 : 0.6) // behind the cloth, two rows of four
    })
    TRACE_KINDS.forEach((kind, i) => {
      const trace = makeTrace(this.scene, kind)
      trace.position.set(-0.03 + (i % 4) * 0.12, 0.001, 0.0 + Math.floor(i / 4) * 0.1)
    })
    this.setView('weapons')
    await this.scene.whenReadyAsync()
    this.engine.runRenderLoop(() => this.scene.render())
    window.addEventListener('resize', this.resize)
    this.ready = true
  }

  setView(view: EvidenceView) {
    const [position, target] = VIEWS[view]
    // (named, not spread: VIEWS[view] is a union of readonly tuples, which TypeScript does not spread into set's arguments)
    this.camera.position.set(position[0], position[1], position[2])
    this.camera.setTarget(new Vector3(target[0], target[1], target[2]))
    this.lamp.position.set(position[0] + 0.15, position[1] + 0.1, position[2])
  }

  private resize = () => this.engine.resize()

  dispose() {
    window.removeEventListener('resize', this.resize)
    this.scene.dispose()
    this.engine.dispose()
  }
}
