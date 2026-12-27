import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

// The build goes to ../ui, which the SNMPeye server serves. Relative paths
// let the same files work at / and behind any reverse-proxy prefix.
export default defineConfig({
  base: "./",
  plugins: [vue()],
  build: {
    outDir: "../ui",
    emptyOutDir: true,
    assetsDir: "assets",
    cssCodeSplit: false,
    sourcemap: false,
    modulePreload: false,
    target: "es2020",
  },
});
