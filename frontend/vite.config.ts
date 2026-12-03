import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Local development and `vite preview` proxy to the API. Compose uses nginx instead.
const upstream = process.env.P07_API_UPSTREAM ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/redoc"].map((path) => [path, upstream]),
    ),
  },
  preview: {
    proxy: Object.fromEntries(
      ["/api", "/health", "/openapi.json", "/docs", "/redoc"].map((path) => [path, upstream]),
    ),
  },
});
