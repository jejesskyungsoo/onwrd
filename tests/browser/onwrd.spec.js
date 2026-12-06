import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";

const real = Boolean(process.env.ONWRD_UI_REAL_URL);
const sections = {
  "Order Pekerjaan": ["Order Management", "Permohonan SIINas", "Product Management", "Project Tracking", "Document Control", "Issue & SLA", "Certificate Monitoring"],
  "Personel & Workload": ["Personnel & Competency", "Assignment & ST", "Workload Analysis"],
  Keuangan: ["PAD Monitoring", "PAD Forecast", "Invoice & Payment", "Revenue Monitoring"],
  "Pelanggan & Peluang": ["Customer Database", "Prospect Pipeline"],
  Administrasi: ["Master Data", "Users & Audit", "Import & Demo Settings"],
};

async function openMenu(page, name) {
  const nav = page.getByRole("navigation", { name: "Menu utama" });
  const group = Object.entries(sections).find(([, pages]) => pages.includes(name))?.[0];
  const link = nav.getByRole("link", { name, exact: true });
  if (group && !(await link.isVisible())) await nav.getByRole("button", { name: group, exact: true }).click();
  await link.click();
}
async function login(page) {
  let username = "admin";
  let password = process.env.ONWRD_E2E_PASSWORD;
  if (real) {
    const raw = await readFile(process.env.ONWRD_UI_LOGIN_FILE || ".local/first-login.txt", "utf8");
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
  await expect(nav.getByRole("button")).toHaveCount(5);
  await expect(nav.getByRole("link")).toHaveCount(2);
  const names = ["Dashboard", ...Object.values(sections).flat(), "Laporan"];
  expect(names).toHaveLength(21);
  for (const name of names) {
    await openMenu(page, name);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText({ Dashboard: "Ringkasan Kinerja", Laporan: "Reports & Export" }[name] || name);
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
  await openMenu(page, "Customer Database");
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Nama pelanggan").fill("Pelanggan Browser QA");
  await dialog.getByLabel("Sektor").fill("Pengujian");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Pelanggan Browser QA", { exact: true }).first()).toBeVisible();
  await dialog.getByRole("button", { name: "Edit record" }).click();
  await dialog.getByLabel("Alamat perusahaan").fill("Semarang");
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
  await openMenu(page, "Order Management");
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
  const check = await page.request.get("/api/analytics/dashboard?from=2026-01-01&to=2026-12-31&unit=semua");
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

  await openMenu(page, "Order Management");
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
  await openMenu(page, "Workload Analysis");
  await expect(page.getByRole("heading", { name: "FTE aktual dan pekerjaan personel" })).toBeVisible();
  const actualFilters = page.getByRole("form", { name: "Filter workload aktual" });
  await expect(actualFilters.getByRole("combobox")).toHaveCount(0);
  await page.getByRole("link", { name: "Ringkasan workbook TKDN", exact: true }).click();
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
  await openMenu(page, "Assignment & ST");
  await page.getByRole("link", { name: "Tim order", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Distribusi workload" })).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test("create a draft, register the same order in ERP, and follow progress", async ({ page }) => {
  test.skip(real, "Draft persistence uses the isolated browser database.");
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await login(page);
  const records = "/api/records/";
  const ports = await (await page.request.get(records + "portfolios?f_code=KSP")).json();
  const customer = await page.request.post(records + "customers", { data: { name: "Pelanggan draf QA" } });
  const service = await page.request.post(records + "services", { data: {
    code: "QA-DRAFT-UI", name: "Layanan draf QA", portfolio_id: ports.items[0].id, requires_application: false,
  } });
  expect(customer.ok() && service.ok()).toBeTruthy();
  await openMenu(page, "Order Management");
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const choose = async (label, name) => {
    await dialog.getByRole("combobox", { name: label, exact: true }).fill(name);
    await dialog.getByRole("option", { name, exact: true }).click();
  };
  await choose("Portofolio", "KSP");
  await choose("Layanan", "Layanan draf QA");
  await choose("Pelanggan", "Pelanggan draf QA");
  await dialog.getByRole("textbox", { name: "Pekerjaan", exact: true }).fill("Inspeksi draf QA");
  await dialog.getByLabel("Alamat perusahaan").fill("Kantor QA");
  await dialog.getByLabel("Lokasi proyek").fill("Pabrik QA");
  await dialog.getByRole("button", { name: "Tambah produk" }).click();
  await dialog.getByRole("textbox", { name: /Jenis produk 1/ }).fill("Peralatan QA");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Draf ERP", { exact: true }).first()).toBeVisible();
  const draftLabel = await dialog.locator(".dialog-head p").innerText();
  expect(draftLabel).toMatch(/^DRAFT-\d+$/);
  const before = await (await page.request.get("/api/dashboard/drafts?unit=semua")).json();
  const draft = before.items.find(row => row.draft_no === draftLabel);
  expect(draft).toBeTruthy();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await openMenu(page, "Dashboard");
  const card = page.getByRole("heading", { name: "Monitoring pekerjaan draf" }).locator("../../..");
  await expect(card.getByRole("columnheader")).toHaveCount(3);
  await card.getByRole("link", { name: draftLabel, exact: true }).click();
  await dialog.getByRole("button", { name: "Edit record" }).click();
  await dialog.getByLabel("Nomor order ERP").fill("QA-ERP-BROWSER");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Open ERP, belum mulai", { exact: true }).first()).toBeVisible();
  await expect(dialog.getByText("Jumlah jenis produk", { exact: false })).toContainText("1");
  const synced = await (await page.request.get(records + "orders/" + draft.id)).json();
  expect(synced.item.erp_no).toBe("QA-ERP-BROWSER");
  const after = await (await page.request.get("/api/dashboard/drafts?unit=semua")).json();
  expect(after.items.some(item => item.id === draft.id)).toBeFalsy();
  await dialog.getByRole("link", { name: /^Tahap pekerjaan/ }).click();
  await expect(page.getByRole("heading", { name: "Project Tracking" })).toBeVisible();
  await page.getByRole("button", { name: "Penerbitan SPH", exact: true }).click();
  await dialog.getByRole("button", { name: "Mulai tahap", exact: true }).click();
  await dialog.getByRole("button", { name: "Konfirmasi", exact: true }).click();
  await dialog.getByRole("button", { name: "Lanjut tahap", exact: true }).click();
  await dialog.getByRole("button", { name: "Konfirmasi", exact: true }).click();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await expect(page.getByText("Penentuan personel", { exact: true }).first()).toBeVisible();
  expect(errors).toEqual([]);
});

test("actual PostgreSQL FTE distribution and person order detail", async ({ page }) => {
  test.skip(!real, "Uses approved activity from the local evaluation snapshot.");
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await login(page);
  await openMenu(page, "Workload Analysis");
  const filters = page.getByRole("form", { name: "Filter workload aktual" });
  await filters.getByLabel("Dari", { exact: true }).fill("2026-01-01");
  await filters.getByLabel("Sampai", { exact: true }).fill("2026-12-31");
  await filters.getByRole("button", { name: "Terapkan" }).click();
  const distribution = page.locator(".workload-distribution");
  await expect(distribution.getByRole("heading", { name: "Distribusi FTE aktual" })).toBeVisible();
  await distribution.getByRole("button").first().click();
  const detail = page.getByRole("dialog");
  await expect(detail.getByRole("heading", { name: /^Pekerjaan / })).toBeVisible();
  await expect(detail.getByRole("link").first()).toBeVisible();
  await detail.getByRole("link").first().click();
  await expect(page.getByRole("heading", { level: 1, name: "Order Management" })).toBeVisible();
  await expect(page.getByRole("dialog").getByText(/Jumlah jenis produk/)).toBeVisible();
  expect(errors).toEqual([]);
});
