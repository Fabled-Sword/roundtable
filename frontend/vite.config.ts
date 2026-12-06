import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

export default defineConfig({
  plugins: [vue()],
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:5000",
      "/media": "http://localhost:5000",
      "/health": "http://localhost:5000",
      "/oidc": "http://localhost:5000",
    },
  },
});
