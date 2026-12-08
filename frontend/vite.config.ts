import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The API and the server-rendered invite pages live on FastAPI. In development Vite proxies them,
// so the browser sees a single origin (cookies, passkeys and push all depend on that).
const backend = process.env.STAYCLOSE_BACKEND ?? "http://localhost:8000";
const proxied = ["/api", "/i/", "/tasks", "/telegram", "/healthz"];

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: Object.fromEntries(proxied.map((path) => [path, { target: backend, changeOrigin: true }])),
  },
  build: { sourcemap: true },
});
