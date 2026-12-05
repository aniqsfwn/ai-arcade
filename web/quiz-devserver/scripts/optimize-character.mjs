// Optimises a Quiz Showdown character exported from Blender (var/quiz/art/<id>/<id>_raw.glb) for the browser:
// sparse morph targets (the face shapes only move head vertices), WebP textures, duplicate and unused data removed.
// The face sidecar (expressions, eye nodes, measurements) is copied beside it.
// Usage (from web/): node quiz-devserver/scripts/optimize-character.mjs pip
import { NodeIO } from '@gltf-transform/core'
import { ALL_EXTENSIONS } from '@gltf-transform/extensions'
import { dedup, prune, sparse, textureCompress } from '@gltf-transform/functions'
import sharp from 'sharp'
import { copyFileSync, mkdirSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const id = process.argv[2] ?? 'pip'
const repo = fileURLToPath(new URL('../../../', import.meta.url))
const input = `${repo}var/quiz/art/${id}/${id}_raw.glb`
const outDir = `${repo}web/public/assets/quiz/characters`
mkdirSync(outDir, { recursive: true })
const output = `${outDir}/${id}.glb`

const io = new NodeIO().registerExtensions(ALL_EXTENSIONS)
const document = await io.read(input)
// Zero the morph deltas too small to see (normals below 0.002, positions below 0.03 mm), so sparse() can store
// only the vertices each face shape really moves. A vertex a shape does not move keeps its normal too: the exporter
// derives shape normals from the geometry, which would undo the smoothed custom normals of the neck and eyelids.
for (const mesh of document.getRoot().listMeshes()) {
  for (const prim of mesh.listPrimitives()) {
    for (const target of prim.listTargets()) {
      const position = target.getAttribute('POSITION')
      const still = new Set()
      if (position) {
        const array = position.getArray()
        for (let i = 0, v = 0; i < array.length; i += 3, v++) {
          if (Math.hypot(array[i], array[i + 1], array[i + 2]) < 3e-5) {
            array[i] = array[i + 1] = array[i + 2] = 0
            still.add(v)
          }
        }
        position.setArray(array)
      }
      for (const [semantic, limit] of [['NORMAL', 2e-3], ['TANGENT', 2e-3]]) {
        const accessor = target.getAttribute(semantic)
        if (!accessor) continue
        const array = accessor.getArray()
        const size = accessor.getElementSize()
        for (let i = 0, v = 0; i < array.length; i += size, v++) {
          let length = 0
          for (let k = 0; k < size; k++) length += array[i + k] * array[i + k]
          if (Math.sqrt(length) < limit || still.has(v)) for (let k = 0; k < size; k++) array[i + k] = 0
        }
        accessor.setArray(array)
      }
    }
  }
}
await document.transform(
  dedup(),
  sparse({ ratio: 0.2 }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', quality: 85, resize: [1024, 1024] }),
  prune(),
)
await io.write(output, document)
copyFileSync(`${repo}var/quiz/art/${id}/${id}.face.json`, `${outDir}/${id}.face.json`)

const root = document.getRoot()
let triangles = 0
let morphs = 0
for (const mesh of root.listMeshes()) {
  for (const prim of mesh.listPrimitives()) {
    const indices = prim.getIndices()
    triangles += (indices ? indices.getCount() : prim.getAttribute('POSITION').getCount()) / 3
    morphs = Math.max(morphs, prim.listTargets().length)
  }
}
console.log(`${id}: ${(statSync(input).size / 1048576).toFixed(2)} MB -> ${(statSync(output).size / 1048576).toFixed(2)} MB;`,
  `${root.listMeshes().length} meshes, ${Math.round(triangles)} triangles, ${root.listMaterials().length} materials,`,
  `${morphs} morph targets, ${root.listSkins()[0]?.listJoints().length ?? 0} joints,`,
  `textures: ${root.listTextures().map((t) => `${t.getName() || t.getURI()} ${t.getSize()?.join('x')}`).join('; ') || 'none'}`)
