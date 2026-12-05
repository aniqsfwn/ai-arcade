// Phase 3 visual suite. Every check saves the actual rendered picture (var/pictures/mystery/visual/) and requires
// it to show a scene (not black, not a flat colour); the numbers checked alongside come from the running engine.
// The pictures are reviewed by eye as well: a passing number does not prove that something looks right.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { enterGame, face, frameStats, press, prompt, savePicture, signInPlaytester, state, visible, walkTo } from './helpers'

const out = fileURLToPath(new URL('../../../var/pictures/mystery/visual/', import.meta.url))
mkdirSync(out, { recursive: true })

/** Saves the canvas picture and requires it to show something. */
async function shot(page: Page, name: string) {
  const stats = await frameStats(page, `${out}${name}.png`)
  expect(visible(stats), `${name}: frame brightness ${JSON.stringify(stats)}`).toBe(true)
  return stats
}

const degrees = (r: number) => (r * 180) / Math.PI
const angleBetween = (a: number, b: number) => Math.abs(degrees(Math.atan2(Math.sin(a - b), Math.cos(a - b))))

test.describe('character lab', () => {
  test.beforeEach(async ({ page }) => {
    await signInPlaytester(page)
    await page.goto('/lab/character?bare')
    await page.waitForFunction(() => (window as any).__lab?.ready === true, null, { timeout: 120_000 })
  })

  const lab = (page: Page, js: string) => page.evaluate(`window.__lab.${js}`)
  const labState = (page: Page) => page.evaluate(() => (window as any).__lab.state())

  test('neutral standing posture from every side', async ({ page }) => {
    await lab(page, "reset()")
    await page.waitForTimeout(1500)
    for (const view of ['front', 'side', 'back', 'three_quarter_front', 'three_quarter_back', 'waist_up', 'head', 'head_side', 'hands']) {
      await lab(page, `setView('${view}')`)
      await page.waitForTimeout(300)
      await shot(page, `character-neutral-${view.replaceAll('_', '-')}`)
    }
    const s = await labState(page)
    // Upright: head joint 1.4 to 1.5 m (rest 1.58 at the joint; the capture stands slightly relaxed), foot on the floor.
    expect(s.body.head).toBeGreaterThan(1.4)
    expect(s.body.feet).toBeGreaterThan(-0.02)
    expect(s.body.feet).toBeLessThan(0.04)
    // Facing: the body (from the hips) faces where the root says, within the idle's natural sway.
    expect(angleBetween(s.bodyFacing, s.yaw)).toBeLessThan(15)
    await lab(page, 'setDebug(true)')
    await lab(page, "setView('side')")
    await page.waitForTimeout(300)
    await shot(page, 'character-debug-side')
    await lab(page, "setView('front')")
    await page.waitForTimeout(300)
    await shot(page, 'character-debug-front')
  })

  test('clips: listen, talk, reach; moods; surprise', async ({ page }) => {
    for (const clip of ['listen', 'talk', 'reach']) {
      await lab(page, 'reset()')
      await lab(page, `play('${clip}')`)
      if (clip === 'reach') {
        // Photograph the bend itself: the head goes down near the hearth (below 1 m) from the start of the clip.
        await page.waitForFunction(() => (window as any).__lab.state().body.head < 1.0, null, { timeout: 2500 })
      } else {
        await page.waitForTimeout(1500)
      }
      for (const view of ['front', 'side']) {
        await lab(page, `setView('${view}')`)
        await page.waitForTimeout(200)
        await shot(page, `character-${clip}-${view}`)
      }
      const s = await labState(page)
      expect(s.body.feet, `${clip}: lower foot height`).toBeLessThan(0.05)
      if (clip === 'reach') {
        // ...and straightens up again by the end of the 3 s clip.
        await page.waitForFunction(() => (window as any).__lab.state().body.head > 1.4, null, { timeout: 3000 })
        await shot(page, 'character-reach-after')
      }
    }
    await lab(page, 'reset()')
    await lab(page, "lookAt('camera')")
    await lab(page, "setView('head')")
    await lab(page, "speak('Good evening, Detective. I was below stairs with the rest of the staff all evening.')")
    await page.waitForTimeout(700)
    const facing = await page.evaluate(() => { const lab = (window as any).__lab; return lab.faceCheck(lab.camera.position) })
    expect(facing.angle, 'speaking: face towards the camera').toBeLessThan(12)
    const speaking = await labState(page)
    expect(speaking.speaking).toBe(true)
    expect(Object.keys(speaking.face).some((k: string) => k.startsWith('viseme_') || k === 'jawOpen')).toBe(true)
    await shot(page, 'character-speaking-head')
    for (const mood of ['nervous', 'hostile', 'frightened', 'warm']) {
      await lab(page, `mood('${mood}')`)
      await page.waitForTimeout(1200)
      await shot(page, `character-mood-${mood}-head`)
    }
    await lab(page, "mood('neutral')")
    await lab(page, 'react()')
    await page.waitForTimeout(250)
    await shot(page, 'character-surprised-head')
  })

  test('gaze: left, right, up, down, at the camera', async ({ page }) => {
    await lab(page, 'reset()')
    await lab(page, "setView('waist_up')")
    // Face direction from the skin's own bind data (lab.faceCheck), not from the character's stored reference.
    const check = (where: string) => page.evaluate((w) => {
      const lab = (window as any).__lab
      return lab.faceCheck(lab.lookPoint(w))
    }, where)
    for (const where of ['left', 'right', 'up', 'down', 'camera']) {
      await lab(page, `lookAt('${where}')`)
      await page.waitForTimeout(1300)
      let best = { angle: 180, elevation: 0, side: 0 }
      for (let i = 0; i < 10; i++) {
        const c = await check(where)
        if (c.angle < best.angle) best = c
        await page.waitForTimeout(150)
      }
      await shot(page, `character-look-${where}`)
      console.log(`look ${where}: face ${best.angle} degrees off the target, elevation ${best.elevation}, side ${best.side}`)
      if (where === 'camera') expect(best.angle, 'face towards the camera at head height').toBeLessThan(8)
      if (where === 'left') expect(best.side).toBeLessThan(-30) // his left is -X
      if (where === 'right') expect(best.side).toBeGreaterThan(30)
      if (where === 'up') expect(best.elevation).toBeGreaterThan(15)
      if (where === 'down') expect(best.elevation).toBeLessThan(-15)
      if (where === 'left' || where === 'right') expect(Math.abs(best.elevation), `${where}: level, not nodded down`).toBeLessThan(10)
    }
    await lab(page, "lookAt('camera')")
    await lab(page, "setView('head')")
    await page.waitForTimeout(1300)
    await shot(page, 'character-look-camera-head')
  })

  test('turning 45, 90 and 180 degrees on the spot', async ({ page }) => {
    for (const angle of [45, 90, 180]) {
      await lab(page, 'reset()')
      await lab(page, "setView('three_quarter_front')")
      await page.waitForTimeout(500)
      await lab(page, `turn(${angle})`)
      await page.waitForTimeout(350)
      await shot(page, `character-turn-${angle}-during`)
      await page.waitForTimeout(2500)
      await shot(page, `character-turn-${angle}-after`)
      const s = await labState(page)
      expect(angleBetween(s.yaw, (angle * Math.PI) / 180), `turn ${angle}: root`).toBeLessThan(3)
      expect(angleBetween(s.bodyFacing, (angle * Math.PI) / 180), `turn ${angle}: body`).toBeLessThan(15)
    }
  })

  test('walking towards, away, across, and stopping', async ({ page }) => {
    const walks = [
      ['towards', [0, -3], [0, 1.2], 'front'], ['away', [0, 1.2], [0, -3], 'front'],
      ['left-to-right', [2.5, 0], [-2.5, 0], 'front'], ['right-to-left', [-2.5, 0], [2.5, 0], 'front'],
    ] as const
    for (const [name, from, to, view] of walks) {
      await lab(page, `walk([${from}], [${to}])`)
      await lab(page, `setView('${view}', true)`) // the camera turns to keep him in view, also where he stops
      await page.waitForTimeout(1600)
      await shot(page, `character-walk-${name}`)
      // Feet stay on the floor through the stride.
      const feet: number[] = []
      for (let i = 0; i < 6; i++) {
        feet.push((await labState(page)).body.feet)
        await page.waitForTimeout(120)
      }
      expect(feet.every((f) => f > -0.03 && f < 0.06), `${name}: foot heights ${feet}`).toBe(true)
      await page.waitForFunction(() => !(window as any).__lab.state().walking, null, { timeout: 15_000 })
      await page.waitForTimeout(900)
      await shot(page, `character-walk-${name}-stopped`)
    }
    await lab(page, 'walk([0, -2.6], [0, 2.6])')
    await lab(page, "setView('side')")
    await page.waitForTimeout(1200)
    // Foot sliding while planted: the largest drift of a planted ball of the foot during one contact.
    const slides = (await page.evaluate(() => (window as any).__lab.footSlide(2.5))) as number[]
    const worst = Math.max(...slides)
    console.log(`foot slide while planted: worst ${worst.toFixed(1)} cm over ${slides.length} samples`)
    expect(worst).toBeLessThan(8)
    await shot(page, 'character-walk-side')
    await page.waitForFunction(() => !(window as any).__lab.state().walking, null, { timeout: 15_000 })
    // One full stride, eight evenly spaced moments, held still and seen from the side.
    await lab(page, "setView('side')")
    for (let i = 0; i < 8; i++) {
      await lab(page, `holdWalk(${i / 8})`)
      await page.waitForTimeout(150)
      await shot(page, `character-walk-stride-${i}`)
      const s = await labState(page)
      // The trailing foot rolls onto its toes (heel up): the ball joint then sits up to about 4 cm above the floor
      // while the toe tip touches it (character-walk-stride-6.png), so the limit is 5 cm.
      expect(s.body.feet, `stride ${i}: a foot on the floor`).toBeLessThan(0.05)
      expect(s.body.head, `stride ${i}: head height`).toBeGreaterThan(1.45)
    }
    await lab(page, 'reset()')
  })
})

