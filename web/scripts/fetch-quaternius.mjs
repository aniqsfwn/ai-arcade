// Downloads the CC0 Quaternius "Universal Animation Library" from its itch.io page (free; no account needed).
// The files arrive through itch.io's "Download Now -> No thanks, just take me to the downloads" flow.
import { chromium } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const out = fileURLToPath(new URL('../../var/downloads/quaternius/', import.meta.url))
const browser = await chromium.launch({ channel: 'msedge', headless: false })
const context = await browser.newContext({ acceptDownloads: true })
const page = await context.newPage()
await page.goto('https://quaternius.itch.io/universal-animation-library', { waitUntil: 'domcontentloaded' })
console.log('page:', await page.title())
const licence = await page.locator('body').innerText()
console.log('mentions CC0:', /CC0|public domain/i.test(licence))
await page.getByText(/Download Now/i).first().click()
const noThanks = page.getByText(/No thanks, just take me to the downloads/i)
if (await noThanks.count()) await noThanks.first().click()
await page.waitForLoadState('domcontentloaded')
await page.waitForTimeout(2000)
const rows = page.locator('.upload')
const count = await rows.count()
const files = []
for (let i = 0; i < count; i++) {
  const row = rows.nth(i)
  const name = (await row.locator('.name, .upload_name').first().innerText().catch(() => '')).trim()
  const size = (await row.locator('.file_size').first().innerText().catch(() => '')).trim()
  files.push({ i, name, size })
}
console.log(JSON.stringify(files, null, 1))
// Take the standard (not Godot/Unreal-specific) package.
const pick = files.find((f) => /universal.?animation.?library/i.test(f.name) && !/godot|unreal|ue5|source/i.test(f.name)) ?? files[0]
console.log('downloading:', pick)
const [download] = await Promise.all([page.waitForEvent('download', { timeout: 180000 }), rows.nth(pick.i).locator('a.download_btn, .download_btn').first().click()])
const target = out + download.suggestedFilename()
await download.saveAs(target)
console.log('saved', target)
await browser.close()
