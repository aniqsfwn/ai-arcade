// Checks an exported Quiz Showdown character against the 3d-animation skill's export rules (no model call, read
// only): every skinned vertex has 1 to 4 influences whose weights sum to 1, no vertex is unweighted, no node has a
// non-uniform or negative scale, and lists the animation clips with their key counts.
// Usage (from web/): node quiz-devserver/scripts/audit-skin.mjs pip ada vivi
import { NodeIO } from '@gltf-transform/core'
import { ALL_EXTENSIONS } from '@gltf-transform/extensions'
import { MeshoptDecoder } from 'meshoptimizer'
import { fileURLToPath } from 'node:url'

await MeshoptDecoder.ready
const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ 'meshopt.decoder': MeshoptDecoder })
const out = {}
for (const id of process.argv.slice(2)) {
  const doc = await io.read(fileURLToPath(new URL(`../../public/assets/quiz/characters/${id}.glb`, import.meta.url)))
  const root = doc.getRoot()
  const report = { skinnedPrimitives: 0, vertices: 0, maxInfluences: 0, unweighted: 0, sumOff: 0, worstSum: 1, jointSets: 0 }
  for (const mesh of root.listMeshes()) {
    for (const prim of mesh.listPrimitives()) {
      const w = prim.getAttribute('WEIGHTS_0')
      if (!w) continue
      report.skinnedPrimitives++
      if (prim.getAttribute('WEIGHTS_1')) report.jointSets = 2
      const n = w.getCount()
      report.vertices += n
      const el = []
      for (let i = 0; i < n; i++) {
        w.getElement(i, el)
        const nonzero = el.filter((x) => x > 1e-6).length
        const sum = el.reduce((a, b) => a + b, 0)
        report.maxInfluences = Math.max(report.maxInfluences, nonzero)
        if (nonzero === 0) report.unweighted++
        if (Math.abs(sum - 1) > 2e-3) report.sumOff++
        if (Math.abs(sum - 1) > Math.abs(report.worstSum - 1)) report.worstSum = Math.round(sum * 1e4) / 1e4
      }
    }
  }
  report.oddScale = root.listNodes().filter((node) => {
    const [x, y, z] = node.getScale()
    return Math.abs(x - y) > 1e-4 || Math.abs(y - z) > 1e-4 || x < 0
  }).map((node) => `${node.getName()} ${node.getScale().map((v) => v.toFixed(3)).join(',')}`)
  report.joints = root.listSkins().map((s) => s.listJoints().length)
  report.clips = root.listAnimations().map((a) => ({ name: a.getName(), channels: a.listChannels().length,
    paths: [...new Set(a.listChannels().map((c) => c.getTargetPath()))],
    keys: Math.max(...a.listSamplers().map((s) => s.getInput()?.getCount() ?? 0)) }))
  out[id] = report
}
console.log(JSON.stringify(out, null, 1))
