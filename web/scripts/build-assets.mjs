// Turns the raw CC0 downloads (var/downloads/polyhaven) into small web assets in public/assets/mansion:
// one .glb per model with WebP textures, WebP texture sets for room surfaces, and the night sky HDRIs.
// Usage: node scripts/build-assets.mjs [id ...]   (run scripts/fetch_assets.py first; ids limit it to those entries)
import { NodeIO } from '@gltf-transform/core'
import { ALL_EXTENSIONS } from '@gltf-transform/extensions'
import { dedup, flatten, join as joinPrimitives, prune, resample, simplify, textureCompress, weld } from '@gltf-transform/functions'
import { MeshoptSimplifier } from 'meshoptimizer'
import sharp from 'sharp'
import { copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const source = join(repo, 'var/downloads/polyhaven')
const target = join(repo, 'web/public/assets/mansion')
const manifest = JSON.parse(readFileSync(join(repo, 'docs/assets-manifest.json'), 'utf8'))
for (const folder of ['models', 'textures', 'hdri']) mkdirSync(join(target, folder), { recursive: true })

const io = new NodeIO().registerExtensions(ALL_EXTENSIONS)
// Small props are seen from a metre away at most: keep this share of their triangles (meshoptimizer, which keeps
// silhouettes and UV seams). Models not listed keep everything.
const SIMPLIFY = {
  book_encyclopedia_set_01: 0.1, chess_set: 0.12, brass_candleholders: 0.15, Lantern_01: 0.12, Chandelier_01: 0.22,
  GothicCabinet_01: 0.5, Rockingchair_01: 0.5, brass_goblets: 0.4, drawer_cabinet: 0.4,
}
// Texture size per model. Small props (cups, candlesticks, chessmen, a few books, a frame) never fill much of the
// screen: 512 pixels is enough, and each 1024 texture they keep would cost about 5.6 MB of GPU memory (uncompressed,
// with mipmaps). Phase 5 measured the house over its 600 MB budget, mostly from these props. Others keep 1024.
const TEXTURE = {
  brass_goblets: 512, brass_candleholders: 512, chess_set: 512, book_encyclopedia_set_01: 512, Lantern_01: 512,
  fancy_picture_frame_01: 512, Chandelier_01: 512,
}
const only = process.argv.slice(2)
await MeshoptSimplifier.ready
const report = []

for (const entry of manifest.entries) {
  if (only.length && !only.includes(entry.id)) continue
  const folder = join(source, entry.id)
  if (entry.kind === 'model') {
    const gltf = readdirSync(folder).find((name) => name.endsWith('.gltf'))
    const document = await io.read(join(folder, gltf))
    const ratio = SIMPLIFY[entry.id]
    await document.transform(
      dedup(),
      flatten(),
      joinPrimitives(), // parts that share a material become one draw call
      weld(),
      ...(ratio ? [simplify({ simplifier: MeshoptSimplifier, ratio, error: 0.01 })] : []),
      prune(),
      resample(),
      textureCompress({ encoder: sharp, targetFormat: 'webp', resize: [TEXTURE[entry.id] ?? 1024, TEXTURE[entry.id] ?? 1024], quality: 82 }),
    )
    // Glass that uses KHR_materials_transmission makes Babylon re-render the whole scene into a texture every frame
    // (measured: about half the frame time on integrated graphics). Small glass parts read just as well as plain
    // alpha-blended glass, so transmission is replaced by a fixed transparency.
    for (const material of document.getRoot().listMaterials()) {
      const transmission = material.getExtension('KHR_materials_transmission')
      if (transmission) {
        const [r, g, b] = material.getBaseColorFactor()
        material.setBaseColorFactor([r, g, b, 0.28]).setAlphaMode('BLEND')
      }
    }
    for (const extension of document.getRoot().listExtensionsUsed()) {
      if (['KHR_materials_transmission', 'KHR_materials_volume'].includes(extension.extensionName)) extension.dispose()
    }
    const out = join(target, 'models', `${entry.id}.glb`)
    await io.write(out, document)
    report.push([entry.id, statSync(out).size])
  } else if (entry.kind === 'texture') {
    const maps = { diff: 'diff', nor_gl: 'nor', arm: 'arm' }
    for (const file of readdirSync(folder)) {
      const key = Object.keys(maps).find((k) => file.includes(`_${k}_`))
      if (!key) continue
      const out = join(target, 'textures', `${entry.id}_${maps[key]}.webp`)
      await sharp(join(folder, file)).resize(1024, 1024, { fit: 'inside' }).webp({ quality: key === 'diff' ? 85 : 92 }).toFile(out)
      report.push([`${entry.id}_${maps[key]}`, statSync(out).size])
    }
  } else if (entry.kind === 'hdri') {
    const file = readdirSync(folder).find((name) => name.endsWith('.hdr'))
    const out = join(target, 'hdri', `${entry.id}.hdr`)
    if (!existsSync(out)) copyFileSync(join(folder, file), out)
    report.push([entry.id, statSync(out).size])
  }
}

let total = 0
for (const [name, bytes] of report) {
  total += bytes
  console.log(`${name.padEnd(36)} ${(bytes / 1024).toFixed(0).padStart(6)} KB`)
}
console.log(`total ${(total / 1048576).toFixed(1)} MB in ${report.length} files`)
if (!only.length) writeFileSync(join(target, 'README.md'), '# Midnight Mansion web assets\n\nGenerated by `web/scripts/build-assets.mjs` from CC0 Poly Haven sources. '
  + 'Sources, authors and licences: `docs/ASSETS.md`.\n')
