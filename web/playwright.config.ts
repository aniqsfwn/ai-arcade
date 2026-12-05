// Autonomous playtests: real Microsoft Edge, headed (a real GPU, no background throttling), one worker.
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests/e2e',
  timeout: 240_000,
  workers: 1,
  reporter: [['list']],
  outputDir: '../var/playwright',
  use: {
    baseURL: process.env.ARCADE_URL ?? 'http://localhost:3100',
    channel: 'msedge',
    headless: process.env.HEADLESS === '1',
    viewport: { width: 1400, height: 860 },
    launchOptions: {
      args: ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
    },
  },
})
