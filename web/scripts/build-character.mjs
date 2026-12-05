// Optimises a character exported from Blender (var/art/<id>/<id>_raw.glb) for the browser:
// WebP textures (skin 2048, others 1024), sparse morph targets (face shapes only touch the head), pruned data, and a
// lighter copy of each part for seeing the person from further away (see addLods below).
// Usage: node scripts/build-character.mjs graves
import { NodeIO } from '@gltf-transform/core'
import { ALL_EXTENSIONS } from '@gltf-transform/extensions'
import { dedup, prune, resample, simplifyPrimitive, sparse, textureCompress, weld, weldPrimitive } from '@gltf-transform/functions'
import { MeshoptSimplifier } from 'meshoptimizer'
import sharp from 'sharp'
import { copyFileSync, existsSync, mkdirSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { motionNoise, printTable } from './motion-noise.mjs'

const id = process.argv[2] ?? 'graves'
const repo = fileURLToPath(new URL('../..', import.meta.url))
const input = `${repo}var/art/${id}/${id}_raw.glb`
const outDir = `${repo}web/public/assets/mansion/characters`
mkdirSync(outDir, { recursive: true })
const output = `${outDir}/${id}.glb`

const io = new NodeIO().registerExtensions(ALL_EXTENSIONS)
const document = await io.read(input)
// Tremor gate: the clips' pelvis, spine, neck and head keys must move smoothly (art/blender/retarget.py filters the
// capture in time). A character that fails is not written.
const noise = motionNoise(document)
if (noise.length) {
  printTable(noise)
  if (!noise.every((r) => r.pass)) {
    console.error(`${id}: clips over the tremor limits; not written`)
    process.exit(1)
  }
}
/**
 * Level of detail: a lighter copy of each part, used beyond a few metres (web/app/game/detail.ts). Each copy is a new
 * node `<node>_lod` beside the original, on the same skin and with the same materials (so the browser shares the
 * skeleton and the textures), simplified with meshoptimizer, and without morph targets: the face's shapes are not
 * driven at that distance. The mouth's insides and the eyelash cards are left out (nothing to see from there).
 */
const LOD = {
  drop: /teeth|tongue|eyelash/i,
  ratio: [[/human_brass/i, 0.5], [/shoes/i, 0.4], [/short|bob|braid|ponytail|hair/i, 0.6], [/base|suit/i, 0.45]],
}
const addLods = () => async (doc) => {
  await MeshoptSimplifier.ready
  const root = doc.getRoot()
  for (const node of root.listNodes()) {
    const mesh = node.getMesh()
    if (!mesh || node.getName().endsWith('_lod')) continue
    if (LOD.drop.test(mesh.getName())) continue
    const light = doc.createMesh(`${mesh.getName()}_lod`)
    for (const prim of mesh.listPrimitives()) {
      const copy = doc.createPrimitive().setMode(prim.getMode()).setMaterial(prim.getMaterial())
      for (const semantic of prim.listSemantics()) copy.setAttribute(semantic, prim.getAttribute(semantic).clone())
      copy.setIndices(prim.getIndices().clone())
      const name = `${prim.getMaterial()?.getName() ?? ''} ${mesh.getName()}`
      const ratio = LOD.ratio.find(([pattern]) => pattern.test(name))?.[1]
      if (ratio) {
        weldPrimitive(copy)
        simplifyPrimitive(copy, { simplifier: MeshoptSimplifier, ratio, error: 0.01 })
      }
      light.addPrimitive(copy)
    }
    const copyNode = doc.createNode(`${node.getName()}_lod`).setMesh(light).setSkin(node.getSkin())
      .setTranslation(node.getTranslation()).setRotation(node.getRotation()).setScale(node.getScale())
    const parent = node.getParentNode()
    if (parent) parent.addChild(copyNode)
    else for (const scene of root.listScenes()) if (scene.listChildren().includes(node)) scene.addChild(copyNode)
  }
}

// A person who speaks has a painted skin (art/blender/skin_paint.py) and is seen close in conversation: their costume
// and hair keep 2048 as well. The bodies (tinted skins) are seen from further away and stay at 1024.
const speaks = document.getRoot().listTextures().some((t) => /painted/i.test(t.getName()))
const at1024 = speaks ? /^(?!.*(painted|suit|ponytail|braid|short|bob|hair)).+$/i : /^(?!.*painted).+$/i
await document.transform(
  dedup(),
  weld(),
  addLods(),
  resample({ tolerance: 0.0005 }), // drop keyframes that a straight line between neighbours already gives
  sparse({ ratio: 0.2 }),
  // The pattern is tested on a texture's name and on its URI, and every texture inside a .glb has an empty URI: it
  // must not match the empty string, or every texture (the skin included) is cut to 1024. Only a painted skin (brows
  // and lash line painted in, art/blender/skin_paint.py) keeps 2048, and so do a speaking person's costume and hair
  // (`at1024`); everything else, the victims' skins included, 1024. Small parts never fill the screen: the teeth and
  // tongue (seen only between the lips) at 256, eyes and shoes at 512. (The old 48 MB per-person texture budget was
  // the Iris Xe laptop's; the target is now the development PC, PHASE5.md.)
  textureCompress({ encoder: sharp, targetFormat: 'webp', quality: 85, resize: [256, 256], pattern: /teeth|tongue/i }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', quality: 85, resize: [512, 512], pattern: /eye(?!brow|lash)|shoes/i }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', quality: 85, resize: [1024, 1024], pattern: at1024 }),
  textureCompress({ encoder: sharp, targetFormat: 'webp', quality: 88, resize: [2048, 2048] }),
  prune(),
)
// The same gate on what ships: thinning the keys (resample) must not make the motion uneven.
if (noise.length && !motionNoise(document).every((r) => r.pass)) {
  printTable(motionNoise(document))
  console.error(`${id}: the thinned clips are over the tremor limits; not written`)
  process.exit(1)
}
await io.write(output, document)
const root = document.getRoot()
const morphs = root.listMeshes().reduce((n, m) => n + (m.listPrimitives()[0]?.listTargets().length ?? 0), 0)
const triangles = (lod) => root.listNodes().filter((n) => n.getMesh() && n.getName().endsWith('_lod') === lod)
  .reduce((sum, n) => sum + n.getMesh().listPrimitives().reduce((t, p) => t + (p.getIndices()?.getCount() ?? 0) / 3, 0), 0)
console.log(`${id}: ${triangles(false)} triangles near, ${triangles(true)} in the lighter copy`)
console.log(`${id}: ${(statSync(input).size / 1048576).toFixed(1)} MB -> ${(statSync(output).size / 1048576).toFixed(1)} MB;`,
  `${root.listMeshes().length} meshes, ${morphs} morph targets, ${root.listAnimations().length} animations,`,
  `${root.listSkins()[0]?.listJoints().length ?? 0} joints, textures: ${root.listTextures().map((t) => `${t.getName() || t.getURI()} ${t.getSize()?.join('x')}`).join('; ')}`)

// Root-motion speed curves (art/blender/motion_curves.py) and a body's landmarks (art/blender/build_body.py) travel
// with the model.
for (const kind of ['motion', 'landmarks']) {
  const sidecar = `${repo}var/art/${id}/${id}.${kind}.json`
  if (existsSync(sidecar)) {
    copyFileSync(sidecar, `${outDir}/${id}.${kind}.json`)
    console.log(`${id}: ${kind} copied`)
  }
}
