// Fridge Wars Playwright runs: real Microsoft Edge, headed, one worker, my own server (port 3101) and my own output
// folder, so these runs never collide with the Midnight Mansion suite.
import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: 'tests/e2e',
  testMatch: /kitchen-.*\.spec\.ts$/,
  timeout: 300_000,
  workers: 1,
  reporter: [['list']],
  outputDir: '../var/kitchen/playwright',
  use: {
    baseURL: process.env.KITCHEN_WEB_URL ?? 'http://localhost:3101',
    channel: 'msedge',
    headless: process.env.HEADLESS === '1',
    viewport: { width: 1400, height: 860 },
    launchOptions: {
      args: ['--disable-background-timer-throttling', '--disable-renderer-backgrounding', '--disable-backgrounding-occluded-windows'],
    },
  },
})
