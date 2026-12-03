import { defineConfig } from "vitest/config";
import { fileURLToPath } from "node:url";

export default defineConfig({
  // esbuild mặc định dùng JSX "classic" (cần biến React trong scope) — hầu
  // hết file .jsx trong repo này dựa vào automatic runtime của Next/SWC nên
  // KHÔNG tự import React. Không có bước này thì bất kỳ test nào thật sự
  // RENDER một component .jsx (không chỉ import hàm thuần) sẽ vỡ với lỗi
  // "React is not defined" — không liên quan gì tới logic component đó.
  esbuild: { jsx: "automatic" },
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./vitest.setup.js"],
    include: ["src/**/*.{test,spec}.{js,jsx}"],
    coverage: {
      provider: "v8",
      reportsDirectory: "./coverage",
      include: ["src/**/*.{js,jsx}"],
    },
  },
});
