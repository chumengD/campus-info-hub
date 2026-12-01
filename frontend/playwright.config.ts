import { existsSync } from 'node:fs';
import { defineConfig } from '@playwright/test';

const venvPython =
  process.platform === 'win32'
    ? '../backend/.venv/Scripts/python.exe'
    : '../backend/.venv/bin/python';
const python = existsSync(venvPython) ? venvPython : 'python';
const baseURL = 'http://127.0.0.1:18753';

export default defineConfig({
  testDir: './tests/e2e',
  use: { baseURL, channel: process.env.PLAYWRIGHT_CHANNEL, trace: 'retain-on-failure' },
  webServer: {
    command: `"${python}" tests/e2e/server.py`,
    url: `${baseURL}/api/health`,
    reuseExistingServer: false,
  },
});
