// The show's character lights, from lightRig.json (which the Blender review renders read too, so both show the skin
// alike): a hemispheric ambient, a warm key, a fill without highlights, a cyan rim from behind and a magenta spot.
// Directions are given in a frame of [forward (the way the faces point), the character's right, up]; the spot's
// place is relative to `centre` (a head, or the middle of the stage at head height).
import type { Scene } from '@babylonjs/core/scene'
import { HemisphericLight } from '@babylonjs/core/Lights/hemisphericLight'
import { DirectionalLight } from '@babylonjs/core/Lights/directionalLight'
import { SpotLight } from '@babylonjs/core/Lights/spotLight'
import type { Light } from '@babylonjs/core/Lights/light'
import { Color3 } from '@babylonjs/core/Maths/math.color'
import { Vector3 } from '@babylonjs/core/Maths/math.vector'
import rig from './lightRig.json'

/** spot: where the magenta spot stands and what it points at, instead of the rig's place relative to `centre`
 * (the studio aims it at the cast); angle in degrees and intensity override the rig's when given. */
export type SpotPlacement = { position: Vector3, target: Vector3, angle?: number, intensity?: number }

export function addShowLights(scene: Scene, centre: Vector3, forward: Vector3, spotAt?: SpotPlacement): Light[] {
  const f = forward.clone().normalize()
  const right = Vector3.Cross(Vector3.Up(), f).normalize() // the character's right, the viewer's left (left-handed axes)
  const frame = (v: number[]) => f.scale(v[0]!).add(right.scale(v[1]!)).add(new Vector3(0, v[2]!, 0))
  const lights: Light[] = []
  const ambient = new HemisphericLight('ambient', new Vector3(0, 1, 0), scene)
  ambient.intensity = rig.ambient.intensity
  ambient.diffuse = Color3.FromHexString(rig.ambient.sky)
  ambient.groundColor = Color3.FromHexString(rig.ambient.ground)
  ambient.specular = Color3.Black()
  lights.push(ambient)
  for (const d of rig.directional) {
    const light = new DirectionalLight(d.name, frame(d.from).scale(-1).normalize(), scene)
    light.position = centre.add(frame(d.from))
    light.intensity = d.intensity
    light.diffuse = Color3.FromHexString(d.colour)
    if (!d.specular) light.specular = Color3.Black()
    lights.push(light)
  }
  const sp = rig.spot
  const position = spotAt?.position ?? centre.add(frame(sp.at))
  const direction = spotAt ? spotAt.target.subtract(spotAt.position).normalize() : frame(sp.towards).normalize()
  const spot = new SpotLight(sp.name, position, direction, ((spotAt?.angle ?? sp.angle) * Math.PI) / 180, sp.exponent, scene)
  spot.intensity = spotAt?.intensity ?? sp.intensity
  spot.diffuse = Color3.FromHexString(sp.colour)
  lights.push(spot)
  return lights
}

export const BACKGROUND = rig.background
