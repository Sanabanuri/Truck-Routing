import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Component and unit tests (src/**/*.test.ts[x]); end-to-end flows live in e2e/ and run with Playwright.
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    restoreMocks: true,
  },
});
