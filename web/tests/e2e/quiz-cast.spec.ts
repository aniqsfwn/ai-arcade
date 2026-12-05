// Quiz Showdown cast check: the host (Vivi Volt) next to the rookie (Pip Parker). Each character is loaded alone in
// the lab and shot from the same fixed "lineup" cameras, so the pictures can be set side by side at the same scale:
// front, three-quarter and flat-black silhouette, plus four states from the question camera. Vivi also gets her face
// views and all twelve expressions. Pictures go to var/pictures/quiz/phase2-vivi-v2/ for review by eye.
// It also fails if a face sidecar drives mouthClose above 0.6 or opens the jaw beyond 0.3 in any speech shape.
import { expect, test, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { signIn } from './quiz-helpers'

const shots = fileURLToPath(new URL('../../../var/pictures/quiz/phase2-vivi-v2/', import.meta.url))
mkdirSync(shots, { recursive: true })

type Weights = Record<string, number>
type Lab = {
  ready: Promise<void>, blinking: boolean, setView(v: string): void, setExpression(n: string, instant?: boolean): void,
  lookAt(w: string): void, influences(): Weights, stats(): Record<string, unknown>,
  setSilhouette(on: boolean): void, setSpeech(e: string, v: string, instant?: boolean): void,
  sheet: { expressions: Record<string, Weights>, speech: Record<string, Record<string, Weights>> } | null,
}
const setView = (page: Page, v: string) => page.evaluate((v) => (window as unknown as { __quizLab: Lab }).__quizLab.setView(v), v)
const setExpression = (page: Page, e: string) =>
  page.evaluate((e) => (window as unknown as { __quizLab: Lab }).__quizLab.setExpression(e), e)
const setSpeech = (page: Page, e: string, v: string) =>
  page.evaluate(([e, v]) => (window as unknown as { __quizLab: Lab }).__quizLab.setSpeech(e!, v!), [e, v])
const setSilhouette = (page: Page, on: boolean) =>
  page.evaluate((on) => (window as unknown as { __quizLab: Lab }).__quizLab.setSilhouette(on), on)
const influences = (page: Page) => page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.influences())
const stats = (page: Page) => page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.stats())

async function open(page: Page, character: string, errors: string[]) {
  await page.goto(`/games/quiz/lab?bare&character=${character}&fps=60`)
  await expect.poll(() => page.evaluate(() => (window as unknown as { __quizLab?: Lab }).__quizLab !== undefined),
    { timeout: 120_000 }).toBe(true)
  await page.evaluate(async () => {
    const l = (window as unknown as { __quizLab: Lab }).__quizLab
    await l.ready
    l.blinking = false
  })
  expect(errors).toEqual([])
}

async function shot(page: Page, name: string, ms = 800) {
  await page.waitForTimeout(ms)
  await page.locator('canvas').screenshot({ path: `${shots}${name}.png` })
}

function limits(sheet: NonNullable<Lab['sheet']>) {
  let close = 0
  let jaw = 0
  for (const w of Object.values(sheet.expressions)) close = Math.max(close, w.mouthClose ?? 0)
  for (const byViseme of Object.values(sheet.speech)) {
    for (const w of Object.values(byViseme)) {
      close = Math.max(close, w.mouthClose ?? 0)
      jaw = Math.max(jaw, w.jawOpen ?? 0)
    }
  }
  return { close, jaw }
}

for (const character of ['vivi', 'pip']) {
  test(`${character}: lineup, question camera and limits`, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', (e) => errors.push(String(e)))
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()) })
    await signIn(page)
    await open(page, character, errors)

    const sheet = await page.evaluate(() => (window as unknown as { __quizLab: Lab }).__quizLab.sheet)
    expect(sheet).not.toBeNull()
    const { close, jaw } = limits(sheet!)
    expect(close).toBeLessThanOrEqual(0.6 + 1e-9)
    expect(jaw).toBeLessThanOrEqual(0.3 + 1e-9)
    expect(Object.keys(await influences(page)).length).toBe(48)

    for (const view of ['lineup', 'lineup_three_quarter']) {
      await setView(page, view)
      await shot(page, `${character}_${view}`)
    }
    await setSilhouette(page, true)
    for (const view of ['lineup', 'lineup_three_quarter']) {
      await setView(page, view)
      await shot(page, `${character}_${view}_silhouette`, 400)
    }
    await setSilhouette(page, false)
    await setView(page, 'podium_question')
    for (const expression of ['neutral', 'happy', 'sad', 'surprised']) {
      await setExpression(page, expression)
      await shot(page, `${character}_question_${expression}`, 1000)
    }
    if (character === 'vivi') {
      for (const view of ['face', 'face_three_quarter', 'body', 'body_three_quarter']) {
        await setView(page, view)
        await setExpression(page, 'neutral')
        await shot(page, `vivi_${view}`)
      }
      await setView(page, 'face')
      for (const expression of Object.keys(sheet!.expressions)) {
        await setExpression(page, expression)
        await shot(page, `vivi_face_${expression}`)
      }
      for (const viseme of ['PP', 'EE', 'OO', 'AA']) {
        await setSpeech(page, 'happy', viseme)
        await shot(page, `vivi_speech_happy_${viseme}`)
        const now = await influences(page)
        expect(now.mouthClose ?? 0).toBeLessThanOrEqual(0.6)
      }
      await setView(page, 'body')
      await page.waitForTimeout(2500)
      const numbers = await stats(page)
      writeFileSync(`${shots}vivi_engine_stats.json`, JSON.stringify({ ...numbers, viewport: page.viewportSize(),
        note: 'Measured on the target PC (i5-10400F, RTX 3060 12 GB, 16 GB, 2560 x 1440 at 165 Hz), headed Edge, frame rate capped at 60 by ?fps=60, the only builder running.' }, null, 1))
    }
    expect(errors).toEqual([])
  })
}
