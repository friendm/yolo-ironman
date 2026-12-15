// Renders every ad image: node render.js (from this folder). Needs Playwright with Chromium.
const { chromium } = require("playwright");
const path = require("path");
const fs = require("fs");

const OUT = path.resolve(__dirname, "..");
const concepts = ["general", "dumpster", "roofing", "suppliers", "atlanta"];
const sizes = {
  google: [["landscape", 1200, 628], ["square", 1200, 1200], ["portrait", 960, 1200]],
  reddit: [["square", 1080, 1080], ["portrait", 1080, 1350], ["landscape", 1200, 628]],
};
const logos = [["logo-square", 1200, 1200], ["logo-wide", 1200, 300]];

(async () => {
  const browser = await chromium.launch();
  const shot = async (file, w, h, query) => {
    const page = await browser.newPage({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    await page.goto("file://" + path.join(__dirname, "ad.html") + "?" + new URLSearchParams({ w, h, ...query }));
    await page.evaluate(() => document.fonts.ready);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    await page.screenshot({ path: file });
    await page.close();
  };
  for (const [platform, list] of Object.entries(sizes))
    for (const c of concepts)
      for (const [shape, w, h] of list)
        await shot(path.join(OUT, platform, "images", `${c}-${shape}-${w}x${h}.png`), w, h, { c, shape });
  for (const [name, w, h] of logos)
    await shot(path.join(OUT, "google", "images", `${name}-${w}x${h}.png`), w, h, { c: "logo", shape: "logo" });
  await browser.close();
})();
