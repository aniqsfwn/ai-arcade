// Midnight Mansion's leaderboard page: reached from the game page, it shows the gateway's rule, the top rows and the
// signed-in player's own row (the saved playtest player has finished cases: mystery-case.spec.ts).
import { expect, test } from '@playwright/test'
import { signInPlaytester } from './helpers'

test('the mystery leaderboard shows the rule, the top rows and the player', async ({ page }) => {
  await signInPlaytester(page)
  await page.goto('/games/mystery')
  const link = page.getByRole('link', { name: 'Leaderboard' })
  await expect(link).toBeVisible({ timeout: 60_000 })
  await link.click()
  await expect(page).toHaveURL(/\/games\/mystery\/leaderboard$/)
  await expect(page.getByRole('heading', { name: 'Midnight Mansion leaderboard' })).toBeVisible()
  await expect(page.getByText(/Most cases solved, then fewest questions used/)).toBeVisible({ timeout: 15_000 })
  await expect(page.locator('table tbody tr').first()).toBeVisible()
  const me = page.locator('tr.me, p.mine')
  await expect(me.first()).toBeVisible()
  console.log(`board rows: ${await page.locator('table tbody tr').count()}; mine: ${(await me.first().textContent())?.replace(/\s+/g, ' ').trim()}`)
})
