// Quiz Showdown phase 2: one character validated in the engine. Loads the exported model in the character lab,
// checks that its face shapes are present and drive the mesh, and saves pictures of the views and of three
// clearly different expressions for review by eye (var/pictures/quiz/phase2-pip-v14/).
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { signIn } from './quiz-helpers'

const shots = fileURLToPath(new URL('../../../var/pictures/quiz/phase2-pip-v14/', import.meta.url))
mkdirSync(shots, { recursive: true })

type Lab = {
  ready: Promise<void>, blinking: boolean, setView(v: string): void, setExpression(n: string, instant?: boolean): void,
  lookAt(w: string): void, influences(): Record<string, number>, stats(): Record<string, unknown>,
  setSilhouette(on: boolean): void, setSpeech(e: string, v: string, instant?: boolean): void,
}

const lab = (page: Page) => page.evaluate(() => (window as unknown as { __quizLab?: Lab }).__quizLab !== undefined)

async function settle(page: Page, ms = 700) {
  await page.waitForTimeout(ms)
}

test('Pip in the engine: views and expressions', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(String(e)))
  page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
  await signIn(page)
  await page.goto('/games/quiz/lab?bare&character=pip&fps=60')
  await expect.poll(() => lab(page), { timeout: 120_000 }).toBe(true)
  await page.evaluate(async () => {
    const l = (window as unknown as { __quizLab: Lab }).__quizLab
    await l.ready
    l.blinking = false
  })
  const canvas = page.locator('canvas')

  const influences = await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.influences())
  expect(Object.keys(influences).length).toBe(48)

  for (const view of ['body', 'body_three_quarter', 'face', 'face_three_quarter']) {
    await page.evaluate((v) => (window as unknown as { __quizLab: Lab }).__quizLab.setView(v), view)
    await settle(page)
    await canvas.screenshot({ path: `${shots}engine_${view}.png` })
  }
  // the planned show cameras at their real distance, with the expressions the review asked for
  for (const view of ['podium_wide', 'podium_question']) {
    await page.evaluate((v) => (window as unknown as { __quizLab: Lab }).__quizLab.setView(v), view)
    for (const expression of ['neutral', 'happy', 'sad', 'frustrated']) {
      await page.evaluate((e) => (window as unknown as { __quizLab: Lab }).__quizLab.setExpression(e), expression)
      await settle(page, 1000)
      await canvas.screenshot({ path: `${shots}engine_${view}_${expression}.png` })
    }
  }
  // the lids follow the eyes: looking up raises them (eyeLookUp), looking down lowers them (eyeLookDown)
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setView('face'))
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setExpression('neutral'))
  for (const where of ['up', 'down']) {
    await page.evaluate((w) => (window as unknown as { __quizLab: Lab }).__quizLab.lookAt(w), where)
    await settle(page, 900)
    const now = await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.influences())
    expect(where === 'up' ? now.eyeLookUpLeft : now.eyeLookDownLeft).toBeGreaterThan(0.4)
    await canvas.screenshot({ path: `${shots}engine_face_look_${where}.png` })
  }
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.lookAt('camera'))
  for (const expression of ['neutral', 'happy', 'sad', 'frustrated', 'confident', 'confused', 'nervous', 'thinking',
    'surprised', 'curious', 'excited', 'laughing']) {
    await page.evaluate((e) => (window as unknown as { __quizLab: Lab }).__quizLab.setExpression(e), expression)
    await settle(page)
    const now = await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.influences())
    if (expression === 'happy') expect(now.mouthSmileLeft).toBeGreaterThan(0.95)
    if (expression === 'surprised') expect(now.jawOpen).toBeGreaterThan(0.5)
    if (expression === 'sad') expect(now.mouthFrownLeft).toBeGreaterThan(0.95)
    await canvas.screenshot({ path: `${shots}engine_face_${expression}.png` })
  }
  // speech shapes over two expressions: the closure (PP) over the open-mouthed happy face, open (AA) over frustrated
  for (const [expression, viseme] of [['happy', 'PP'], ['happy', 'AA'], ['frustrated', 'PP'], ['frustrated', 'AA'], ['happy', 'FF'], ['frustrated', 'OO']]) {
    await page.evaluate(([e, v]) => (window as unknown as { __quizLab: Lab }).__quizLab.setSpeech(e!, v!), [expression, viseme])
    await settle(page)
    const now = await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.influences())
    if (viseme === 'PP' && expression === 'happy') expect(now.mouthClose).toBeCloseTo(now.jawOpen, 2)
    await canvas.screenshot({ path: `${shots}engine_speech_${expression}_${viseme}.png` })
  }
  // the same expressions as flat-black silhouettes on white
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setSilhouette(true))
  for (const view of ['face', 'face_three_quarter']) {
    await page.evaluate((v) => (window as unknown as { __quizLab: Lab }).__quizLab.setView(v), view)
    for (const expression of ['neutral', 'happy', 'surprised', 'sad']) {
      await page.evaluate((e) => (window as unknown as { __quizLab: Lab }).__quizLab.setExpression(e), expression)
      await settle(page)
      await canvas.screenshot({ path: `${shots}engine_silhouette_${view}_${expression}.png` })
    }
  }
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setView('body'))
  await settle(page, 300)
  await canvas.screenshot({ path: `${shots}engine_silhouette_body.png` })
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setSilhouette(false))
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setView('face_three_quarter'))
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setExpression('happy'))
  await settle(page)
  await canvas.screenshot({ path: `${shots}engine_face_three_quarter_happy.png` })
  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.lookAt('left'))
  await settle(page, 300)
  await canvas.screenshot({ path: `${shots}engine_face_three_quarter_look_left.png` })

  await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.setView('body'))
  await page.waitForTimeout(3000)
  const stats = await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.stats())
  expect((stats.animations as string[])).toContain('face_test')
  writeFileSync(`${shots}engine_stats.json`, JSON.stringify({ ...stats, viewport: page.viewportSize(),
    note: 'Measured on the target PC (i5-10400F, RTX 3060 12 GB, 16 GB, 2560 x 1440 at 165 Hz), headed Edge, frame rate capped at 60 by ?fps=60, the only builder running.' }, null, 1))
  expect(errors).toEqual([])
})
