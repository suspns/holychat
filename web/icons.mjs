import { chromium } from "playwright-core";
import fs from "node:fs";
const b = await chromium.launch({
  executablePath: process.env.CHROME || "/usr/bin/chromium",
});
const p = await b.newPage();
const svg = Buffer.from(
  fs
    .readFileSync("public/mark.svg", "utf8")
    .replace('width="192" height="192"', 'width="1024" height="1024"'),
).toString("base64");
const write = async (path, n, pad = 0) => {
  const png = await p.evaluate(
    async ({ n, pad, svg }) => {
      let a = new Image();
      a.src = "data:image/svg+xml;base64," + svg;
      await a.decode();
      const c = document.createElement("canvas");
      c.width = c.height = n;
      let g = c.getContext("2d");
      g.imageSmoothingQuality = "high";
      g.drawImage(a, n * pad, n * pad, n * (1 - 2 * pad), n * (1 - 2 * pad));
      return c.toDataURL().split(",")[1];
    },
    { n, pad, svg },
  );
  fs.writeFileSync(path, Buffer.from(png, "base64"));
};
for (const n of [192, 512]) await write("public/icon" + n + ".png", n);
for (const [den, scale] of Object.entries({
  mdpi: 1,
  hdpi: 1.5,
  xhdpi: 2,
  xxhdpi: 3,
  xxxhdpi: 4,
})) {
  for (const name of [
    "ic_launcher",
    "ic_launcher_round",
    "ic_launcher_foreground",
  ])
    await write(
      "android/app/src/main/res/mipmap-" + den + "/" + name + ".png",
      (name.endsWith("foreground") ? 108 : 48) * scale,
      name.endsWith("foreground") ? 0.17 : 0,
    );
}
await b.close();
