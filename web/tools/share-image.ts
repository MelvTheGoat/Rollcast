// Makes the picture that chat programs show next to a link to the site.
// Run in the web folder: node tools/share-image.ts

import { chromium } from "@playwright/test";

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.setContent(`
  <body style="margin:0;height:630px;padding:90px 100px;box-sizing:border-box;background:#fff;color:#1b1f24;
    font-family:sans-serif;border-left:28px solid #0b5cad;display:flex;flex-direction:column;justify-content:space-between">
    <div style="font-size:44px;font-weight:700;color:#0b5cad">Rollcast</div>
    <div style="font-size:68px;font-weight:700;line-height:1.2">Forecast loan defaults, losses and collections cash</div>
    <div style="font-size:34px;color:#4d5661">Free and open. Your loan file stays on your computer.</div>
  </body>`);
await page.screenshot({ path: "public/share.png" });
await browser.close();
