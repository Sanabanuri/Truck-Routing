import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Django during local development; the end-to-end tests point the proxy at their own server.
const api = process.env.API_PROXY ?? "http://127.0.0.1:8010";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    // MapLibre is most of the bundle and changes rarely; cache it separately.
    rollupOptions: { output: { manualChunks: { maplibre: ["maplibre-gl"] } } },
    chunkSizeWarningLimit: 1100,
  },
  server: {
    port: 5173,
    // Local dev talks to Django without CORS. Keep the browser's Host header (the string
    // shorthand rewrites it): Django's CSRF check compares Origin with Host on sign-in and forms.
    proxy: {
      "/api": { target: api, changeOrigin: false },
      // The staff admin is server-rendered by Django (ADMIN_URL defaults to admin/).
      "/admin": { target: api, changeOrigin: false },
      "/assets/admin": { target: api, changeOrigin: false },
    },
  },
});
