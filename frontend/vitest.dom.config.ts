import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// Component tests with jsdom. Vitest's jsdom loader fails when the project path contains a colon,
// so run this suite from a colon-free copy (see docs/verification.md).
export default defineConfig({
  plugins: [react()],
  test: { environment: "jsdom", include: ["src/**/*.dom.test.tsx"] },
});
