import { defineConfig } from "vitest/config";

export default defineConfig({
  server: {
    proxy: {
      "/api": {
        target: "http://127.0.0.1:18090",
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    restoreMocks: true,
  },
});
