import react from "@vitejs/plugin-react";

export default {
  base: "./",
  plugins: [react()],
  build: { assetsInlineLimit: 0 },
  // Two pages: English at /, Tamil at /ta/. The server build keeps its own input.
  environments: { client: { build: { rolldownOptions: { input: ["index.html", "ta/index.html"] } } } },
};
