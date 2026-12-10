import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "LAVA_");
  const target =
    process.env.LAVA_BACKEND_URL ||
    env.LAVA_BACKEND_URL ||
    "http://127.0.0.1:8005";
  return {
    plugins: [react(), tailwindcss()],
    server: {
      port: 5175,
      strictPort: true,
      proxy: { "/api/v1": target, "/health": target },
    },
    build: {
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) {
              return "react-runtime";
            }
            if (
              id.includes("/node_modules/recharts/") ||
              id.includes("/node_modules/victory-vendor/")
            ) {
              return "charts";
            }
          },
        },
      },
    },
  };
});
