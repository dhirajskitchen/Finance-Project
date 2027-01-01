import path from 'node:path'
import { defineConfig } from '@playwright/test'

// Starts the built frontend and a backend with made-up data (backend/scripts/e2e_server.py).
const backend = path.resolve(import.meta.dirname, '../backend')
const python =
  process.env.E2E_PYTHON ?? path.join(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
/** Refresh tokens of the signed-in test users, written by the backend script. */
export const SESSIONS = path.resolve(import.meta.dirname, 'node_modules/.cache/e2e-sessions.json')

export default defineConfig({
  testDir: './e2e',
  workers: 2,
  reporter: process.env.CI ? 'github' : 'list',
  timeout: 30_000,
  use: { baseURL: 'http://localhost:4173', trace: 'retain-on-failure' },
  webServer: [
    {
      command: `"${python}" -m scripts.e2e_server "${SESSIONS}"`,
      cwd: backend,
      url: 'http://127.0.0.1:8010/ready',
      timeout: 90_000,
    },
    {
      command: 'npx vite preview --port 4173 --strictPort',
      url: 'http://localhost:4173',
      env: { API_TARGET: 'http://127.0.0.1:8010' },
    },
  ],
})
