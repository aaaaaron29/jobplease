import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  // The demo is served from a subpath on GitHub Pages (/jobplease/); the workflow sets DEMO_BASE.
  base: process.env.DEMO_BASE || "/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
