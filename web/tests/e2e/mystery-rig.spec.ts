// The 3d-animation skill's acceptance tests in the game (the same clip is rendered in Blender by build_character.py):
// - the range-of-motion clip ("rom", built by art/blender/build_character.py): each person held at every key pose,
//   front and side, laid out as one sheet per person in var/pictures/mystery/rig/;
// - the walk: the planted foot's world speed while walking at the authored speed reads near zero, and the walk plays at
//   speedRatio = groundSpeed / (D / cycleSeconds) (1 at the authored speed).
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import sharp from 'sharp'
import { enterGame, face, newCase, savePicture, signInPlaytester, walkTo } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/rig/', import.meta.url))
mkdirSync(out, { recursive: true })

// The ROM clip's key poses: 12 frames (at 30 a second) to reach each, 6 held, 12 back to rest
// (build_character.rom_action); the middle of each hold, in seconds from the clip's first key.
const POSES = ['arms forward 90', 'arms overhead', 'arms across the chest', 'arms back 45', 'elbows 90', 'elbows 140',
  'wrists turned 90', 'thigh forward 90, knee 90', 'thigh forward 40, knee 120', 'bow 35', 'twist 40', 'head turned 70',
  'nod 30', 'fists']
const frameOf = (i: number) => (12 + 3 + i * 30) / 30

async function sheet(page: Page, who: string, from: [number, number], at: [number, number]) {
  const tiles: Buffer[] = []
  for (const [i, pose] of POSES.entries()) {
    const held = await page.evaluate(([who, frame]) => (window as any).__mm.debugHoldClip(who, 'rom', frame), [who, frameOf(i)] as const)
    expect(held, `${who}: the rom clip exists`).toBe(true)
    await page.waitForTimeout(250)
    await face(page, at[0], pose.startsWith('fists') || pose.startsWith('wrists') ? 1.1 : 0.95, at[1])
    const png = await page.locator('canvas.view').screenshot()
    tiles.push(await sharp(png).resize(320, 200, { fit: 'cover', position: 'centre' })
      .composite([{ input: Buffer.from(`<svg width="320" height="200"><rect x="0" y="176" width="320" height="24" fill="black" opacity="0.6"/>` +
        `<text x="8" y="193" font-family="sans-serif" font-size="14" fill="white">${pose}</text></svg>`), top: 0, left: 0 }]).png().toBuffer())
  }
  await page.evaluate((who) => (window as any).__mm.debugHoldClip(who, null), who)
  const columns = 7
  const rows = Math.ceil(tiles.length / columns)
  const canvas = sharp({ create: { width: 320 * columns, height: 200 * rows, channels: 3, background: '#000' } })
  const composite = tiles.map((input, i) => ({ input, left: (i % columns) * 320, top: Math.floor(i / columns) * 200 }))
  await savePicture(`${out}rom-${who}.png`, await canvas.composite(composite).png().toBuffer())
  void from
}

test('the rig acceptance tests: range of motion and planted feet, for every person', async ({ page }) => {
  test.setTimeout(600_000)
  await signInPlaytester(page)
  await newCase(page, 'library')
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())
  await walkTo(page, 1.5, -0.3, 0.3)
  await page.evaluate(() => (window as any).__mm.debugDetail('near'))

  // Range of motion: each person in the open middle of the library, facing the detective.
  for (const who of ['graves', 'ada', 'vivienne']) {
    await page.evaluate((who) => {
      const mm = (window as any).__mm
      for (const other of ['graves', 'ada', 'vivienne']) if (other !== who) mm.debugPlace(other, -3.9, 3.4, 0, 0)
      mm.debugPlace(who, -0.9, -0.4, 1.5, -0.3)
    }, who)
    await page.waitForTimeout(1500)
    await sheet(page, who, [1.5, -0.3], [-0.9, -0.4])
    console.log(`${who}: range-of-motion sheet written`)
  }

  // The walk: each person walks along the room at the authored speed; the planted foot should not move in the world.
  for (const who of ['graves', 'ada', 'vivienne']) {
    await page.evaluate((who) => {
      const mm = (window as any).__mm
      mm.debugPlace(who, -3.2, -1.1, 1, -1.1)
      mm.debugWalk(who, [[1.0, -1.1]])
    }, who)
    await page.waitForTimeout(700)
    const foot = await page.evaluate((who) => (window as any).__mm.debugFootSpeed(who, 2500), who)
    console.log(`${who} walking: planted foot ${JSON.stringify(foot)}`)
    expect(foot.samples, `${who}: frames with a planted foot`).toBeGreaterThan(40)
    expect(foot.median, `${who}: the planted foot's world speed (m/s), median`).toBeLessThan(0.08)
    expect(foot.speedRatio, `${who}: the walk plays at its authored rate`).toBeCloseTo(1, 2)
    await page.waitForTimeout(1500)
    await page.evaluate((who) => (window as any).__mm.debugPlace(who, -3.9, 3.4, 0, 0), who)
  }
  await page.evaluate(() => (window as any).__mm.debugDetail('auto'))
})
