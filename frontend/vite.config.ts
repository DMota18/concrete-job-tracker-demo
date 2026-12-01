import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Builds the map island into ../static/dist with stable filenames
// (map.js / map.css) that the Flask template references directly.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "../static/dist",
    emptyOutDir: true,
    rollupOptions: {
      input: "src/main.tsx",
      output: {
        entryFileNames: "map.js",
        assetFileNames: (info) =>
          info.name && info.name.endsWith(".css") ? "map.css" : "assets/[name][extname]",
      },
    },
  },
});
