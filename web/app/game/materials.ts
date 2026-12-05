// Physically based materials built from the CC0 texture sets (diffuse, OpenGL normal, AO/rough/metal packed).
import type { Scene } from '@babylonjs/core/scene'
import { PBRMaterial } from '@babylonjs/core/Materials/PBR/pbrMaterial'
import { Texture } from '@babylonjs/core/Materials/Textures/texture'
import { Color3 } from '@babylonjs/core/Maths/math.color'

const BASE = '/assets/mansion/textures'

export interface SurfaceOptions {
  tile: [number, number]
  tint?: Color3
  bump?: number
  roughness?: number
  /** A single roughness for the whole surface instead of the texture's (the parquet's map is near mirror-gloss). */
  fixedRoughness?: number
}

export function surface(scene: Scene, set: string, options: SurfaceOptions): PBRMaterial {
  const material = new PBRMaterial(`${set}-${options.tile.join('x')}`, scene)
  const load = (suffix: string, linear = false) => {
    const texture = new Texture(`${BASE}/${set}_${suffix}.webp`, scene, { noMipmap: false })
    texture.uScale = options.tile[0]
    texture.vScale = options.tile[1]
    texture.gammaSpace = !linear
    return texture
  }
  material.albedoTexture = load('diff')
  material.bumpTexture = load('nor', true)
  material.bumpTexture.level = options.bump ?? 1
  material.invertNormalMapY = true // Poly Haven "nor_gl" maps are OpenGL convention; Babylon is left-handed
  const arm = load('arm', true)
  material.metallicTexture = arm
  material.useAmbientOcclusionFromMetallicTextureRed = true
  material.useRoughnessFromMetallicTextureGreen = true
  material.useMetallnessFromMetallicTextureBlue = true
  material.metallic = 1
  material.roughness = options.roughness ?? 1
  if (options.fixedRoughness !== undefined) {
    material.useRoughnessFromMetallicTextureGreen = false
    material.roughness = options.fixedRoughness
  }
  if (options.tint) material.albedoColor = options.tint
  material.maxSimultaneousLights = 6
  return material
}

export function plain(scene: Scene, name: string, color: Color3, roughness = 0.8, metallic = 0): PBRMaterial {
  const material = new PBRMaterial(name, scene)
  material.albedoColor = color
  material.roughness = roughness
  material.metallic = metallic
  material.maxSimultaneousLights = 6
  return material
}
