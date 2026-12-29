// Writes docs/daily-preview.png from scripts/daily-preview.html. Needs Playwright and the Inter font.
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright');
const file = path => fileURLToPath(new URL(path, import.meta.url));
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1200, height: 630 } });
await page.goto('file://' + file('daily-preview.html'));
await page.evaluate(() => document.fonts.ready);
await page.screenshot({ path: file('../docs/daily-preview.png') });
await browser.close();
