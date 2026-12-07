import { defineConfig } from "vite";
import react from "@vitejs/plugin-react-swc";
import path from "path";
import { execSync } from "child_process";

// Release tag for error tracking: the git sha of the build (GIT_SHA env wins, else the checkout).
function buildRelease(): string {
  const env = (process.env.GIT_SHA || "").trim().toLowerCase();
  if (/^[0-9a-f]{7,40}$/.test(env)) return env.slice(0, 12);
  try {
    return execSync("git rev-parse --short=12 HEAD", { stdio: ["ignore", "pipe", "ignore"] }).toString().trim();
  } catch {
    return "";
  }
}

export default defineConfig({
  define: { "import.meta.env.VITE_RELEASE": JSON.stringify(buildRelease()) },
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
      // Django admin (the only admin) and its static assets
      "/admin": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
      "/static": {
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
          // Match the innermost package only, so a copy nested under another package (scheduler inside
          // @react-three/fiber) is not pulled into a first-paint group.
          const inner = id.slice(id.lastIndexOf("/node_modules/") + "/node_modules/".length);
          if (id.slice(0, id.lastIndexOf("/node_modules/")).includes("/node_modules/")) return undefined;
          const dep = (names: string[]) => names.some((n) => inner.startsWith(`${n}/`));
          if (dep(["react", "react-dom", "react-router", "react-router-dom", "scheduler", "@remix-run/router"])) return "vendor";
          if (dep(["@tanstack/react-query", "@tanstack/query-core"])) return "query";
          if (dep(["framer-motion", "motion-dom", "motion-utils"])) return "motion";
          // No "ui" group: a single radix/cmdk/sonner bundle forced every widget (select, menus, command palette,
          // scroll area) onto first paint. Left alone, rollup keeps each widget with the lazy page that uses it.
          return undefined;
        },
      },
    },
  },
});