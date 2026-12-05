// Shared helpers for the Quiz Showdown browser tests.
import { expect, type Page } from '@playwright/test'
import { randomBytes } from 'node:crypto'
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const accountFile = fileURLToPath(new URL('../../../var/quiz/playtest-account.json', import.meta.url))

type Account = { email: string, username: string, password: string }

/**
 * Signs in as the Quiz Showdown test player, creating it on first use (kept in var/quiz/, ignored by git). The calls
 * go through the page's own context (same cookies) but without a browser Origin header, because the running
 * development gateway does not list the Quiz Showdown dev server (port 3102) among its allowed origins.
 */
export async function signIn(page: Page): Promise<void> {
  let account: Account | null = existsSync(accountFile) ? JSON.parse(readFileSync(accountFile, 'utf8')) : null
  if (!account) {
    const tag = randomBytes(4).toString('hex')
    account = { email: `quiz.playtest.${tag}@example.com`, username: `quizpt_${tag}`,
      password: `${randomBytes(9).toString('base64url')}-Qz7` }
    const reply = await page.request.post('/api/auth/register', {
      data: { email: account.email, username: account.username, password: account.password, password_again: account.password },
    })
    expect(reply.status()).toBe(201)
    mkdirSync(fileURLToPath(new URL('../../../var/quiz/', import.meta.url)), { recursive: true })
    writeFileSync(accountFile, JSON.stringify(account, null, 1))
  }
  const reply = await page.request.post('/api/auth/login', { data: { email: account.email, password: account.password } })
  expect(reply.status()).toBe(200)
}

/** Signs in through the arcade's own sign-in form, as a player would (the test player from var/quiz/). */
export async function signInWithTheForm(page: Page): Promise<void> {
  await signIn(page) // makes sure the test player exists
  await page.context().clearCookies()
  const account: Account = JSON.parse(readFileSync(accountFile, 'utf8'))
  await page.goto('/login')
  // fill the form only once the page is live: a click before hydration submits the bare form and reloads the page
  await page.waitForFunction(() => !!(document.querySelector('#__nuxt') as unknown as { __vue_app__?: unknown } | null)?.__vue_app__)
  await page.getByLabel('Email').fill(account.email)
  await page.getByLabel('Password', { exact: true }).fill(account.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.waitForURL((url) => url.pathname === '/')
}
