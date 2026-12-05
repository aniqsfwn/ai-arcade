// The Fridge Wars cast in the engine, as the game loads them (merged at export into at most three meshes): each of the
// four loads in Babylon.js with one skeleton and the face shape keys (the ARKit single actions, the ten states, the
// talk shapes and their correctives); one expression change and one arm raise are applied and photographed.
import { expect, test } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import sharp from 'sharp'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account.json'), 'utf8'))

async function difference(a: string, b: string): Promise<number> {
  const [x, y] = await Promise.all([sharp(a).raw().toBuffer(), sharp(b).raw().toBuffer()])
  let changed = 0
  for (let i = 0; i < x.length; i += 4) {
    if (Math.abs(x[i]! - y[i]!) + Math.abs(x[i + 1]! - y[i + 1]!) + Math.abs(x[i + 2]! - y[i + 2]!) > 30) changed++
  }
  return changed / (x.length / 4)
}

for (const who of ['chef', 'nutritionist', 'critic', 'inspector']) {
  test(`${who}: merged model, skin, shape keys, an expression and an arm raise in the engine`, async ({ page }) => {
    mkdirSync(shots, { recursive: true })
    const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
    expect(login.status()).toBe(200)
    await page.goto(`/games/kitchen/character?who=${who}`)
    await page.waitForFunction(() => (window as any).__kitchenChar?.ready === true, null, { timeout: 180_000 })
    const report = await page.evaluate(() => (window as any).__kitchenChar.report())
    writeFileSync(join(shots, `char-${who}-report.json`), JSON.stringify(report, null, 2))
    // merged at export: a body, a face carrying the keys, and for glasses or a monocle a third mesh
    expect(report.meshes).toBeGreaterThanOrEqual(2)
    expect(report.meshes).toBeLessThanOrEqual(3)
    expect(report.skinned).toBe(report.meshes)
    expect(report.skeletons).toBe(1)
    // 51 deform bones (the non-deform root is left out at export) and a socket bone under each hand
    expect(report.bones).toBe(53)
    expect(report.morphTargets).toEqual(expect.arrayContaining(
      ['happy', 'surprised', 'frustrated', 'eyeBlinkLeft', 'jawOpen', 'viseme_BMP', 'corr_happy_BMP']))
    await page.waitForTimeout(1500)
    const neutral = join(shots, `char-${who}-neutral.png`)
    await page.screenshot({ path: neutral })
    await page.evaluate(() => {
      const character = (window as any).__kitchenChar
      character.setExpression('surprised', 1)
      character.raiseArm('L', 1.2)
    })
    await page.waitForTimeout(1500)
    const moved = join(shots, `char-${who}-surprised-arm-up.png`)
    await page.screenshot({ path: moved })
    expect(await difference(neutral, moved), 'the expression and the arm raise must change the picture').toBeGreaterThan(0.01)
  })
}
