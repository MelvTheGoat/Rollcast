// Makes the picture that chat programs show next to a link to the site.
// Run in the web folder: node tools/share-image.ts

import { readFileSync } from "node:fs";
import { chromium } from "@playwright/test";

const font = readFileSync("node_modules/@fontsource-variable/archivo/files/archivo-latin-wdth-normal.woff2", "base64");
const { cash } = JSON.parse(readFileSync("src/steps/preview.json", "utf-8")) as { cash: number[] };
const top = Math.max(...cash);
const bars = cash.map((value) => `<i style="flex:1;background:#e4f222;height:${Math.round((230 * value) / top)}px"></i>`);

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.setContent(`
  <style>@font-face { font-family: Archivo; src: url(data:font/woff2;base64,${font}); font-weight: 100 900; font-stretch: 62% 125% }</style>
  <body style="margin:0;height:630px;padding:64px 72px;box-sizing:border-box;background:#1a1919;color:#f6f4f2;
    font-family:Archivo;display:flex;flex-direction:column;justify-content:space-between">
    <div style="font-size:36px;font-weight:700;font-stretch:112%">Rollcast</div>
    <div style="font-size:84px;font-weight:700;font-stretch:118%;line-height:1.04;letter-spacing:-0.015em">Know what your<br>loans will pay you</div>
    <div style="display:flex;gap:56px;align-items:flex-end">
      <div style="font-size:30px;line-height:1.4;width:460px">Free and open. Your loan file stays on your computer.</div>
      <div style="flex:1;display:flex;gap:10px;align-items:flex-end">${bars.join("")}</div>
    </div>
  </body>`);
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: "public/share.png" });
await browser.close();
