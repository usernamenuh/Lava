import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { signIn } from "../fixtures/sign-in";

test.beforeEach(() => {
  test.skip(
    !process.env.LAVA_E2E_EMAIL || !process.env.LAVA_E2E_PASSWORD,
    "Set credentials for the isolated backend",
  );
});

test("reads monitoring, notification, location, and AI data without invoking mutations", async ({
  page,
}) => {
  const apiPaths = new Set<string>();
  const mutations: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (!path.startsWith("/api/")) return;
    apiPaths.add(path);
    if (request.method() !== "GET" && path !== "/api/v1/auth/login")
      mutations.push(path);
  });
  await signIn(page);
  await page
    .getByRole("link", { name: "Monitoring bencana", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Daftar gunung api" }),
  ).toBeVisible();
  const volcano = page
    .getByRole("region", { name: "Gunung api terpantau" })
    .getByRole("button")
    .filter({ hasNotText: /Tingkat aktivitas|Provinsi|Kabupaten|Gunung api/ })
    .first();
  await volcano.click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(volcano).toBeFocused();
  await page.getByRole("button", { name: "Gempa", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Gempa bumi" })).toBeVisible();
  await page
    .getByRole("link", { name: "Lokasi pengguna", exact: true })
    .click();
  await expect(page.getByText("Belum didukung oleh API")).toBeVisible();
  await page
    .getByRole("link", { name: "Pusat notifikasi", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Riwayat peringatan" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Performa AI", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Penggunaan bahasa" }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Laporan", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Pengaduan masyarakat" }),
  ).toBeVisible();
  await expect(page.getByText("Belum ada pengaduan masuk")).toBeVisible();
  expect(apiPaths).toContain("/api/v1/admin/disasters/summary");
  expect(apiPaths).toContain("/api/v1/admin/overview");
  expect(apiPaths).not.toContain("/api/v1/admin/subscribers");
  expect(apiPaths).not.toContain("/api/v1/admin/conversations");
  expect(mutations).toEqual([]);
});

test("shows clearly labeled complaint examples with search, filters, and detail", async ({
  page,
}) => {
  await signIn(page);
  const complaintsRequests: string[] = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (/^\/api\/.*(reports|complaints|pengaduan)/.test(path))
      complaintsRequests.push(path);
  });

  await page.getByRole("link", { name: "Laporan", exact: true }).click();
  await expect(page.getByText("Belum ada pengaduan masuk")).toBeVisible();
  await expect(
    page.getByRole("region", { name: "Daftar contoh pengaduan" }),
  ).toHaveCount(0);
  await page.getByRole("button", { name: "Lihat contoh pengaduan" }).click();
  await expect(page.getByText("Simulasi", { exact: true })).toBeVisible();

  const table = page.getByRole("region", { name: "Daftar contoh pengaduan" });
  await expect(table.locator("tbody tr")).toHaveCount(3);
  const query = page.getByRole("searchbox", { name: "Cari pengaduan" });
  await query.fill("sim-002");
  await expect(table.locator("tbody tr")).toHaveCount(1);

  const complaint = table.getByRole("button", {
    name: "Jalan penghubung tertutup longsor",
  });
  await complaint.click();
  const details = page.getByRole("dialog", {
    name: "Jalan penghubung tertutup longsor",
  });
  await expect(details.getByText("SIM-002")).toBeVisible();
  await expect(details.getByText("Isi pengaduan")).toBeVisible();
  await expect(
    details.getByText("Chatbot WhatsApp", { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(details).toHaveCount(0);
  await expect(complaint).toBeFocused();

  await query.clear();
  await page
    .getByRole("combobox", { name: "Jenis bencana" })
    .selectOption("Gempa bumi");
  await expect(table.locator("tbody tr")).toHaveCount(1);
  await expect(
    table.getByRole("button", { name: "Getaran gempa dirasakan warga" }),
  ).toBeVisible();
  await query.fill("tidak ada pengaduan dengan kata ini");
  await expect(
    page.getByText("Tidak ada hasil", { exact: true }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Sembunyikan simulasi" }).click();
  await expect(page.getByText("Belum ada pengaduan masuk")).toBeVisible();
  expect(complaintsRequests).toEqual([]);
});

test("renders at requested viewport widths and supports dynamic island and mobile navigation", async ({
  page,
}) => {
  await signIn(page);
  for (const width of [1440, 1024, 768, 390]) {
    await page.setViewportSize({ width, height: 900 });
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  }
  const island = page.getByRole("button", { name: /Status layanan/ });
  await island.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Frontend mengambil data")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(island).toHaveAttribute("aria-expanded", "false");
  await page.getByRole("button", { name: "Buka navigasi" }).click();
  await expect(
    page.getByRole("dialog", { name: "Navigasi workspace" }),
  ).toBeVisible();
  await page
    .getByRole("dialog")
    .getByRole("link", { name: "Lokasi pengguna" })
    .click();
  await expect(
    page.getByRole("heading", { name: "Lokasi pengguna" }),
  ).toBeVisible();
});

test("passes WCAG A and AA axe checks for login and dashboard", async ({
  page,
}) => {
  const axe = () =>
    new AxeBuilder({ page })
      .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
      .analyze();
  await page.goto("/login");
  await expect(
    page.getByRole("heading", { name: "Masuk ke LAVA" }),
  ).toBeVisible();
  expect(
    (await axe()).violations.map(({ id, nodes }) => ({
      id,
      targets: nodes.map((node) => node.target),
    })),
  ).toEqual([]);
  await signIn(page);
  await expect(page.locator(".floating-sidebar")).toHaveCSS("opacity", "1");
  expect(
    (await axe()).violations.map(({ id, nodes }) => ({
      id,
      targets: nodes.map((node) => node.target),
    })),
  ).toEqual([]);
});

test("reports a stalled backend request and keeps cached data when offline", async ({
  page,
}) => {
  await signIn(page);
  await page.route("**/api/v1/admin/disasters/summary", () => {});
  await page
    .getByRole("link", { name: "Monitoring bencana", exact: true })
    .click();
  await expect(page.getByRole("alert")).toContainText(
    "Backend membutuhkan waktu terlalu lama",
    { timeout: 17_000 },
  );
  await page.getByRole("link", { name: "Ringkasan", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Pusat pemantauan LAVA" }),
  ).toBeVisible();
  await page.context().setOffline(true);
  await expect(
    page.getByText("Perangkat offline.", { exact: false }),
  ).toBeVisible();
  await expect(page.getByText("Sesi WhatsApp", { exact: true })).toBeVisible();
  await page.context().setOffline(false);
});

test("renders the lazy chart from recorded delivery fixtures without sending messages", async ({
  page,
}) => {
  await page.route("**/api/v1/admin/alerts", (route) =>
    route.fulfill({
      json: {
        total: 2,
        items: [
          {
            id: "fixture-real",
            title: "Peringatan uji",
            is_simulation: false,
            delivery_stats: { sent: 2, failed: 1, dry_run: 1 },
            deliveries: [
              { status: "sent", sent_at: "2026-12-09T08:00:00" },
              { status: "sent", sent_at: "2026-12-09T08:01:00" },
              { status: "failed", sent_at: "2026-12-09T08:02:00" },
              { status: "dry_run", sent_at: "2026-12-09T08:03:00" },
            ],
          },
          {
            id: "fixture-sim",
            title: "Simulasi uji",
            is_simulation: true,
            delivery_stats: { sent: 4, failed: 2 },
          },
        ],
      },
    }),
  );
  await signIn(page);
  await expect(page.locator(".recharts-wrapper svg").first()).toBeVisible();
  await page.getByText("Tabel upaya per hari").click();
  const row = page.getByRole("row").filter({ hasText: "9 Des" });
  await expect(row.getByRole("cell").nth(1)).toHaveText("2");
  await expect(row.getByRole("cell").nth(2)).toHaveText("1");
});

test("uses Lenis on desktop and restores native scroll with reduced motion", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1440, height: 720 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await signIn(page);

  const root = page.locator("html");
  await expect(root).toHaveClass(/\blenis\b/);
  await page.mouse.move(850, 360);
  await page.mouse.wheel(0, 380);
  await expect
    .poll(() => page.evaluate(() => window.scrollY))
    .toBeGreaterThan(80);
  await expect
    .poll(() =>
      page.locator(".hero-landscape img").evaluate((image) => {
        const transform = getComputedStyle(image).transform;
        return transform === "none" ? 0 : new DOMMatrixReadOnly(transform).m42;
      }),
    )
    .toBeGreaterThan(2);

  await page.emulateMedia({ reducedMotion: "reduce" });
  await expect(root).not.toHaveClass(/\blenis\b/);
  await expect(page.locator(".hero-landscape img")).toHaveCSS(
    "transform",
    "none",
  );

  await page
    .getByRole("link", { name: "Monitoring bencana", exact: true })
    .click();
  await expect(
    page.getByRole("heading", { name: "Monitoring informasi kebencanaan" }),
  ).toBeVisible();
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBe(0);
});
