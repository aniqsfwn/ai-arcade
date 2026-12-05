// Runs the engine benchmark pages in a real, foreground Microsoft Edge window and saves the numbers.
// Usage (with the gateway and the production web server running):  node scripts/engine-bench.mjs
import { chromium } from '@playwright/test'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import os from 'node:os'

const repo = fileURLToPath(new URL('../..', import.meta.url))
const base = process.env.BENCH_URL ?? 'http://localhost:3100'
const account = Object.fromEntries(readFileSync(`${repo}/var/dev-test-account.txt`, 'utf8').trim().split('\n').map((l) => l.split('=')))

const browser = await chromium.launch({
  channel: 'msedge',
  headless: false,
  args: ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
})
const context = await browser.newContext({ viewport: { width: 1400, height: 900 }, deviceScaleFactor: 1 })
const page = await context.newPage()
await page.goto(`${base}/login`)
const status = await page.evaluate(async ({ email, password }) => {
  const reply = await fetch('/api/auth/login', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ email, password }) })
  return reply.status
}, account)
if (status !== 200) throw new Error(`sign-in failed with ${status}`)

const runs = []
for (const [run, engine] of [[1, 'babylon'], [1, 'tres'], [2, 'babylon'], [2, 'tres'], [3, 'babylon'], [3, 'tres']]) {
  await page.goto('about:blank')
  await page.goto(`${base}/bench/${engine}`, { waitUntil: 'load' })
  const result = await (await page.waitForFunction(() => window.__benchResult, null, { timeout: 120000 })).jsonValue()
  const scriptKB = await page.evaluate(() => Math.round(performance.getEntriesByType('resource')
    .filter((e) => e.name.endsWith('.js')).reduce((sum, e) => sum + (e.encodedBodySize || 0), 0) / 1024))
  runs.push({ run, page: engine, ...result, scriptKB })
  console.log(run, engine, `${result.fps} fps, p95 ${result.p95Ms} ms, startup ${result.startupMs} ms, ${scriptKB} KB scripts`)
}
await browser.close()

mkdirSync(`${repo}/docs/midnight-mansion`, { recursive: true })
const out = { date: new Date().toISOString(), machine: { cpu: os.cpus()[0]?.model, ramGB: Math.round(os.totalmem() / 2 ** 30) }, browser: 'Microsoft Edge (Playwright, headed, production build)', runs }
writeFileSync(`${repo}/docs/midnight-mansion/engine-benchmark.json`, JSON.stringify(out, null, 2))
console.log('saved docs/midnight-mansion/engine-benchmark.json')