test.describe('in the game', () => {
  test.beforeEach(async ({ page }) => {
    await signInPlaytester(page)
    await enterGame(page)
    await page.waitForFunction(() => (window as any).__mm.debugCharacter() !== null)
    await page.evaluate(() => (window as any).__mm.debugStayHome())
  })

  const butler = (page: Page) => page.evaluate(() => (window as any).__mm.debugCharacter())

  test('the butler turns to face the detective in conversation, from different sides', async ({ page }) => {
    for (const [name, x, z] of [['west', -2.9, 2.9], ['east', -0.35, 2.75]] as const) {
      if (name === 'east') {
        await walkTo(page, -3.3, 0.0, 0.4)
        await walkTo(page, 2.6, -0.3, 0.4)
        await walkTo(page, 2.95, 2.2, 0.4)
      }
      await walkTo(page, x, z, 0.35)
      await page.waitForTimeout(2200) // he notices, turns, settles
      const b = await butler(page)
      await face(page, b.position[0], 1.5, b.position[2])
      await expect(prompt(page)).toHaveText(/Talk to Arthur Graves/)
      await press(page, 'e')
      await page.getByLabel('Your question').fill('Where were you at ten o’clock?')
      await page.getByLabel('Your question').press('Enter')
      await page.waitForTimeout(900)
      const now = await butler(page)
      const me = await state(page)
      const toMe = Math.atan2(me.x - now.position[0], me.z - now.position[2])
      expect(angleBetween(now.bodyFacing, toMe), `${name}: body facing vs direction to the detective`).toBeLessThan(25)
      // Dialogue framing: the talk panel keeps to the lower third, and he is framed above it from the top of his head
      // to his waist, with the warm key light on his face.
      const framing = await page.evaluate(() => (window as any).__mm.debugFraming())
      const view = (await page.locator('canvas.view').boundingBox())!
      const panel = (await page.locator('.talk').boundingBox())!
      const panelTop = (panel.y - view.y) / view.height
      console.log(`${name}: crown at ${framing.crown.toFixed(3)}, waist at ${framing.waist.toFixed(3)}, panel top at ` +
        `${panelTop.toFixed(3)} of the view height; field of view ${framing.fov.toFixed(1)} degrees; key light ${framing.light.toFixed(2)}`)
      expect(panelTop, `${name}: the talk panel stays in the lower third`).toBeGreaterThan(0.66)
      expect(framing.crown, `${name}: the top of his head is in view`).toBeGreaterThan(0.02)
      expect(framing.crown, `${name}: ...near the top of the view`).toBeLessThan(0.2)
      expect(framing.waist, `${name}: his waist is above the panel`).toBeLessThan(panelTop)
      expect(Math.abs(framing.across - 0.5), `${name}: he is in the middle of the view`).toBeLessThan(0.08)
      expect(framing.light, `${name}: key light on`).toBeGreaterThan(1)
      await shot(page, `npc-dialogue-${name}`)
      await savePicture(`${out}npc-dialogue-${name}-panel.png`, await page.screenshot())
      await expect(page.getByLabel('Your question')).toBeEnabled({ timeout: 30_000 })
      if (name === 'west') {
        // The mouth from the conversation camera: closed, an open vowel and a round vowel, each held still.
        for (const [shape, viseme] of [['closed', 'viseme_sil'], ['open-vowel', 'viseme_aa'], ['round-vowel', 'viseme_O']] as const) {
          await page.evaluate((v) => (window as any).__mm.debugHoldViseme(v), viseme)
          await page.waitForTimeout(450)
          const face = await butler(page)
          if (viseme !== 'viseme_sil') expect(face.face[viseme], `${shape}: the shape is held`).toBeGreaterThan(0.25)
          expect(face.face.jawOpen ?? 0, `${shape}: the jaw stays below the speech limit`).toBeLessThanOrEqual(0.25)
          await savePicture(`${out}npc-speech-${shape}.png`, await page.screenshot())
        }
        await page.evaluate(() => (window as any).__mm.debugHoldViseme(null))
      }
      await page.keyboard.press('Escape')
      await expect(page.locator('.talk')).toHaveCount(0)
      await page.waitForTimeout(700)
      const after = await page.evaluate(() => (window as any).__mm.debugFraming())
      expect(after.fov, `${name}: the view widens again after the conversation`).toBeCloseTo(72, 0)
      expect(after.light, `${name}: key light off after the conversation`).toBeLessThan(0.05)
    }
  })

  test('conversation framing also holds when it starts from across the room', async ({ page }) => {
    // The far case: the detective 2.4 m from him (the talk reach is 2.6 m), towards the middle of the room.
    const home = await butler(page)
    const [bx, , bz] = home.position as number[]
    const away = Math.hypot(bx!, bz!)
    const x = bx! - (bx! / away) * 2.4
    const z = bz! - (bz! / away) * 2.4
    await walkTo(page, x, z, 0.35)
    await page.waitForTimeout(2200)
    const b = await butler(page)
    await face(page, b.position[0], 1.5, b.position[2])
    const me = await state(page)
    const distance = Math.hypot(me.x - b.position[0], me.z - b.position[2])
    await expect(prompt(page)).toHaveText(/Talk to Arthur Graves/)
    await press(page, 'e')
    await page.getByLabel('Your question').fill('Where were you at ten o’clock?')
    await page.getByLabel('Your question').press('Enter')
    await page.waitForTimeout(900)
    const framing = await page.evaluate(() => (window as any).__mm.debugFraming())
    const view = (await page.locator('canvas.view').boundingBox())!
    const panel = (await page.locator('.talk').boundingBox())!
    const panelTop = (panel.y - view.y) / view.height
    console.log(`far (${distance.toFixed(2)} m): crown at ${framing.crown.toFixed(3)}, waist at ${framing.waist.toFixed(3)}, ` +
      `panel top at ${panelTop.toFixed(3)}; field of view ${framing.fov.toFixed(1)} degrees`)
    expect(framing.crown, 'far: the top of his head is near the top of the view').toBeLessThan(0.2)
    expect(framing.waist, 'far: his waist is above the panel').toBeLessThan(panelTop)
    await savePicture(`${out}npc-dialogue-far-panel.png`, await page.screenshot())
  })

  test('the first examination shows the mark the text names: livid marks at the throat', async ({ page }) => {
    // Walk up to the body beside its head, as a player does before examining it (the case test's route).
    const lying = await page.evaluate(() => (window as any).__mm.debugBody())
    const [hx, , hz] = lying.focus[0] as number[]
    await walkTo(page, 1.5, -0.3, 0.35)
    await walkTo(page, lying.bounds.minX - 0.35, hz!, 0.3)
    await face(page, hx!, 0.15, hz!)
    const at = await page.evaluate(() => (window as any).__mm.debugShowWound('Livid marks ring his throat.'))
    expect(at, 'a throat mark was placed').not.toBeNull()
    await shot(page, 'body-throat-mark')
  })

  test('render-scale changes never show a black frame', async ({ page }) => {
    await face(page, 0, 1.3, 4)
    await page.evaluate(() => (window as any).__mm.debugScaleStress(240))
    for (let i = 0; i < 8; i++) await shot(page, `render-scale-stress-${i}`)
  })

  test('picking up, reading and putting back the letter, repeatedly and after a reload', async ({ page }) => {
    const hands = () => page.evaluate(() => (window as any).__mm.debugHands())
    const goToLetter = async () => {
      await walkTo(page, 0.4, -1.0, 0.35)
      await walkTo(page, 1.2, -2.6)
      await face(page, 1.7, 0.97, -1.7)
      await expect(prompt(page)).toHaveText(/Pick up: an unfinished letter/)
    }
    for (const round of [1, 2, 3, 4]) {
      if (round === 4) {
        await page.reload()
        await enterGame(page)
      }
      await goToLetter()
      const tag = round === 1 ? '' : `-round${round}`
      await shot(page, `first-person-letter-before${tag}`)
      // A focus change can release the mouse and pause the game (as it should); a player would click Resume.
      await face(page, 1.7, 0.97, -1.7)
      await expect(prompt(page), 'still aiming at the letter just before pressing E').toHaveText(/Pick up: an unfinished letter/)
      await page.keyboard.press('e')
      await page.waitForTimeout(150)
      expect((await hands()).state).toBe('lifting')
      await shot(page, `first-person-letter-reach${tag}`)
      await page.waitForTimeout(350)
      await shot(page, `first-person-letter-lift${tag}`)
      await expect(page.locator('.inspect h3')).toHaveText('An unfinished letter')
      expect(await hands()).toMatchObject({ holding: true, state: 'held' })
      await shot(page, `first-person-letter-hold${tag}`)
      await page.waitForTimeout(1200)
      await shot(page, `first-person-letter-read${tag}`)
      if (round === 1) {
        // Turned over, the hands let go; turned back, they take it again.
        for (let i = 0; i < 3; i++) await press(page, 'ArrowLeft')
        await page.waitForTimeout(600)
        expect((await hands()).shown).toBeLessThan(0.05)
        await shot(page, 'first-person-letter-turned')
        for (let i = 0; i < 3; i++) await press(page, 'ArrowRight')
        await page.waitForTimeout(600)
        expect((await hands()).shown).toBeGreaterThan(0.95)
      }
      await page.keyboard.press('e')
      await page.waitForTimeout(200)
      expect((await hands()).state).toBe('lowering')
      await shot(page, `first-person-letter-putdown${tag}`)
      await page.waitForFunction(() => (window as any).__mm.debugHands().state === 'world', null, { timeout: 5000 })
      await page.waitForTimeout(300)
      await shot(page, `first-person-after-release${tag}`)
      expect((await state(page)).inspecting).toBe(false)
    }
  })
})
