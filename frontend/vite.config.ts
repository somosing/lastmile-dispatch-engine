import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  base: "/ops-assets/",
  build: {
    outDir: "../src/dispatch_engine/ops_dist",
    assetsDir: "assets",
    emptyOutDir: true,
  },
});
