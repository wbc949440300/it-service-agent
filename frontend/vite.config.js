import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
    base: "/app/",
    plugins: [react()],
    build: {
        outDir: "../backend/app/static",
        emptyOutDir: true,
    },
    server: {
        proxy: {
            "/api": process.env.VITE_API_PROXY_TARGET ?? "http://127.0.0.1:8000",
            "/health": process.env.VITE_API_PROXY_TARGET ?? "http://127.0.0.1:8000",
        },
    },
});
