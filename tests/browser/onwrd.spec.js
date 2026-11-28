import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";

const real = Boolean(process.env.ONWRD_UI_REAL_URL);
async function login(page) {
  let username = "admin";
  let password = process.env.ONWRD_E2E_PASSWORD;
  if (real) {
    const raw = await readFile(".local/first-login.txt", "utf8");
    [username, password] = raw.trim().split(/\r?\n/).map((line) => line.split(": ")[1]);
  }
  await page.goto("/");
  await page.locator('input[name="username"]').fill(username);
  await page.locator('input[name="password"]').fill(password);
  await page.getByRole("button", { name: "Masuk", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ringkasan Kinerja" })).toBeVisible();
}

test("login, all 21 menu routes, and API/console errors", async ({ page }) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error" && !message.text().includes("401 (Unauthorized)")) errors.push(message.text()); });
  page.on("response", (response) => { if (response.status() >= 400 && response.status() !== 401) errors.push(response.status() + " " + response.url()); });
  await login(page);
  const nav = page.getByRole("navigation", { name: "Menu utama" });
  await expect(nav.getByRole("link")).toHaveCount(21);
  const names = await nav.getByRole("link").allTextContents();
  for (const value of names) {
    const name = value.trim();
    await nav.getByRole("link", { name, exact: true }).click();
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(name === "Dashboard" ? "Ringkasan Kinerja" : name);
    await expect(page.locator("main .loading")).toHaveCount(0, { timeout: 15000 });
  }
  expect(errors).toEqual([]);
  await page.locator(".profile").click();
  await page.getByRole("button", { name: "Keluar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Masuk ke ONWRD" })).toBeVisible();
});

test("customer form, search, detail, editing, and Excel export", async ({ page }) => {
  test.skip(real, "Test data belongs in the disposable browser database.");
  await login(page);
  await page.getByRole("link", { name: "Customer Database", exact: true }).click();
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Nama pelanggan").fill("Pelanggan Browser QA");
  await dialog.getByLabel("Sektor").fill("Pengujian");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Pelanggan Browser QA", { exact: true }).first()).toBeVisible();
  await dialog.getByRole("button", { name: "Edit record" }).click();
  await dialog.getByLabel("Lokasi").fill("Semarang");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Semarang", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await page.getByRole("textbox", { name: "Cari record" }).fill("Browser QA");
  await expect(page.getByRole("table").getByText("Pelanggan Browser QA")).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Ekspor Excel", exact: true }).click();
  expect((await downloadPromise).suggestedFilename()).toBe("ONWRD-customers.xlsx");
});

test("mobile layout and navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page);
  await page.getByRole("button", { name: "Buka navigasi" }).click();
  await page.getByRole("link", { name: "Order Management", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Order Management" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("actual PostgreSQL dashboard, period filter, and transaction drill-down", async ({ page }) => {
  test.skip(!real, "Requires the locally imported workbooks.");
  await login(page);
  await page.getByLabel("Periode", { exact: true }).selectOption("2026");
  const chart = page.getByRole("group", { name: "Tren transaksi historis per bulan dalam IDR" });
  await expect(chart.getByRole("link").first()).toBeVisible();
  if (process.env.ONWRD_UI_CAPTURE) {
    await page.setViewportSize({ width: 1440, height: 1050 });
    await page.screenshot({ path: ".local/dashboard-qa.png", fullPage: true });
  }
  const check = await page.request.get("/api/analytics/dashboard?from=2026-01-01&to=2026-12-31");
  expect(check.ok()).toBeTruthy();
  const metric = await check.json();
  expect(metric.operations.orders).toBeGreaterThan(0);
  await expect(page.getByText("Order terpantau", { exact: true }).locator("../..")
    .getByText(new Intl.NumberFormat("id-ID").format(metric.operations.orders), { exact: true })).toBeVisible();
  await chart.getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Revenue Monitoring", exact: true })).toBeVisible();
  await expect(page.getByRole("table").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /hapus filter Mulai/i })).toBeVisible();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await page.getByLabel("Periode", { exact: true }).selectOption("2025");
  await expect(page.getByLabel("Periode", { exact: true })).toHaveValue("2025");
  await expect(chart.getByRole("link").first()).toBeVisible();
});
