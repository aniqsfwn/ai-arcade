// Contact sheet of review pictures, labelled, so a set of renders can be judged side by side at full size.
// Usage: node quiz-devserver/scripts/montage.mjs <out.png> <columns> <image> [<image> ...]
import sharp from 'sharp'
import { basename } from 'node:path'

const [out, columnsArg, ...files] = process.argv.slice(2)
const columns = Number(columnsArg)
const metas = await Promise.all(files.map((f) => sharp(f).metadata()))
const cellW = Math.max(...metas.map((m) => m.width))
const cellH = Math.max(...metas.map((m) => m.height)) + 34
const rows = Math.ceil(files.length / columns)
const layers = []
files.forEach((file, i) => {
  const left = (i % columns) * cellW
  const top = Math.floor(i / columns) * cellH
  layers.push({ input: file, left, top: top + 34 })
  const label = basename(file, '.png').replaceAll('_', ' ')
  const svg = `<svg width="${cellW}" height="34" xmlns="http://www.w3.org/2000/svg"><rect width="100%" height="100%" fill="#120B2E"/>` +
    `<text x="12" y="24" font-family="Segoe UI, Arial" font-size="20" fill="#F4F7FF">${label}</text></svg>`
  layers.push({ input: Buffer.from(svg), left, top })
})
await sharp({ create: { width: cellW * columns, height: cellH * rows, channels: 3, background: '#120B2E' } })
  .composite(layers).png().toFile(out)
console.log(`${out}: ${files.length} pictures, ${cellW * columns}x${cellH * rows}`)
