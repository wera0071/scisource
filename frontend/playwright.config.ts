import { defineConfig } from "@playwright/test"

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  use: { baseURL: "http://127.0.0.1:15173" },
  webServer: [
    {
      command: `"${process.env.TEST_PYTHON || "../.venv/bin/python"}" tests/serve_api.py`,
      url: "http://127.0.0.1:18765/api/ready",
      reuseExistingServer: false,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 15173 --strictPort",
      url: "http://127.0.0.1:15173",
      env: { API_PROXY_TARGET: "http://127.0.0.1:18765" },
      reuseExistingServer: false,
    },
  ],
})
