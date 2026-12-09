import puppeteer from "puppeteer-core";
import path from "path";
import { fileURLToPath } from "url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.join(__dirname, "..");

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: "new",
  args: [
    "--use-gl=angle",
    "--use-angle=swiftshader-webgl",
    "--enable-webgl",
    "--ignore-gpu-blocklist",
    "--disable-gpu-sandbox",
  ],
});
const page = await browser.newPage();
await page.setViewport({ width: 1400, height: 900 });

const logs = [];
page.on("console", (msg) => logs.push(`[console.${msg.type()}] ${msg.text()}`));
page.on("pageerror", (err) => logs.push(`[pageerror] ${err.message}`));
page.on("requestfailed", (req) => logs.push(`[requestfailed] ${req.url()} ${req.failure()?.errorText}`));

async function waitForText(selector, timeout = 8000) {
  await page.waitForFunction(
    (sel) => document.querySelector(sel)?.textContent?.trim().length > 0,
    { timeout },
    selector
  );
}

await page.goto("http://localhost:5173/", { waitUntil: "networkidle0" });
await page.screenshot({ path: path.join(repoRoot, "tools/shot_01_dropzone.png") });

// --- single-star profile upload ---
const fileInput = await page.$("#file-input");
await fileInput.uploadFile(path.join(repoRoot, "sample_data/single_11Msun.tulips3dweb"));
await waitForText("#time-readout");
await new Promise((r) => setTimeout(r, 300)); // let one more render settle
await page.screenshot({ path: path.join(repoRoot, "tools/shot_02_profile.png") });

await page.evaluate(() => {
  const slider = document.getElementById("time-slider");
  slider.value = 700;
  slider.dispatchEvent(new Event("input", { bubbles: true }));
});
await page.waitForFunction(() => document.getElementById("time-readout").textContent.includes("700"));
await new Promise((r) => setTimeout(r, 300));
await page.screenshot({ path: path.join(repoRoot, "tools/shot_03_profile_t700.png") });

await page.select("#profile-select", "__chem__");
await new Promise((r) => setTimeout(r, 400));
await page.screenshot({ path: path.join(repoRoot, "tools/shot_04_profile_chem.png") });

await page.evaluate(() => document.getElementById("btn-reload").click());
await page.waitForSelector("#dropzone:not(.hidden)");

// --- binary upload ---
const fileInput2 = await page.$("#file-input");
await fileInput2.uploadFile(
  path.join(repoRoot, "sample_data/binary_star1.tulips3dweb"),
  path.join(repoRoot, "sample_data/binary_star2.tulips3dweb")
);
await page.waitForFunction(() => document.getElementById("info-panel").textContent.includes("period:"), { timeout: 10000 });
await new Promise((r) => setTimeout(r, 300));
await page.screenshot({ path: path.join(repoRoot, "tools/shot_05_binary.png") });

await page.evaluate(() => {
  const slider = document.getElementById("time-slider");
  slider.value = 450;
  slider.dispatchEvent(new Event("input", { bubbles: true }));
});
await new Promise((r) => setTimeout(r, 400));
await page.screenshot({ path: path.join(repoRoot, "tools/shot_06_binary_t450.png") });

await page.evaluate(() => document.getElementById("show-rochelobes").click());
await new Promise((r) => setTimeout(r, 400));
await page.screenshot({ path: path.join(repoRoot, "tools/shot_07_binary_rochelobes.png") });

console.log("\n--- Captured console/page logs ---");
console.log(logs.length ? logs.join("\n") : "(none)");

await browser.close();
