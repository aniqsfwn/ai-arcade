// Shared helpers for the Midnight Mansion playtests. Mouse-look cannot be captured by automation, so the tests aim
// with the page's playtest hook (?playtest), which only turns the camera; every action still goes through the normal
// input path.
import { expect, type Page } from '@playwright/test'
import sharp from 'sharp'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

export const shots = fileURLToPath(new URL('../../../var/pictures/mystery/playtest/', import.meta.url))
mkdirSync(shots, { recursive: true })

export type State = { x: number; y: number; z: number; target: string | null; world: Record<string, string>;
  inspecting: boolean; doorAngle: number; drawerZ: number; fps: number; drawCalls: number; active: boolean;
  room: 'hall' | 'library' | 'study'; rooms: string[]; studyDoorAngle: number; studyDoorOpenness: number;
  studyDrawer: number; studyLocked: boolean }

export const state = (page: Page) => page.evaluate(() => (window as any).__mm.debugState() as State)
export const face = async (page: Page, x: number, y: number, z: number) => {
  await ensureActive(page)
  await page.evaluate(([a, b, c]) => (window as any).__mm.debugFace(a, b, c), [x, y, z] as const)
}
export const prompt = (page: Page) => page.locator('.prompt')

/** Losing window focus releases the mouse and pauses the game (as it should); a player would click Resume. */
export async function ensureActive(page: Page) {
  if (await page.evaluate(() => (window as any).__mm.debugState().active)) return
  await page.getByRole('button', { name: /Resume|Enter the library/ }).click()
  await page.waitForFunction(() => (window as any).__mm.debugState().active === true)
}

export async function press(page: Page, key: string) {
  await ensureActive(page)
  await page.keyboard.press(key)
}

export async function hold(page: Page, key: string, ms: number) {
  await ensureActive(page)
  await page.keyboard.down(key)
  await page.waitForTimeout(ms)
  await page.keyboard.up(key)
}

export async function walkTo(page: Page, x: number, z: number, tolerance = 0.25) {
  for (let i = 0; i < 40; i++) {
    const s = await state(page)
    const distance = Math.hypot(x - s.x, z - s.z)
    if (distance < tolerance) return
    await face(page, x, 1.65, z)
    await hold(page, 'w', Math.min(400, distance * 500))
  }
}

export async function enterGame(page: Page) {
  await page.goto('/games/mystery?playtest')
  const enter = page.getByRole('button', { name: /Enter the library|Resume/ })
  await enter.waitFor({ timeout: 120_000 })
  await enter.click()
  await page.waitForFunction(() => (window as any).__mm?.debugState().active === true)
}

/** A fresh player every run (the gateway allows ten sign-ups an hour from one address). */
export async function signUp(page: Page) {
  await page.goto('/login')
  const stamp = String(Date.now())
  const status = await page.evaluate(async (stamp) => {
    const reply = await fetch('/api/auth/register', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ email: `playtest.${stamp}@example.com`, username: `pt${stamp.slice(-9)}`,
        password: 'amber-lantern-quietly-7', password_again: 'amber-lantern-quietly-7' }),
    })
    return reply.status
  }, stamp)
  expect(status).toBe(201)
}

/**
 * Signs in as the saved playtest player, creating it the first time. For tests that do not need a fresh case, so
 * repeated runs stay inside the sign-up limit. The account lives in var/ (ignored by git).
 */
export async function signInPlaytester(page: Page) {
  const file = fileURLToPath(new URL('../../../var/playtest-account.json', import.meta.url))
  await page.goto('/login')
  if (existsSync(file)) {
    const account = JSON.parse(readFileSync(file, 'utf8')) as { email: string; password: string }
    const status = await page.evaluate(async (account) => {
      const reply = await fetch('/api/auth/login', {
        method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(account),
      })
      return reply.status
    }, account)
    if (status === 200) return
  }
  const stamp = String(Date.now())
  const account = { email: `playtester.${stamp}@example.com`, password: `amber-lantern-quietly-${stamp.slice(-4)}` }
  const status = await page.evaluate(async ([account, stamp]) => {
    const reply = await fetch('/api/auth/register', {
      method: 'POST', headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ ...account, username: `tester${stamp.slice(-8)}`, password_again: account.password }),
    })
    return reply.status
  }, [account, stamp] as const)
  expect(status).toBe(201)
  writeFileSync(file, JSON.stringify(account))
}

/**
 * Starts a fresh case for the signed-in player (the game opens the newest open case). Tests that question the butler
 * need one: every run spends questions, and an old case runs out of them (the service then refuses, as it should).
 * The gateway allows ten new cases an hour per player. The murder happens in `room` (the library unless a test asks
 * for the study): the service honours that only with the practice model, which every test runs on.
 */
export async function newCase(page: Page, room: 'library' | 'study' = 'library') {
  const status = await page.evaluate(async (room) => (await fetch('/api/games/mystery/games', {
    method: 'POST', headers: { 'content-type': 'application/json' },
    body: JSON.stringify({ difficulty: 'easy', murder_room: room }) })).status, room)
  expect(status, 'a new case').toBe(201)
}

/**
 * Brightness of what the 3D canvas actually shows (from a real screenshot, not game state): mean and spread of the
 * pixel luminance, 0 to 255. A black or blank frame has a very low mean and almost no spread.
 */
export async function frameStats(page: Page, path?: string) {
  const canvas = page.locator('canvas.view')
  const png = await canvas.screenshot()
  if (path) await savePicture(path, png)
  const { channels } = await sharp(png).removeAlpha().greyscale().stats()
  return { mean: Math.round(channels[0]!.mean * 10) / 10, spread: Math.round(channels[0]!.stdev * 10) / 10 }
}

/**
 * Writes a picture, retrying for a moment if another program (a file indexer, an image viewer) holds the old file
 * open: on this machine a write was seen to fail that way while nothing was wrong with the game.
 */
export async function savePicture(path: string, png: Buffer) {
  for (let attempt = 1; ; attempt++) {
    try {
      writeFileSync(path, png)
      return
    } catch (error) {
      if (attempt >= 10) throw error
      await new Promise((resolve) => setTimeout(resolve, 300))
    }
  }
}

/** A frame counts as visible when it has real content: not near-black, not a flat colour. */
export const visible = (s: { mean: number; spread: number }) => s.mean > 6 && s.spread > 4

export type View = { clues: { id: string; title: string; text: string; source: string }[];
  suspects: { id: string; name: string; role: string; outfit: string; personality: string }[];
  weapons: { id: string; name: string }[]; status: string; murder_room: string; victim: { name: string } }
export const gameView = (page: Page) => page.evaluate(() => (window as any).__mm.view as View)

/** The player's reasoning: which suspect's description shares the most words with the trace on the body. */
export function whoseTrace(trace: string, suspects: View['suspects']) {
  const stop = new Set('a an the of with and in from for to its is on at by used kind only left half fine single small her his their into over one caught victim cuff'.split(' '))
  const words = (t: string) => new Set((t.toLowerCase().match(/[a-z]+/g) ?? []).filter((w) => !stop.has(w) && w.length > 2).map((w) => w.replace(/s$/, '')))
  const clue = words(trace)
  const scored = suspects.map((s) => ({ s, n: [...words(`${s.outfit} ${s.role} ${s.personality}`)].filter((w) => clue.has(w)).length }))
  scored.sort((a, b) => b.n - a.n)
  return scored[0]!.s
}
