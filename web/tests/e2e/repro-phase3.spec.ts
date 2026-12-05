// Reproduction of the three phase 3 failures, through the real controls, recording console output, scene state and
// the brightness of every captured frame. Kept as a diagnostic: run it when one of these regresses.
import { expect, test, type Page } from '@playwright/test'
import { enterGame, face, frameStats, press, prompt, signInPlaytester, walkTo } from './helpers'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const out = fileURLToPath(new URL('../../../var/repro/', import.meta.url))
mkdirSync(out, { recursive: true })

const sceneState = (page: Page) => page.evaluate(() => {
  const mm = (window as any).__mm
  const scene = mm.scene
  const cam = scene.activeCamera
  return {
    camera: cam ? { name: cam.name, position: cam.globalPosition.asArray().map((n: number) => +n.toFixed(2)), minZ: cam.minZ, disposed: cam.isDisposed?.() } : null,
    meshes: scene.meshes.length, activeMeshes: scene.getActiveMeshes().length, frame: mm.engine.frameId,
    disposed: scene.isDisposed, inspecting: mm.debugState().inspecting, hands: mm.debugHands?.() ?? null,
    renderingGroups: [...new Set(scene.meshes.filter((m: any) => m.isEnabled() && m.isVisible).map((m: any) => m.renderingGroupId))],
  }
})

for (const cap of [0, 60, 30] as const) test(`reproduce at frame cap ${cap}: NPC facing, letter pickup frames`, async ({ page }) => {
  test.setTimeout(240_000)
  const log: string[] = []
  page.on('console', (m) => log.push(`[${m.type()}] ${m.text()}`))
  page.on('pageerror', (e) => log.push(`[pageerror] ${e.message}`))
  await signInPlaytester(page)
  await page.evaluate((cap) => localStorage.setItem('mm-settings-v1', JSON.stringify({ frameCap: cap })), cap)
  await enterGame(page)
  await page.waitForFunction(() => (window as any).__mm.debugCharacter() !== null)
  const report: Record<string, unknown> = {}

  // 1. Talk to the butler from beside him and photograph his face.
  await walkTo(page, -2.9, 2.9, 0.35)
  await page.waitForTimeout(1500)
  const b = await page.evaluate(() => (window as any).__mm.debugCharacter())
  await face(page, b.position[0], 1.45, b.position[2])
  await expect(prompt(page)).toHaveText(/Talk to Arthur Graves/)
  await press(page, 'e')
  await page.getByLabel('Your question').fill('Where were you at ten?')
  await page.getByLabel('Your question').press('Enter')
  await page.waitForTimeout(1200)
  report.dialogue = await frameStats(page, `${out}cap${cap}-npc-dialogue.png`)
  await page.keyboard.press('Escape')
  await page.waitForTimeout(500)

  // 3. Pick up the letter with the real controls; photograph each moment.
  await walkTo(page, -3.3, 0.0, 0.4)
  await walkTo(page, 0.4, -1.0, 0.35)
  await walkTo(page, 1.2, -2.6)
  await face(page, 1.7, 0.97, -1.7)
  await expect(prompt(page)).toHaveText(/Pick up: an unfinished letter/)
  report.before = { frame: await frameStats(page, `${out}cap${cap}-letter-0-before.png`), scene: await sceneState(page) }
  await page.keyboard.press('e')
  for (const [i, ms] of [[1, 0], [2, 100], [3, 400], [4, 1200]] as const) {
    if (ms) await page.waitForTimeout(ms)
    report[`after_${ms}ms`] = { frame: await frameStats(page, `${out}cap${cap}-letter-${i}-after-${ms}ms.png`), scene: await sceneState(page) }
  }
  await page.keyboard.press('e')
  await page.waitForTimeout(800)
  report.released = { frame: await frameStats(page, `${out}cap${cap}-letter-5-released.png`), scene: await sceneState(page) }
  report.console = log
  await page.screenshot({ path: `${out}cap${cap}-fullpage-check.png` })
  writeFileSync(`${out}cap${cap}-report.json`, JSON.stringify(report, null, 2))
  console.log(cap, JSON.stringify(Object.fromEntries(Object.entries(report).filter(([k]) => k !== 'console').map(([k, v]: any) => [k, v.frame ?? v]))))
})
