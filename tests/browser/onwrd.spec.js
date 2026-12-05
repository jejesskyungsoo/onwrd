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

test("new order recommends personnel and saves two PICs and two Assessors", async ({ page }) => {
  test.skip(real, "Order entry uses the isolated browser database.");
  const pageErrors = [];
  page.on("pageerror", error => pageErrors.push(error.message));
  await login(page);
  const create = async (name, data) => {
    const response = await page.request.post("/api/records/" + name, { data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  };
  const res = await page.request.get("/api/records/portfolios?f_code=PIK");
  const portfolio = (await res.json()).items[0].id;
  const service = await create("services", { code: "QA-TEAM", name: "Layanan QA tim", portfolio_id: portfolio, requires_application: true });
  await create("customers", { name: "Pelanggan QA tim" });
  const one = await create("employees", { name: "Personel tim Alfa" });
  const catalogue = await create("work_catalog", { service_id: service.id, kind: "produk", name: "Motor QA tim" });
  for (const name of ["Bravo", "Charlie", "Delta"]) await create("employees", { name: "Personel tim " + name });
  await create("competencies", { employee_id: one.id, name: "Inspeksi QA", issued_on: "2021-01-01" });
  await create("service_requirements", { service_id: service.id, catalog_product_id: catalogue.id, name: "Inspeksi QA",
    assignment_role: "PIC", certificate_required: false });

  await page.getByRole("link", { name: "Order Management", exact: true }).click();
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const choose = async (label, name, index = 0) => {
    await dialog.getByRole("combobox", { name: label, exact: true }).nth(index).fill(name);
    await dialog.getByRole("option", { name, exact: true }).click();
  };
  await dialog.getByLabel("Nomor order ERP").fill("QA-PERSONNEL-UI");
  await dialog.getByRole("textbox", { name: "Pekerjaan", exact: true }).fill("Uji tim order");
  await choose("Pelanggan", "Pelanggan QA tim");
  await choose("Portofolio", "PIK");
  await choose("Layanan", "Layanan QA tim");
  await choose("Produk katalog", "Motor QA tim");
  const candidate = dialog.getByRole("row", { name: /Personel tim Alfa/ });
  await expect(candidate.getByText("Prioritas utama", { exact: true })).toBeVisible();
  await candidate.getByRole("button", { name: "Pilih Personel tim Alfa sebagai PIC" }).click();
  await dialog.getByRole("button", { name: "Tambah PIC" }).click();
  await choose("Personel PIC", "Personel tim Bravo", 1);
  await dialog.getByRole("button", { name: "Tambah Assessor" }).click();
  await choose("Personel Assessor", "Personel tim Charlie");
  await dialog.getByRole("button", { name: "Tambah Assessor" }).click();
  await choose("Personel Assessor", "Personel tim Delta", 1);
  await dialog.getByRole("button", { name: "Tambah Assessor" }).click();
  await dialog.getByRole("button", { name: "Hapus Assessor" }).last().click();
  await expect(dialog.getByText(/Setelah disimpan · 0,5 poin/)).toHaveCount(4);
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Personel tim Delta · Assessor", { exact: false })).toBeVisible();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await page.getByRole("link", { name: "Workload Analysis", exact: true }).click();
  await expect(page.getByRole("heading", { name: "FTE Personel BIU" })).toBeVisible();
  const fteFilters = page.getByRole("form", { name: "Filter workload FTE" });
  await expect(fteFilters.getByRole("combobox")).toHaveCount(0);
  await fteFilters.getByRole("textbox", { name: "Bulan", exact: true }).fill("2026-13");
  await fteFilters.getByRole("button", { name: "Terapkan" }).click();
  await expect(page.getByRole("alert")).toContainText("format YYYY-MM");
  await page.getByRole("link", { name: "Beban penugasan", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Distribusi workload" })).toBeVisible();
  await page.getByRole("button", { name: "Personel tim Alfa", exact: true }).click();
  await expect(page.getByRole("link", { name: "QA-PERSONNEL-UI", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Assignment & ST", exact: true }).click();
  await page.getByRole("link", { name: "Tim order", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Distribusi workload" })).toBeVisible();
  expect(pageErrors).toEqual([]);
});
