/// <reference types="vitest/config" />
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:5000",
    },
  },
  build: {
    outDir: "../webapp/dist",
    emptyOutDir: true,
    // Load only the icons used on the current screen.
    assetsInlineLimit: file => file.slice(-4) === ".png" ? false : undefined,
  },
  test: {
    environment: "node",
  },
});
