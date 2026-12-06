import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";

export default defineConfig({
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/test/setup.ts',
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json', 'html'],
      exclude: [
        'node_modules/',
        'src/test/',
        'src/**/*.test.tsx',
        'src/**/*.test.ts',
      ],
    },
  },
  server: {
    host: "::",
    port: 8080,
    hmr: { overlay: false },
    proxy: {
      // Proxy API calls in dev so CORS isn't an issue
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/media": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
  plugins: [react()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    rollupOptions: {
      output: {
        // Vendor groups. three / R3F / three-stdlib are deliberately NOT grouped: they are only reachable
        // from lazy imports (Rasheed 3D avatar, GLB check), and a manual group pulls rollup's shared
        // helpers into it and makes the entry load it on first paint.
        manualChunks(id: string) {
          if (!id.includes("node_modules")) return undefined;
          const dep = (names: string[]) => names.some((n) => id.includes(`/node_modules/${n}/`));
          if (dep(["react", "react-dom", "react-router", "react-router-dom", "scheduler", "@remix-run/router"])) return "vendor";
          if (dep(["@tanstack/react-query", "@tanstack/query-core"])) return "query";
          if (dep(["framer-motion", "motion-dom", "motion-utils"])) return "motion";
          if (dep(["recharts", "victory-vendor", "d3-array", "d3-scale", "d3-shape", "d3-path", "d3-interpolate", "d3-color", "d3-format", "d3-time", "d3-time-format", "d3-ease", "d3-timer", "recharts-scale"])) return "charts";
          if (id.includes("/node_modules/@radix-ui/") || dep(["sonner", "cmdk", "vaul", "class-variance-authority", "tailwind-merge"])) return "ui";
          return undefined;
        },
      },
    },
  },
});