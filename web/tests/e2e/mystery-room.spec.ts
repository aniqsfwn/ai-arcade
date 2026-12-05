// Phase 2 playtest: the first playable room, played through the real arcade (sign-up, picker, game page).
// The test presses real keys; see helpers.ts for how it aims.
import { expect, test } from '@playwright/test'
import { enterGame, face, hold, newCase, press, prompt, savePicture, shots, signUp, state, walkTo } from './helpers'

test('the library is genuinely playable and remembers its state', async ({ page }) => {
  await signUp(page)
  await newCase(page, 'library') // the study stays locked: the murder was in the library
  await enterGame(page)
  await savePicture(`${shots}01-arrival.png`, await page.screenshot())

  // Door to the main hall: the prompt appears only when aiming at it, E opens it, the server saves it.
  await face(page, -4.5, 1.2, 1.2)
  await expect(prompt(page)).toHaveText(/Open the door to the main hall/)
  await press(page, 'e')
  await page.waitForTimeout(1200)
  expect((await state(page)).world['door_main_hall__library']).toBe('open')

  // Walk through the doorway into the hall; the far wall stops you.
  await walkTo(page, -5.2, 1.2)
  expect((await state(page)).x).toBeLessThan(-4.6)
  // (the main hall's west wall, with the front door, is at x = -10.5 since the hall was built out, phase 5)
  await face(page, -12, 1.65, 1.2)
  await hold(page, 'w', 5500)
  const atWall = await state(page)
  expect(atWall.x).toBeGreaterThan(-10.45)
  expect(atWall.x, 'stopped at the front door, not short of it').toBeLessThan(-9.6)
  expect(atWall.y).toBeGreaterThan(-0.05)
  await face(page, -4, 1.6, 0.5)
  await savePicture(`${shots}02-hall-looking-back.png`, await page.screenshot())

  // Back in the library through the doorway (a straight line from the far wall meets the wall beside the door and
  // can stop in the corner by the open door leaf), then open the desk drawer.
  await walkTo(page, -5.2, 1.2)
  await walkTo(page, -3.6, 1.2)
  await walkTo(page, 1.2, -2.6)
  await face(page, 2.0, 0.8, -1.92)
  await expect(prompt(page)).toHaveText(/Open the desk drawer/)
  await press(page, 'e')
  await page.waitForTimeout(800)
  const opened = await state(page)
  expect(opened.world['reading_desk']).toBe('open')
  expect(opened.drawerZ).toBeLessThan(-1.9)

  // Search the desk through the case engine: the clock moves on.
  const clockBefore = await page.locator('.clock').textContent()
  await face(page, 2.3, 0.97, -1.6)
  await expect(prompt(page)).toHaveText(/Search the reading desk/)
  await press(page, 'e')
  // What the search turns up: a short message, or a card when the desk holds a clue in this case.
  await expect(page.locator('.messages li, .cards li.card').first()).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('.clock')).not.toHaveText(clockBefore ?? '')

  // Pick up the letter, turn it over, put it back exactly where it was.
  await face(page, 1.7, 0.97, -1.7)
  await expect(prompt(page)).toHaveText(/Pick up: an unfinished letter/)
  await press(page, 'e')
  await expect(page.locator('.inspect h3')).toHaveText('An unfinished letter')
  await press(page, 'ArrowLeft')
  await press(page, 'ArrowUp')
  await savePicture(`${shots}03-inspecting-letter.png`, await page.screenshot())
  await press(page, 'e')
  await expect(page.locator('.inspect')).toHaveCount(0)
  // Putting it down is a short motion back to the desk; then exploring resumes.
  await page.waitForFunction(() => (window as any).__mm.debugState().inspecting === false, null, { timeout: 5000 })

  // The study door is locked and says so.
  await walkTo(page, 3.4, -1.5)
  await face(page, 4.5, 1.2, -1.5)
  await expect(prompt(page)).toHaveText(/Try the study door/)
  await press(page, 'e')
  await expect(page.locator('.messages li.locked')).toContainText('Locked')

  // Frame rate while walking a loop on the default (Balanced) preset.
  const samples: number[] = []
  for (const [x, z] of [[-2, -2.5], [-2.5, 0], [0, -0.5], [2.5, -0.5]] as const) {
    await walkTo(page, x, z, 0.4)
    samples.push((await state(page)).fps)
  }
  await face(page, 0, 1.3, 4)
  await savePicture(`${shots}04-fireplace.png`, await page.screenshot())
  const fps = samples.reduce((a, b) => a + b, 0) / samples.length
  console.log(`walking fps (Balanced): average ${fps.toFixed(1)}, samples ${samples.map((n) => n.toFixed(0)).join(', ')}`)
  expect(fps).toBeGreaterThan(24)

  // Reload: the door and the drawer come back as the player left them.
  await page.reload()
  await enterGame(page)
  const restored = await state(page)
  expect(restored.world).toMatchObject({ door_main_hall__library: 'open', reading_desk: 'open' })
  expect(restored.doorAngle).toBeLessThan(-1.5)
  expect(restored.drawerZ).toBeLessThan(-1.9)
})
