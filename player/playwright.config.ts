import { defineConfig, devices } from "@playwright/test";

// Playwright's Chromium and WebKit can't play AAC here, so sound runs in real Edge,
// and those two prove the fallback instead.
const noSound = { testIgnore: "sound.spec.ts" };

export default defineConfig({
  testDir: "e2e",
  timeout: 45_000,
  reporter: "line",
  projects: [
    { name: "chromium", use: { ...devices["Desktop Chrome"] }, ...noSound },
    { name: "webkit", use: { ...devices["Desktop Safari"] }, ...noSound },
    // Windows blocks Playwright's unsigned Firefox here; CI runs it on Linux. It only draws maps
    // there in a real window, so CI gives it a virtual screen.
    { name: "firefox", use: { ...devices["Desktop Firefox"], headless: !process.env.CI }, ...noSound },
    {
      name: "edge",
      use: { ...devices["Desktop Edge"], channel: "msedge" },
      testMatch: "sound.spec.ts",
    },
  ],
});
