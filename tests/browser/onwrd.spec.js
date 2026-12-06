import { readFile } from "node:fs/promises";
import { test, expect } from "@playwright/test";

const real = Boolean(process.env.ONWRD_UI_REAL_URL);
const sections = {
  "Order Pekerjaan": ["Daftar Order & Buat Order", "Input Pelanggan & Peluang", "Tim & Surat Tugas", "Progres Pekerjaan", "Sertifikat / Hasil Pekerjaan", "Ringkasan Keuangan Order"],
  "Personel & Workload": ["Data Personel", "Kompetensi & Brevet", "Beban Kerja & FTE"],
  Keuangan: ["Invoice & Pembayaran", "Pendapatan & RKAP"],
  "Pelanggan & Peluang": ["Pelanggan & Kontak", "Pipeline & SPH"],
  Administrasi: ["Master Layanan & Workflow", "Standar Jam & Kalender", "Pengguna & Hak Akses", "Audit & Riwayat Impor", "Pusat Upload Data"],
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
  await expect(page.getByRole("heading", { name: "Ringkasan Cabang" })).toBeVisible({ timeout: 15000 });
}

test("login, all 20 menu routes, and API/console errors", async ({ page }) => {
  test.setTimeout(90000);
  for (const entry of ["/", "/index.html"]) {
    const html = await page.request.get(entry, { headers: { "If-Modified-Since": "Fri, 01 Jan 2100 00:00:00 GMT" } });
    expect(html.status()).toBe(200);
    expect(html.headers()["cache-control"]).toBe("no-store");
  }
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("console", (message) => { if (message.type() === "error" && !message.text().includes("401 (Unauthorized)")) errors.push(message.text()); });
  page.on("response", (response) => { if (response.status() >= 400 && response.status() !== 401) errors.push(response.status() + " " + response.url()); });
  await login(page);
  const nav = page.getByRole("navigation", { name: "Menu utama" });
  await expect(nav.getByRole("button")).toHaveCount(5);
  await expect(nav.getByRole("link")).toHaveCount(2);
  const names = ["Dashboard", ...Object.values(sections).flat(), "Laporan"];
  expect(names).toHaveLength(20);
  for (const name of names) {
    await openMenu(page, name);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText({ Dashboard: "Ringkasan Cabang", "Laporan": "Laporan" }[name] || name);
    await expect(page.locator("main .loading")).toHaveCount(0, { timeout: 15000 });
  }
  await page.goto("/#/products");
  await expect(page.getByRole("heading", { name: "Produk Order", level: 1 })).toBeVisible();
  expect(errors).toEqual([]);
  await page.locator(".profile").click();
  await page.getByRole("button", { name: "Keluar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Masuk ke ONWRD" })).toBeVisible();
});

