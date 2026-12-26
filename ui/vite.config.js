// Builds into dist/, which app/main.py serves. Fonts stay as files because the page may not load data: URLs.
export default { base: "./", build: { outDir: "dist", emptyOutDir: true, assetsInlineLimit: 0 } };
