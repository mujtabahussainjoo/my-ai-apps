import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "path";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: {
    outDir: "dist",
    lib: {
      entry: path.resolve(__dirname, "src/main.tsx"),
      name: "ShopPilotWidget",
      fileName: () => "widget.js",
      formats: ["iife"],
    },
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
  },
  test: {
    environment: "jsdom",
    include: ["tests/unit/**/*.{test,spec}.{ts,tsx}"],
    globals: true,
  },
});
