import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
// The backend runs on :8000 by default (see backend/README.md). In dev we proxy
// /api -> backend so the browser never crosses origins (no CORS dance). Override
// the target with VITE_API_TARGET if your uvicorn runs elsewhere.
var API_TARGET = process.env.VITE_API_TARGET || "http://127.0.0.1:8000";
export default defineConfig({
    plugins: [react()],
    server: {
        port: 5173,
        proxy: {
            "/api": {
                target: API_TARGET,
                changeOrigin: true,
                rewrite: function (path) { return path.replace(/^\/api/, ""); },
            },
        },
    },
});
