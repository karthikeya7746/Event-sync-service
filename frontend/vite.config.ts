import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In development the Vite server (port 5173) forwards /api requests to the
// FastAPI backend, so the browser sees a single origin and no CORS is needed.
// 127.0.0.1 (not "localhost") avoids Node resolving localhost to IPv6 ::1
// while uvicorn listens on IPv4.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
});
