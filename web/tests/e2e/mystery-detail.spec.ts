// Phase 5: level of detail for people. Each person's model carries a lighter copy of every part on the same skeleton
// (detail.ts, build-character.mjs), drawn in the part's place by Babylon's own level of detail from a few metres.
// The research report lists this as untested in Babylon.js with skinned meshes, so the test checks in the engine
// that the copy shares the skeleton, follows the animation and the look exactly (its outline against the part's, in the
// same pose), has no face shapes, switches by distance with a band, and what it saves in the library's worst view.
// Pictures go to var/pictures/mystery/detail/.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, newCase, savePicture, signInPlaytester, visible, walkTo } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/detail/', import.meta.url))
mkdirSync(out, { recursive: true })

async function shot(page: Page, name: string) {
  const stats = await frameStats(page, `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
}

type Match = { part: string; triangles: [number, number]; gap: number; centre: number[]; size: number[]; copyShapes: boolean; sameSkeleton: boolean }
type DetailState = { graves: { light: boolean; distance: number } | null; victim: { light: boolean; distance: number } | null }
const detailState = (page: Page) => page.evaluate(() => (window as any).__mm.debugDetailState() as DetailState)
const copyMatch = (page: Page, who: 'graves' | 'victim') => page.evaluate((who) => (window as any).__mm.debugCopyMatch(who) as Match[], who)
const drawn = (page: Page) => page.evaluate(() => (window as any).__mm.debugBudget().drawn as { triangles: number; draws: number })

function checkCopies(matches: Match[], who: string, skinned: boolean) {
  expect(matches.length, `${who}: parts with a lighter copy`).toBeGreaterThan(3)
  for (const m of matches) {
    expect(m.gap, `${who} ${m.part}: the copy's outline follows the part's (metres)`).toBeLessThan(0.03)
    expect(m.copyShapes, `${who} ${m.part}: no face shapes on the copy`).toBe(false)
    expect(m.triangles[1], `${who} ${m.part}: the copy is not heavier`).toBeLessThanOrEqual(m.triangles[0])
    if (skinned) expect(m.sameSkeleton, `${who} ${m.part}: the copy is skinned by the same skeleton`).toBe(true)
  }
}

test('people at a distance: a lighter copy that follows the same skeleton', async ({ page }) => {
  test.setTimeout(400_000)
  await signInPlaytester(page)
  await newCase(page, 'library')
  await enterGame(page)
  await page.evaluate(() => (window as any).__mm.debugStayHome())

  // The library's worst view: from its entrance with the butler and the body in view. Before (both forced full) and
  // after (by distance).
  await face(page, 2.0, 1.0, 2.2)
  await page.evaluate(() => (window as any).__mm.debugDetail('near'))
  await page.waitForTimeout(500)
  const before = await drawn(page)
  await shot(page, 'library-entrance-full')
  await page.evaluate(() => (window as any).__mm.debugDetail('auto'))
  await page.waitForTimeout(500)
  const after = await drawn(page)
  const entrance = await detailState(page)
  await shot(page, 'library-entrance-by-distance')
  console.log(`library from the entrance: full ${JSON.stringify(before)}, by distance ${JSON.stringify(after)}, people ${JSON.stringify(entrance)}`)
  expect(entrance.graves!.light, 'the butler is drawn light from the entrance').toBe(true)
  expect(entrance.victim!.light, 'the body is drawn light from the entrance').toBe(true)
  // (the 150k triangle budget was the Iris Xe's; on the target PC the rule is the frame time, PHASE5.md: reported here)
  expect(after.triangles, 'the lighter copies save triangles from the entrance').toBeLessThan(before.triangles)

  // The butler: his copy against his parts in the same pose, while he looks at the detective from here...
  let graves = await copyMatch(page, 'graves')
  console.log(`butler copies: ${graves.map((m) => `${m.part} ${m.triangles[0]}->${m.triangles[1]} gap ${(m.gap * 100).toFixed(1)} cm`).join('; ')}`)
  checkCopies(graves, 'butler', true)
  const hairHere = graves.find((m) => /short/i.test(m.part))!.centre

  // ...and from another place, his head turned to follow (the look-at drives the shared skeleton).
  await walkTo(page, -2.6, 1.2, 0.3)
  await page.waitForTimeout(1500)
  graves = await copyMatch(page, 'graves')
  checkCopies(graves, 'butler, head turned', true)
  const hairThere = graves.find((m) => /short/i.test(m.part))!.centre
  console.log(`hair moved with the look by ${Math.hypot(hairHere[0]! - hairThere[0]!, hairHere[2]! - hairThere[2]!).toFixed(3)} m`)

  // The switch, with its band: full within 3.0 m, light beyond 3.4 m, and no change in between.
  const towards = async (distance: number) => {
    const g = await page.evaluate(() => (window as any).__mm.debugCharacter().position as number[])
    const me = await page.evaluate(() => (window as any).__mm.debugState())
    const dx = me.x - g[0]!
    const dz = me.z - g[2]!
    const k = distance / Math.hypot(dx, dz)
    await walkTo(page, g[0]! + dx * k, g[2]! + dz * k, 0.15)
    return detailState(page)
  }
  const close = await towards(2.4)
  expect(close.graves!.light, `full at ${close.graves!.distance.toFixed(2)} m along the floor`).toBe(false)
  const between = await towards(3.0)
  expect(between.graves!.light, `still full in the band, at ${between.graves!.distance.toFixed(2)} m`).toBe(false)
  const far = await towards(4.0)
  expect(far.graves!.light, `light at ${far.graves!.distance.toFixed(2)} m`).toBe(true)

  // Side-by-side pictures at the switching distance: the same moment drawn full and light.
  await towards(3.5)
  const at = await page.evaluate(() => (window as any).__mm.debugCharacter().position as number[])
  await face(page, at[0]!, 1.2, at[2]!)
  await page.evaluate(() => (window as any).__mm.debugDetail('near'))
  await page.waitForTimeout(400)
  await shot(page, 'butler-3.5m-full')
  await page.evaluate(() => (window as any).__mm.debugDetail('light'))
  await page.waitForTimeout(400)
  await shot(page, 'butler-3.5m-light')
  await page.evaluate(() => (window as any).__mm.debugDetail('auto'))

  // Walking: the copy follows the walk cycle (two moments of his round, each matched in its own pose).
  await walkTo(page, 2.6, -2.6, 0.35)
  await page.evaluate(() => (window as any).__mm.debugPatrolNow())
  await page.waitForFunction(() => (window as any).__mm.debugCharacter().clip === 'walk', null, { timeout: 20_000 })
  await page.evaluate(() => (window as any).__mm.debugDetail('light'))
  await page.waitForTimeout(900)
  const walk1 = await copyMatch(page, 'graves')
  await page.waitForTimeout(450)
  const walk2 = await copyMatch(page, 'graves')
  checkCopies(walk1, 'butler walking (1)', true)
  checkCopies(walk2, 'butler walking (2)', true)
  const body1 = walk1.find((m) => m.part === 'Human')!.centre
  const body2 = walk2.find((m) => m.part === 'Human')!.centre
  const moved = Math.hypot(body1[0]! - body2[0]!, body1[2]! - body2[2]!)
  console.log(`walking: the body moved ${moved.toFixed(2)} m between the two matches`)
  expect(moved, 'he was walking between the two matches').toBeGreaterThan(0.2)
  // The outline changes shape through the stride (skinning really ran: a figure frozen in its bind pose would also
  // "match"), and the copy's changes with it (each match above is in that moment's pose).
  const size1 = walk1.find((m) => m.part === 'Human')!.size
  const size2 = walk2.find((m) => m.part === 'Human')!.size
  const reshaped = Math.max(...size1.map((v, i) => Math.abs(v - size2[i]!)))
  console.log(`walking: the body's outline changed by up to ${(reshaped * 100).toFixed(1)} cm between the two moments`)
  expect(reshaped, 'the stride changes the outline').toBeGreaterThan(0.02)
  await page.evaluate(() => (window as any).__mm.debugDetail('auto'))

  // The body: a static figure, its copy against its parts, full when the detective is near.
  const victim = await copyMatch(page, 'victim')
  console.log(`body copies: ${victim.map((m) => `${m.part} ${m.triangles[0]}->${m.triangles[1]} gap ${(m.gap * 100).toFixed(1)} cm`).join('; ')}`)
  checkCopies(victim, 'body', false)
  const nearBody = await detailState(page)
  expect(nearBody.victim!.light, `the body full at ${nearBody.victim!.distance.toFixed(2)} m`).toBe(false)
})
