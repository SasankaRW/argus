import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import type { Plugin } from "vite";

// Start the two fonts every page needs (the text and the icons) with the page itself, instead of when the CSS is
// parsed. They are bundled locally; this only changes when they start loading.
function preloadFonts(): Plugin {
  return {
    name: "helios-preload-fonts",
    transformIndexHtml: {
      order: "post",
      handler(_html, ctx) {
        return Object.keys(ctx.bundle ?? {})
          .filter((f) => /\/(RobotoFlex-wdth|symbols-rounded)-[^/]+\.woff2$/.test(f))
          .sort() // the bundle lists files in the order they finished: without this, two builds of the same code differ
          .map((f) => ({ tag: "link", injectTo: "head" as const, attrs: { rel: "preload", as: "font", type: "font/woff2", crossorigin: "", href: "/helios/" + f } }));
      },
    },
  };
}

// `npm run dev` serves Helios on :5173 and forwards API calls to argusd on :8600.
const argus = "http://127.0.0.1:8600";

export default defineConfig({
  base: "/helios/",
  plugins: [react(), preloadFonts()],
  build: {
    outDir: "../core/argus/helios_dist",
    emptyOutDir: true,
    chunkSizeWarningLimit: 2000,
    rollupOptions: { input: { main: "index.html" } },
  },
  server: {
    proxy: {
      "/status": argus,
      "/map": argus,
      "/events": argus,
      "/jobs": argus,
      "/workers": argus,
      "/registry": argus,
      "/models": argus,
      "/approvals": argus,
      "/outbox": argus,
      "/schedules": argus,
      "/plugins": argus,
      "/power": argus,
      "/ari": argus,
      "/ari-voice": argus,
      "/ws": { target: argus.replace("http", "ws"), ws: true },
    },
  },
});
