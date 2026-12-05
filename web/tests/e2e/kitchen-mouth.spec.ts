// Fridge Wars talking mouths (about six cartoon mouth shapes for this game): Rocco's face in
// close-up in the engine at rest and with each of the five talk shapes at the weight the game uses while a line is on
// screen (var/kitchen/shots/mouth-chef.png), to judge the shapes by eye. The other three share the same face rig.
import { expect, test } from '@playwright/test'
import { mkdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join } from 'node:path'
import sharp from 'sharp'

const repo = fileURLToPath(new URL('../../..', import.meta.url))
const shots = join(repo, 'var/kitchen/shots')
const account = JSON.parse(readFileSync(join(repo, 'var/kitchen/test-account.json'), 'utf8'))
// the weights the game holds while talking (cast3d.ts MOUTH_WEIGHT)
const SHAPES: [string, number][] = [['', 0], ['viseme_AH', 1], ['viseme_EE', 0.85], ['viseme_OO', 1],
  ['viseme_BMP', 1], ['viseme_FV', 0.85]]

for (const who of ['chef']) {
  test(`${who}: rest and the five talk shapes`, async ({ page }) => {
    mkdirSync(shots, { recursive: true })
    await page.setViewportSize({ width: 900, height: 900 })
    const login = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
    expect(login.status()).toBe(200)
    await page.goto(`/games/kitchen/character?who=${who}`)
    await page.waitForFunction(() => (window as any).__kitchenChar?.ready === true, null, { timeout: 180_000 })
    await page.addStyleTag({ content: 'nuxt-error-overlay { display: none !important; }' })
    await page.evaluate(() => (window as any).__kitchenChar.frame('face'))
    const tiles: Buffer[] = []
    for (const [shape, weight] of SHAPES) {
      await page.evaluate(([s, w]) => (window as any).__kitchenChar.setExpression(s, w), [shape, weight] as const)
      await page.waitForTimeout(900)
      const shot = await page.screenshot({ clip: { x: 250, y: 330, width: 400, height: 460 } })
      tiles.push(await sharp(shot).resize(300, 345).toBuffer())
    }
    const sheet = await sharp({ create: { width: 900, height: 690, channels: 3, background: '#222' } })
      .composite(tiles.map((input, i) => ({ input, left: (i % 3) * 300, top: Math.floor(i / 3) * 345 })))
      .png().toBuffer()
    await sharp(sheet).toFile(join(shots, `mouth-${who}.png`))
  })
}
