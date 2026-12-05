// Quiz Showdown Playwright runs: real Microsoft Edge, headed, one worker, the Quiz Showdown server (port 3102) and
// its own output folder, so these runs never collide with the other games' suites.
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests/e2e',
  testMatch: /quiz-.*\.spec\.ts$/,
  timeout: 300_000,
  workers: 1,
  reporter: [['list']],
  outputDir: '../var/quiz/playwright',
  use: {
    baseURL: process.env.QUIZ_WEB_URL ?? 'http://localhost:3102',
    channel: 'msedge',
    headless: process.env.HEADLESS === '1',
    viewport: { width: 1400, height: 860 },
    launchOptions: {
      args: ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
    },
  },
})
