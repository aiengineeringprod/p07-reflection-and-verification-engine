import { defineConfig } from "vitest/config";

// Default run: pure logic and knowledge-data tests in the node environment.
export default defineConfig({
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
