export const options = {
  bundle: true,
  format: "iife",
  target: "es2022",
  platform: "browser",
  drop: ["console"],
  legalComments: "eof",
  minify: true,
  plugins: [
    {
      name: "native-webcrypto",
      setup(b) {
        b.onResolve({ filter: /\/msrcrypto$/ }, () => ({
          path: "native",
          namespace: "native",
        }));
        b.onLoad({ filter: /.*/, namespace: "native" }, () => ({
          contents: "module.exports=globalThis.crypto",
        }));
      },
    },
  ],
};
