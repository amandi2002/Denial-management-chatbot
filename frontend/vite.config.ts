import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev server and API proxy bind to localhost only.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  preview: { host: "127.0.0.1", port: 4173 },
});
