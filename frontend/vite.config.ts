import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: {
    // MapLibre is most of the bundle; it is loaded separately from the app code.
    chunkSizeWarningLimit: 1200,
  },
});
