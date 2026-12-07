import { defineConfig } from '@playwright/test'
import { mkdirSync, readdirSync, copyFileSync, mkdtempSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const apiPort = 8017
const uiPort = 5177
const python = process.env.SUPPORTIQ_E2E_PYTHON || 'python'

// OneDrive can cause Windows directory scanners to report test files as
// reparse points. Discover regular copies without moving the working sources.
function browserTestsPath() {
  const root = dirname(fileURLToPath(import.meta.url))
  const source = join(root, 'tests', 'e2e')
  if (process.platform !== 'win32') return source
  const inherited = process.env.SUPPORTIQ_E2E_STAGING
  if (inherited) return inherited
  const cache = join(root, '.cache')
  mkdirSync(cache, { recursive: true })
  const staged = mkdtempSync(join(cache, 'playwright-'))
  for (const name of readdirSync(source).filter((entry) => entry.endsWith('.spec.ts'))) {
    copyFileSync(join(source, name), join(staged, name))
  }
  process.env.SUPPORTIQ_E2E_STAGING = staged
  return staged
}

export default defineConfig({
  testDir: browserTestsPath(),
  workers: 1,
  timeout: process.platform === 'win32' ? 90000 : 45000,
  use: { baseURL: `http://127.0.0.1:${uiPort}`, browserName: 'chromium' },
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port ${apiPort}`,
      cwd: '../backend',
      url: `http://127.0.0.1:${apiPort}/api/health`,
      timeout: 60000,
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${uiPort} --strictPort`,
      url: `http://127.0.0.1:${uiPort}`,
      env: { SUPPORTIQ_VITE_API_TARGET: `http://127.0.0.1:${apiPort}` },
    },
  ],
})
