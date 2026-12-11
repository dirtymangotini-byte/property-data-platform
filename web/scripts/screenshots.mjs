import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const base = (process.env.BASE_URL || "http://127.0.0.1:4173").replace(/\/$/, "");
const here = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.resolve(here, "../screenshots");

const screens = [
  { name: "overview", hash: "/", wait: ".leaflet-container" },
  { name: "search", hash: "/search", wait: "table.results-table" },
  { name: "listing", hash: "/listing/90000001", wait: "text=Price history" },
  { name: "deal", hash: "/deal", wait: "text=Total stamp duty" },
  { name: "report", hash: "/report", wait: ".report h1" },
];

const sizes = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "phone", width: 390, height: 844 },
];

async function main() {
  await mkdir(outDir, { recursive: true });
  const browser = await chromium.launch();
  try {
    for (const size of sizes) {
      const page = await browser.newPage({
        viewport: { width: size.width, height: size.height },
        deviceScaleFactor: 1,
      });
      for (const screen of screens) {
        await page.goto(`${base}/#${screen.hash}`, { waitUntil: "domcontentloaded" });
        await page.waitForSelector(screen.wait, { timeout: 20_000 });
        await page.waitForTimeout(900);
        await page.screenshot({
          path: path.join(outDir, `${screen.name}-${size.width}.png`),
          fullPage: true,
        });
        console.log(`${screen.name} ${size.width}x${size.height}`);
      }
      await page.close();
    }
  } finally {
    await browser.close();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
