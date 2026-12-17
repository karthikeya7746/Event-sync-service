import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Unit/component tests run in happy-dom (a lightweight browser-like environment).
export default defineConfig({
  plugins: [react()],
  test: {
    environment: "happy-dom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/test/setup.ts"],
  },
});
