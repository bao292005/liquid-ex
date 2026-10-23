import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// Dev: `npm run dev` serves the UI on :5173 and forwards /api to the Python API on :8000.
// Prod: `npm run build` writes web/dist, which the Python API serves itself (see src/liqex/api).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "src") },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: false, timeout: 0 },
    },
  },
});
