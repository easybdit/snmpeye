// End-to-end check of the Vue UI in a real headless browser against a fresh test server (port 19860).
const { chromium } = require("playwright");
const fs = require("fs");
const BASE = "http://127.0.0.1:19860";
const results = [];
const check = (name, ok, detail) => { results.push({ name, ok: !!ok, detail }); console.log((ok ? "PASS" : "FAIL") + "  " + name + (ok ? "" : "  -> " + (detail || ""))); };

(async () => {
  const browser = await chromium.launch({ headless: true });
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, locale: "en-US" });
  const page = await ctx.newPage();
  const errors = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  const PASSWORD_LEN = 20;

  // 1. Wizard
  await page.goto(BASE + "/", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Start" }).click();
  await page.getByRole("button", { name: "Generate a strong password" }).click();
  const pw = await page.locator('input[type="text"]').first().inputValue();
  check("generated password is 20 characters", pw.length === PASSWORD_LEN, pw.length);
  await page.getByRole("button", { name: "Create and sign in" }).click();
  await page.getByText("Save your recovery code").waitFor({ timeout: 10000 });
  const code = (await page.locator("code").first().textContent()).trim();
  check("recovery code shown (20 characters in 4 groups)", /^[A-Z2-9]{5}(-[A-Z2-9]{5}){3}$/.test(code), code);
  fs.writeFileSync(process.env.HOME + "/snmpeye-tools/vue-shots/.recovery-test", code);
  await page.getByRole("button", { name: "I have saved it" }).click();
  await page.getByRole("button", { name: "Go to overview" }).click();
  await page.getByText("System check").first().waitFor({ timeout: 10000 });
  check("overview loads after setup", true);
  await page.screenshot({ path: "vue-shots/01-overview.png", fullPage: true });

  // 2. Add a device
  await page.goto(BASE + "/#/devices/new", { waitUntil: "networkidle" });
  await page.getByLabel("Name", { exact: true }).fill("sw-1");
  await page.getByLabel("Host or IP", { exact: true }).fill("192.0.2.10");
  await page.getByLabel("Community", { exact: true }).fill("public");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await page.waitForURL(/#\/devices\/sw-1/, { timeout: 10000 });
  await page.getByRole("button", { name: "Test now" }).waitFor({ timeout: 10000 });
  check("device saved and its edit page opens", true);
  await page.goto(BASE + "/#/device/sw-1", { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "sw-1" }).waitFor({ timeout: 10000 });
  check("device chart page opens before the first poll", true);
  await page.goto(BASE + "/#/devices/sw-1", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Test now" }).waitFor({ timeout: 10000 });
  await page.getByRole("button", { name: "Test now" }).click();
  await page.getByText(/Reachable|Not reachable/).first().waitFor({ timeout: 15000 });
  check("Test now shows a result", true);

  // 3. Template
  await page.goto(BASE + "/#/devices", { waitUntil: "networkidle" });
  await page.getByLabel("Template name").fill("my-switch");
  await page.getByLabel(/Metrics \(JSON/).fill('[{"name":"uptime","oid":"1.3.6.1.2.1.1.3.0","scale":0.01}]');
  await page.getByRole("button", { name: "Save template" }).click();
  await page.getByRole("cell", { name: "my-switch" }).waitFor({ timeout: 10000 });
  check("template saved and listed", true);

  // 4. Host agent
  await page.getByLabel("Host name", { exact: true }).fill("web-1");
  await page.getByRole("button", { name: "Create agent" }).click();
  await page.getByText("Agent token (shown once)").waitFor({ timeout: 10000 });
  const token = (await page.locator("code").filter({ hasText: /^[A-Za-z0-9_-]{30,}$/ }).first().textContent()).trim();
  check("agent token shown once", token.length > 30, token.length);
  await page.getByRole("button", { name: "I have saved it" }).last().click();
  // push one sample with that token so the host page has data
  const r = await page.request.post(BASE + "/api/ingest", { data: { metrics: { load1: 0.42, memory_total_bytes: 8e9, memory_available_bytes: 4e9, disk_total_bytes: 1e11, disk_used_bytes: 4e10 } }, headers: { Authorization: "Bearer " + token } });
  check("agent push accepted", r.status() === 200, r.status());

  // 5. Host page with charts
  await page.goto(BASE + "/#/host/web-1", { waitUntil: "networkidle" });
  await page.getByRole("heading", { name: "web-1" }).waitFor({ timeout: 10000 });
  await page.waitForTimeout(1500);
  const charts = await page.locator("svg[role=img]").count();
  check("host page draws 3 charts", charts >= 3, charts);
  await page.screenshot({ path: "vue-shots/02-host.png", fullPage: true });

  // 6. Language switch
  await page.goto(BASE + "/#/", { waitUntil: "networkidle" });
  await page.locator("select").first().selectOption("bn");
  await page.getByText("সিস্টেম পরীক্ষা").first().waitFor({ timeout: 5000 });
  check("Bangla labels after switching language", true);
  await page.locator("select").first().selectOption("en");

  // 7. Sign out and sign in again
  await page.goto(BASE + "/#/devices", { waitUntil: "networkidle" });
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.getByRole("button", { name: "Forgot password?" }).waitFor({ timeout: 10000 });
  check("sign-out shows the sign-in box", true);
  await page.screenshot({ path: "vue-shots/03-signed-out.png", fullPage: true });

  // 8. Phone layout
  const phone = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const mp = await phone.newPage();
  await mp.goto(BASE + "/", { waitUntil: "networkidle" });
  await mp.waitForTimeout(800);
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  check("no horizontal page overflow on phone", overflow <= 2, overflow);
  await mp.screenshot({ path: "vue-shots/04-phone.png", fullPage: true });
  await phone.close();

  check("no JavaScript or console errors", errors.length === 0, errors.slice(0, 5).join(" | "));
  const failed = results.filter((x) => !x.ok).length;
  console.log(`\n${results.length - failed}/${results.length} checks passed`);
  await browser.close();
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error("FAILED:", e.message.split("\n")[0]); process.exit(1); });
