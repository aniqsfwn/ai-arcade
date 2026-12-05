// Fridge Wars faces: game code never drives mouthClose. This test needs no browser: it reads the kitchen's
// game code and fails if any of it names the key outside the list that forbids it.
import { expect, test } from '@playwright/test'
import { readdirSync, readFileSync, statSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { join, relative } from 'node:path'
import { drivable, NOT_DRIVEN } from '../../app/kitchen/faceKeys'

const web = fileURLToPath(new URL('../..', import.meta.url))
const GAME_CODE = ['app/kitchen', 'app/components/kitchen', 'app/pages/games/kitchen']

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name)
    return statSync(path).isDirectory() ? files(path) : /\.(ts|vue|js)$/.test(name) ? [path] : []
  })
}

test('the game never drives mouthClose', () => {
  expect(NOT_DRIVEN).toContain('mouthClose')
  expect(drivable('mouthClose')).toBe(false)
  expect(drivable('viseme_BMP')).toBe(true)
  const offenders = GAME_CODE.flatMap((dir) => files(join(web, dir)))
    .filter((path) => !path.endsWith('faceKeys.ts'))
    .filter((path) => readFileSync(path, 'utf8').includes('mouthClose'))
    .map((path) => relative(web, path))
  expect(offenders, 'game code must not name mouthClose').toEqual([])
})
