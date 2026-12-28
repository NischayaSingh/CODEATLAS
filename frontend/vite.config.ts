import { defineConfig } from "vite";
export default defineConfig({
  optimizeDeps: {
    include: [
      "@xyflow/react",
      "elkjs/lib/elk.bundled.js",
      "monaco-editor/esm/vs/editor/editor.api",
      "html-to-image",
    ],
  },
  server: {
    // The sample shop, whose text the page brings along, lies beside this folder.
    fs: { allow: [".."] },
    watch: { usePolling: true, interval: 500 },
    host: "127.0.0.1",
    proxy: {
      "/api": {
        target: "http://127.0.0.1:" + (process.env.CODEATLAS_PORT || "8000"),
        ws: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