test("commercial input updates the read-only customer and pipeline menus", async ({ page }) => {
  test.skip(real, "Test data belongs in the disposable browser database.");
  await login(page);
  await openMenu(page, "Input Pelanggan & Peluang");
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Nama pelanggan").fill("Pelanggan Browser QA");
  await dialog.getByLabel("Sektor", { exact: true }).fill("Pengujian");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Pelanggan Browser QA", { exact: true }).first()).toBeVisible();
  await dialog.getByRole("button", { name: "Edit record" }).click();
  await dialog.getByLabel("Alamat perusahaan").fill("Semarang");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Semarang", { exact: true })).toBeVisible();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await openMenu(page, "Pelanggan & Kontak");
  await expect(page.getByRole("button", { name: "Tambah", exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Upload Excel" })).toHaveCount(0);
  await page.getByRole("textbox", { name: "Cari record" }).fill("Browser QA");
  const customerRow = page.getByRole("row", { name: /Pelanggan Browser QA/ });
  await expect(customerRow).toBeVisible();
  await customerRow.getByRole("button").click();
  await expect(dialog.getByText("Semarang", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Edit record" })).toHaveCount(0);
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Ekspor Excel", exact: true }).click();
  expect((await downloadPromise).suggestedFilename()).toBe("ONWRD-customers.xlsx");
  await openMenu(page, "Pipeline & SPH");
  await expect(page.getByRole("button", { name: "Tambah", exact: true })).toHaveCount(0);
  await openMenu(page, "Input Pelanggan & Peluang");
  await page.getByRole("link", { name: "Peluang", exact: true }).click();
  await expect(page.getByRole("button", { name: "Tambah", exact: true })).toBeVisible();
});

test("customer shortcuts and phase-specific TKDN letters work in the application", async ({ page }) => {
  test.setTimeout(60000);
  test.skip(real, "This workflow creates records in the disposable browser database.");
  await login(page);
  const create = async (name, data) => {
    const response = await page.request.post("/api/records/" + name, { data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  };
  const customer = await create("customers", { name: "Legalitas Surat Tugas Browser QA" });
  await page.goto("/#/customers");
  await page.getByLabel("Cari record").fill(customer.name);
  const customerRow = page.getByRole("row").filter({ hasText: customer.name });
  await customerRow.getByRole("link", { name: "Edit profil", exact: true }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Alamat perusahaan", { exact: true }).fill("Kantor uji");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Kantor uji", { exact: true })).toBeVisible();
  await dialog.getByRole("link", { name: "Alamat", exact: true }).click();
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  await dialog.getByLabel("Nama lokasi").fill("Pabrik uji");
  await dialog.getByLabel("Jenis lokasi").selectOption("pabrik");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Pabrik uji", { exact: true }).first()).toBeVisible();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await page.getByRole("link", { name: "File legalitas", exact: true }).click();
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  await dialog.getByLabel("Jenis dokumen").selectOption("NIB");
  await dialog.getByLabel("Judul dokumen").fill("NIB uji");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await dialog.getByLabel(/File PDF, JPG/).setInputFiles({
    name: "uji.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-1.4\n%%EOF"),
  });
  await dialog.getByRole("button", { name: "Unggah legalitas" }).click();
  const attachment = dialog.getByRole("link", { name: "uji.pdf" });
  await expect(attachment).toBeVisible();
  const downloaded = page.waitForEvent("download");
  await attachment.click();
  expect((await downloaded).suggestedFilename()).toBe("uji.pdf");

  const lookup = await page.request.get("/api/records/portfolios?f_code=PIK");
  const pid = (await lookup.json()).items[0].id;
  const available = await page.request.get("/api/records/services?f_code=PIK-TKDN");
  const service = (await available.json()).items[0] || await create("services", {
    name: "TKDN pilot browser", code: "PIK-TKDN", portfolio_id: pid, requires_application: true,
  });
  const order = await create("orders", {
    erp_no: "QA-SURAT-01", title: "Order Surat Tugas Browser", service_id: service.id,
    portfolio_id: pid, customer_id: customer.id,
  });
  const person = await create("employees", { name: "Verifikator Browser QA" });
  const dates = { start_on: "2026-08-17", end_on: "2026-08-18" };
  await create("assignments", { order_id: order.id, employee_id: person.id, assignment_role: "Assessor", ...dates });
  await create("task_letters", {
    order_id: order.id, phase: "Verifikasi Lapangan", issued_on: dates.start_on,
    letter_no: "VL-BROWSER", subject: "Verifikasi lapangan uji", ...dates,
  });
  await page.goto("/#/orders?id=" + order.id);
  await dialog.getByRole("link", { name: "Surat Tugas TKDN", exact: true }).click();
  await page.getByRole("button", { name: "Tambah", exact: true }).click();
  await dialog.getByRole("combobox", { name: "Kegiatan", exact: true }).selectOption("Opening Meeting");
  await dialog.getByLabel("Nomor Surat Tugas").fill("OM-BROWSER");
  await dialog.getByLabel("Perihal").fill("Opening meeting uji");
  await dialog.getByLabel("Tanggal surat").fill(dates.start_on);
  await dialog.getByLabel("Mulai kegiatan").fill(dates.start_on);
  await dialog.getByLabel("Selesai kegiatan").fill(dates.end_on);
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  const selection = dialog.getByLabel("Penugasan verifikator");
  await expect(selection.locator("option")).toHaveCount(2);
  await selection.selectOption({ index: 1 });
  await dialog.getByRole("button", { name: "Tambah verifikator" }).click();
  await expect(dialog.getByText("Verifikator Browser QA · Assessor")).toBeVisible();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await expect(page.getByRole("row").filter({ hasText: "OM-BROWSER" })).toBeVisible();
  await expect(page.getByRole("row").filter({ hasText: "VL-BROWSER" })).toBeVisible();
});

test("mobile layout and navigation", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page);
  await page.getByRole("button", { name: "Buka navigasi" }).click();
  await openMenu(page, "Daftar Order & Buat Order");
  await expect(page.getByRole("heading", { name: "Daftar Order & Buat Order" })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
});

test("actual PostgreSQL dashboard, period filter, and transaction drill-down", async ({ page }) => {
  test.skip(!real, "Requires the locally imported workbooks.");
  await login(page);
  await page.getByLabel("Periode", { exact: true }).selectOption("2026");
  await page.getByRole("link", { name: "Ringkasan Keuangan", exact: true }).click();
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
  await chart.getByRole("link").first().click();
  await expect(page.getByRole("heading", { name: "Pendapatan & RKAP", exact: true })).toBeVisible();
  await expect(page.getByRole("table").first()).toBeVisible();
  await expect(page.getByRole("button", { name: /hapus filter Mulai/i })).toBeVisible();
  await page.getByRole("link", { name: "Dashboard", exact: true }).click();
  await page.getByRole("link", { name: "Ringkasan Keuangan", exact: true }).click();
  await page.getByLabel("Periode", { exact: true }).selectOption("2025");
  await expect(page.getByLabel("Periode", { exact: true })).toHaveValue("2025");
  await expect(chart.getByRole("link").first()).toBeVisible();
});

test("new order recommends personnel and saves two PICs and two Assessors", async ({ page }) => {
  test.setTimeout(60000);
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
  const service = await create("services", { code: "QA-TEAM", name: "Layanan QA tim", portfolio_id: portfolio, requires_application: false });
  const customer = await create("customers", { name: "Pelanggan QA tim" });
  const one = await create("employees", { name: "Personel tim Alfa" });
  const catalogue = await create("work_catalog", { service_id: service.id, kind: "produk", name: "Motor QA tim" });
  for (const name of ["Bravo", "Charlie", "Delta"]) await create("employees", { name: "Personel tim " + name });
  await create("competencies", { employee_id: one.id, name: "Inspeksi QA", issued_on: "2021-01-01" });
  await create("service_requirements", { service_id: service.id, catalog_product_id: catalogue.id, name: "Inspeksi QA",
    assignment_role: "PIC", certificate_required: false });
  const tracked = await create("orders", { title: "Riwayat beban tim", customer_id: customer.id, service_id: service.id,
    portfolio_id: portfolio, team: [{ employee_id: one.id, role: "PIC" }] });
  expect((await page.request.patch("/api/records/orders/" + tracked.id, {
    data: { version: tracked.version, status: "batal" },
  })).ok()).toBeTruthy();

  await openMenu(page, "Daftar Order & Buat Order");
  await page.getByRole("button", { name: "Buat order", exact: true }).click();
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
  await expect(dialog.getByLabel("Kompleksitas")).toHaveCount(0);
  await expect(dialog.getByLabel("Dokumen siap unggah SIINas")).toHaveCount(0);
  await dialog.getByRole("button", { name: "Tambah jenis pekerjaan baru", exact: true }).click();
  await dialog.getByLabel("Nama jenis pekerjaan baru", { exact: true }).fill("Inspeksi pompa QA");
  await dialog.getByRole("button", { name: "Simpan jenis pekerjaan", exact: true }).click();
  await expect(dialog.getByRole("combobox", { name: "Jenis pekerjaan", exact: true })).toHaveValue("Inspeksi pompa QA");
  const candidate = dialog.getByRole("article", { name: "Personel tim Alfa", exact: true });
  await expect(candidate.getByText("Prioritas utama", { exact: true })).toBeVisible();
  await candidate.getByRole("button", { name: "Pilih Personel tim Alfa sebagai PIC" }).click();
  await dialog.getByRole("button", { name: "Pilih Personel tim Bravo sebagai PIC" }).click();
  await dialog.getByRole("button", { name: "Tambah Assessor" }).click();
  await dialog.getByRole("button", { name: "Pilih Personel tim Charlie sebagai Assessor" }).click();
  await dialog.getByRole("button", { name: "Pilih Personel tim Delta sebagai Assessor" }).click();
  await dialog.getByRole("button", { name: "Hapus Assessor" }).last().click();
  await dialog.getByRole("button", { name: "Pilih Personel tim Delta sebagai Assessor" }).click();
  await expect(dialog.getByRole("combobox", { name: /Personel PIC|Personel Assessor/ })).toHaveCount(0);
  await expect(dialog.getByLabel(/Alasan pemilihan/)).toHaveCount(0);
  await dialog.getByRole("button", { name: "Tambah kompetensi", exact: true }).click();
  await dialog.getByRole("textbox", { name: "Kompetensi 1", exact: false }).fill("Kaji dokumen QA");
  await dialog.getByLabel("Berlaku untuk 1").selectOption("Assessor");
  await expect(dialog.getByText(/Setelah disimpan · 0,5 poin/)).toHaveCount(4);
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Personel tim Delta · Assessor", { exact: false })).toBeVisible();
  await expect(dialog.getByText("Kaji dokumen QA · Assessor", { exact: true })).toBeVisible();
  await expect(dialog.getByRole("link", { name: /Permohonan SIINas/ })).toHaveCount(0);
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  await openMenu(page, "Beban Kerja & FTE");
  await expect(page.getByRole("heading", { name: "FTE aktual dan pekerjaan personel" })).toBeVisible();
  const actualFilters = page.getByRole("form", { name: "Filter workload aktual" });
  await expect(actualFilters.getByRole("combobox")).toHaveCount(0);
  await page.getByRole("link", { name: "FTE & Workload Workbook", exact: true }).click();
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
  await openMenu(page, "Tim & Surat Tugas");
  await page.getByRole("link", { name: "Tim order", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Distribusi workload" })).toBeVisible();
  expect(pageErrors).toEqual([]);
});

test("create a draft, register the same order in ERP, and follow progress", async ({ page }) => {
  test.setTimeout(90000);
  test.skip(real, "Draft persistence uses the isolated browser database.");
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  await login(page);
  const records = "/api/records/";
  const ports = await (await page.request.get(records + "portfolios?f_code=KSP")).json();
  const service = await page.request.post(records + "services", { data: {
    code: "QA-DRAFT-UI", name: "Layanan draf QA", portfolio_id: ports.items[0].id, requires_application: false,
  } });
  expect(service.ok()).toBeTruthy();
  await openMenu(page, "Daftar Order & Buat Order");
  await page.getByRole("button", { name: "Buat order", exact: true }).click();
  const dialog = page.getByRole("dialog");
  const choose = async (label, name) => {
    await dialog.getByRole("combobox", { name: label, exact: true }).fill(name);
    await dialog.getByRole("option", { name, exact: true }).click();
  };
  await choose("Portofolio", "KSP");
  await choose("Layanan", "Layanan draf QA");
  await dialog.getByRole("button", { name: "Tambah pelanggan baru", exact: true }).click();
  await dialog.getByLabel("Nama pelanggan baru", { exact: true }).fill("Pelanggan draf QA");
  await dialog.getByRole("button", { name: "Simpan pelanggan", exact: true }).click();
  await expect(dialog.getByRole("combobox", { name: "Pelanggan", exact: true })).toHaveValue("Pelanggan draf QA");
  await dialog.getByRole("textbox", { name: "Pekerjaan", exact: true }).fill("Inspeksi draf QA");
  await dialog.getByLabel("Alamat perusahaan").fill("Kantor QA");
  await dialog.getByLabel("Lokasi proyek").fill("Pabrik QA");
  await dialog.getByRole("button", { name: "Tambah produk", exact: true }).click();
  await dialog.getByRole("textbox", { name: /Jenis produk 1/ }).fill("Peralatan QA");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(dialog.getByText("Draf ERP", { exact: true }).first()).toBeVisible();
  const draftLabel = await dialog.locator(".dialog-head p").innerText();
  expect(draftLabel).toMatch(/^DRAFT-\d+$/);
  const before = await (await page.request.get("/api/dashboard/drafts?unit=semua")).json();
  const draft = before.items.find(row => row.draft_no === draftLabel);
  expect(draft).toBeTruthy();
  await dialog.getByRole("button", { name: "Tutup", exact: true }).click();
  const exportOrder = page.waitForEvent("download");
  await page.getByRole("link", { name: "Ekspor Excel", exact: true }).click();
  expect((await exportOrder).suggestedFilename()).toBe("ONWRD-orders.xlsx");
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
  await expect(page.getByRole("heading", { name: "Progres Pekerjaan" })).toBeVisible();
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
  await openMenu(page, "Beban Kerja & FTE");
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
  await expect(page.getByRole("heading", { level: 1, name: "Daftar Order & Buat Order" })).toBeVisible();
  await expect(page.getByRole("dialog").getByText(/Jumlah jenis produk/)).toBeVisible();
  expect(errors).toEqual([]);
});


test("intelligence dashboards, customer profile, snapshot, and reconciliation", async ({ page }) => {
  test.setTimeout(60000);
  test.skip(real, "Writes a customer and a forecast to an isolated database.");
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.on("response", response => {
    if (response.status() >= 400 && response.status() !== 401) errors.push(response.status() + " " + response.url());
  });
  await login(page);

  const ports = await (await page.request.get("/api/records/portfolios?f_code=PIK")).json();
  const saved = await page.request.post("/api/records/customers", { data: { name: "Pelanggan Intelligence UI" } });
  expect(saved.status()).toBe(201);
  const customer = await saved.json();
  const serviceResponse = await page.request.post("/api/records/services", { data: {
    code: "QA-INTEL-PIPE", name: "Jasa Pipeline UI", portfolio_id: ports.items[0].id,
  } });
  expect(serviceResponse.status()).toBe(201);
  const service = await serviceResponse.json();
  expect((await page.request.post("/api/records/prospects", { data: {
    title: "Peluang UI", customer_id: customer.id, service_id: service.id,
    amount: 500, probability: 40, probability_basis: "Asumsi QA",
  } })).status()).toBe(201);

  await page.getByRole("link", { name: "Monitoring Operasional", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Order aktif per tahap" })).toBeVisible();
  await page.getByText("Peringatan & tindakan", { exact: true }).click();
  await page.getByRole("button", { name: "Perbarui daftar tindakan" }).click();
  await expect(page.getByText(/peringatan baru dari/)).toBeVisible();
  await page.getByRole("link", { name: "Ringkasan Keuangan", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Ringkasan Keuangan", level: 1 })).toBeVisible();
  await openMenu(page, "Pipeline & SPH");
  await page.getByText("Umur peluang dan distribusi per jasa", { exact: true }).click();
  await expect(page.getByRole("link", { name: "Jasa Pipeline UI", exact: true })).toBeVisible();

  await openMenu(page, "Pelanggan & Kontak");
  await page.getByRole("link", { name: "Profil & histori", exact: true }).click();
  await page.getByRole("combobox", { name: "Cari pelanggan untuk Customer 360" }).fill(customer.name);
  await page.getByRole("option", { name: customer.name, exact: true }).click();
  await expect(page.getByRole("heading", { name: customer.name })).toBeVisible();
  await page.getByRole("link", { name: "Peta pasar", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Peta lokasi pelanggan" })).toBeVisible();
  await expect(page.getByText("Belum ada koordinat tervalidasi", { exact: true })).toBeVisible();

  await openMenu(page, "Pendapatan & RKAP");
  await page.getByRole("link", { name: "Model forecasting" }).click();
  await expect(page.getByRole("heading", { name: "Benchmark statistik" })).toBeVisible();
  await page.getByRole("button", { name: "Simpan snapshot forecast" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Nama snapshot").fill("Forecast Intelligence UI");
  await dialog.getByRole("button", { name: "Simpan", exact: true }).click();
  await expect(page.getByText(/Snapshot #\d+ tersimpan/)).toBeVisible();
  await page.getByRole("link", { name: "Snapshot forecast", exact: true }).click();
  await page.getByRole("button", { name: "Lihat detail Forecast Intelligence UI" }).click();
  await expect(page.getByRole("heading", { name: /^Evaluasi forecast/ })).toBeVisible();
  await page.getByRole("button", { name: "Tutup", exact: true }).click();

  await openMenu(page, "Audit & Riwayat Impor");
  await page.getByRole("link", { name: "Kualitas data", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Kualitas dan rekonsiliasi data" })).toBeVisible();
  expect(errors).toEqual([]);
});


test("workbook register, personnel calendar, and report export", async ({ page }) => {
  test.setTimeout(90000);
  test.skip(real, "Synthetic records belong in the isolated database.");
  await login(page);
  const create = async (name, data) => {
    const response = await page.request.post("/api/records/" + name, { data });
    expect(response.status(), await response.text()).toBe(201);
    return response.json();
  };
  const portfolio = (await (await page.request.get("/api/records/portfolios?f_code=KSP")).json()).items[0];
  const service = await create("services", { code: "QA-RPS", name: "Jasa workbook", portfolio_id: portfolio.id });
  const customer = await create("customers", { name: "Pelanggan workbook" });
  const person = await create("employees", { name: "Personel kalender" });
  const now = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Jakarta" }).format(new Date());
  const job = await create("orders", { erp_no: "QA-ORDER-WORKBOOK", portfolio_id: portfolio.id, service_id: service.id,
    customer_id: customer.id, received_on: now, title: "Order workbook", pic_id: person.id, meeting_on: now });
  await create("certificates", { order_id: job.id, number: "QA-REGISTER-RPS", issued_on: now, validity: "tanpa_masa_berlaku" });

  await openMenu(page, "Sertifikat / Hasil Pekerjaan");
  const register = page.getByRole("row", { name: /QA-REGISTER-RPS/ });
  await expect(register).toContainText("Tanpa masa berlaku");
  await openMenu(page, "Tim & Surat Tugas");
  await page.getByRole("link", { name: "Kalender jadwal", exact: true }).click();
  await expect(page.getByRole("link", { name: /Personel kalender.*Opening meeting/ })).toBeVisible();
  await openMenu(page, "Ringkasan Keuangan Order");
  await expect(page.getByText("Kesiapan tagih dan realisasi")).toBeVisible();
  await expect(page.getByRole("button", { name: "Tambah", exact: true })).toHaveCount(0);
  await openMenu(page, "Laporan");
  await page.getByRole("link", { name: "Personel", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Rekap pekerjaan personel" })).toBeVisible();
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Unduh laporan Excel", exact: true }).click();
  expect((await download).suggestedFilename()).toBe("ONWRD-laporan-personel.xlsx");
});
