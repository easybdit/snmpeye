// Browser check of the map, events, reports and graph template pages.
// Needs a fresh server with one answering device called "lab" (see README.md). BASE is its address.
const { chromium } = require("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:19861";
const SHOTS = process.env.SHOTS || ".";
let failed = 0;
const check = (name, ok, detail = "") => { if (!ok) failed++; console.log((ok ? "PASS" : "FAIL") + "  " + name + (ok ? "" : "  -> " + detail)); };

(async () => {
  const browser = await chromium.launch({ headless: true });
  const page = await (await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: "en-US" })).newPage();
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("dialog", (d) => d.accept());
  const open = (hash) => page.goto(BASE + "/#/" + hash, { waitUntil: "networkidle" });

  await open("");
  await page.getByRole("button", { name: "Start" }).click();
  await page.getByRole("button", { name: "Generate a strong password" }).click();
  await page.getByRole("button", { name: "Create and sign in" }).click();
  await page.getByRole("button", { name: "I have saved it" }).click();
  await page.getByRole("button", { name: "Go to overview" }).click();
  await page.getByText("System check").first().waitFor();

  // Map: add a link, drag a device, and find both again after a reload
  await open("map");
  await page.getByLabel("From", { exact: true }).fill("lab");
  await page.getByLabel("To", { exact: true }).fill("isp");
  await page.getByLabel("Label (optional)").fill("fibre");
  await page.getByRole("button", { name: "Add link" }).click();
  await page.locator('[data-node="isp"]').waitFor();
  const circle = page.locator('[data-node="lab"] circle');
  const inMap = () => circle.evaluate((el) => {
    const c = el.getBoundingClientRect(), m = el.ownerSVGElement.getBoundingClientRect();
    return { x: c.x - m.x, y: c.y - m.y };
  });
  await circle.scrollIntoViewIfNeeded();
  const a = await inMap(), box = await circle.boundingBox();
  const cx = box.x + box.width / 2, cy = box.y + box.height / 2;
  await page.mouse.move(cx, cy); await page.mouse.down();
  await page.mouse.move(cx + 112, cy + 82, { steps: 5 });
  const saved = page.waitForResponse((r) => r.request().method() === "PUT" && r.url().endsWith("/map-layout"));
  await page.mouse.up();
  check("map position is saved", (await saved).status() === 200);
  await page.reload({ waitUntil: "networkidle" });
  const b = await inMap();
  check("dragged device stays in place after a reload", Math.abs(b.x - a.x - 112) < 6 && Math.abs(b.y - a.y - 82) < 6, JSON.stringify([a, b]));
  check("hand-made link is drawn dashed", (await page.locator('line[stroke-dasharray="6 4"]').count()) === 1);
  await page.screenshot({ path: SHOTS + "/f1-map.png", fullPage: true });

  // Events: a maintenance window, and the traps sent before this script
  await open("events");
  const maint = page.locator('[data-panel="maintenance"]');
  await maint.getByLabel("Device or host").selectOption("lab");
  await maint.getByLabel("Reason").fill("fibre work");
  await maint.getByRole("button", { name: "Add window" }).click();
  await maint.getByText("fibre work").waitFor();
  check("maintenance window is active now", await maint.getByText("now", { exact: true }).isVisible());
  check("traps are listed", await page.locator('[data-panel="traps"]').getByText("linkDown").first().isVisible());
  await page.screenshot({ path: SHOTS + "/f2-events.png", fullPage: true });
  await maint.getByRole("button", { name: "Delete" }).click();
  await maint.getByText("No maintenance planned.").waitFor();
  check("maintenance window is deleted", true);

  // Reports
  await open("reports");
  const row = page.locator('[data-table="sla"] tbody tr', { hasText: "lab" });
  await row.waitFor();
  check("SLA report shows 100% for lab", (await row.textContent()).includes("100%"), await row.textContent());
  const csv = await page.request.get(BASE + "/api/v1/reports/sla.csv?days=7&goal=99");
  check("SLA CSV downloads", csv.status() === 200 && (await csv.text()).includes("lab,100.0"));
  await page.screenshot({ path: SHOTS + "/f3-reports.png", fullPage: true });

  // Graph templates: create with a preview, edit, use on the device page
  await open("devices");
  const panel = page.locator('[data-panel="presets"]');
  await panel.getByLabel("Preset name").fill("bits");
  await panel.getByLabel("Title").fill("Traffic in bits");
  for (const m of ["if_in_octets", "if_out_octets"]) {
    await panel.getByLabel("Metric", { exact: true }).fill(m);
    await panel.getByRole("button", { name: "Add", exact: true }).click();
  }
  for (const i of [0, 1]) await panel.getByLabel("Multiply by").nth(i).fill("8");
  await panel.getByLabel("Label", { exact: true }).nth(0).fill("In");
  await panel.getByLabel("Graphs").selectOption("per_index");
  await panel.getByLabel("Style").selectOption("area");
  await panel.getByLabel("Draw counters as a rate per second").check();
  await panel.locator("article svg path").first().waitFor();
  check("preview draws the graph before saving", true);
  await panel.screenshot({ path: SHOTS + "/f4-editor.png" });
  await panel.getByRole("button", { name: "Save preset" }).click();
  await panel.getByRole("button", { name: "Edit" }).click();
  await panel.getByLabel("Title").fill("Bandwidth now");
  await panel.getByRole("button", { name: "Save changes" }).click();
  await panel.getByRole("cell", { name: "Bandwidth now" }).waitFor();
  check("template is edited", true);
  await open("device/lab");
  await page.getByRole("button", { name: "Bandwidth now" }).click();
  await page.waitForTimeout(700);
  const titles = await page.locator("article h3").allTextContents();
  check("device page draws one graph per interface", titles.filter((x) => x.startsWith("Bandwidth now: ifIndex")).length >= 2, titles.join("|"));
  await page.screenshot({ path: SHOTS + "/f5-device.png", fullPage: true });

  // Phone width, both languages
  await page.setViewportSize({ width: 390, height: 844 });
  for (const lang of ["en", "bn"]) {
    await page.evaluate((l) => { for (const k of Object.keys(localStorage)) if (/lang/i.test(k)) localStorage.setItem(k, l); }, lang);
    for (const p of ["map", "events", "reports", "devices"]) {
      await open(p); await page.waitForTimeout(200);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      check(`no sideways scroll on a phone: ${p} (${lang})`, over <= 2, over);
    }
  }
  await open("events");
  await page.screenshot({ path: SHOTS + "/f6-phone.png" });
  check("no console errors", errors.length === 0, errors.slice(0, 4).join(" | "));
  await browser.close();
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error("FAILED:", e.message.split("\n").slice(0, 4).join(" ")); process.exit(1); });
