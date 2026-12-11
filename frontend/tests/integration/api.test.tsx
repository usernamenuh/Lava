import { AxiosError } from "axios";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { delay, http as mock, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { api, http, setApiSession } from "../../src/api/client";
import { alertSchema } from "../../src/api/contracts";
import {
  deliveryByDay,
  deliveryTotals,
  number,
  sourceLink,
  timestamp,
} from "../../src/api/presentation";
import { createQueryClient, queries } from "../../src/api/queries";
import { EmptyState, QueryBoundary } from "../../src/components/ui";

const server = setupServer();
const base = window.location.origin;
const initialAdapter = http.defaults.adapter;
const overviewUrl = base + "/api/v1/admin/overview";

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  cleanup();
  server.resetHandlers();
  setApiSession(undefined);
  http.defaults.adapter = initialAdapter;
});
afterAll(() => server.close());

function DemoPanel() {
  const overview = useQuery(queries.overview);
  return (
    <QueryBoundary query={overview}>
      {(data) =>
        data.kpi.total_whatsapp_users === undefined ? (
          <EmptyState title="Ringkasan tersedia sebagian" />
        ) : (
          <p>Sesi: {number(data.kpi.total_whatsapp_users)}</p>
        )
      }
    </QueryBoundary>
  );
}

describe("REST integration and UI states", () => {
  it("renders pending then partial data and sends the bearer token", async () => {
    setApiSession("integration-test-token");
    server.use(
      mock.get(overviewUrl, async ({ request }) => {
        expect(request.headers.get("authorization")).toBe(
          "Bearer integration-test-token",
        );
        await delay(35);
        return HttpResponse.json({ kpi: {} });
      }),
    );
    render(
      <QueryClientProvider client={createQueryClient()}>
        <DemoPanel />
      </QueryClientProvider>,
    );
    expect(screen.getByRole("status", { name: "Memuat data" })).not.toBeNull();
    expect(
      await screen.findByText("Ringkasan tersedia sebagian"),
    ).not.toBeNull();
  });

  it("retains zero as a valid metric", async () => {
    server.use(
      mock.get(overviewUrl, () =>
        HttpResponse.json({ kpi: { total_whatsapp_users: 0 } }),
      ),
    );
    render(
      <QueryClientProvider client={createQueryClient()}>
        <DemoPanel />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Sesi: 0")).not.toBeNull();
  });

  it("rejects an invalid response schema", async () => {
    server.use(
      mock.get(overviewUrl, () =>
        HttpResponse.json({ kpi: { total_whatsapp_users: "12" } }),
      ),
    );
    await expect(api.overview()).rejects.toMatchObject({ kind: "invalid" });
  });

  it("distinguishes backend unavailability and request timeout", async () => {
    server.use(
      mock.get(overviewUrl, () => new HttpResponse(null, { status: 503 })),
    );
    await expect(api.overview()).rejects.toMatchObject({ kind: "network" });
    http.defaults.adapter = async (config) => {
      expect(config.timeout).toBe(12_000);
      throw new AxiosError("timeout", "ECONNABORTED", config);
    };
    await expect(api.overview()).rejects.toMatchObject({ kind: "timeout" });
  });

  it("invalidates a current session on unauthorized instead of retrying", async () => {
    let failure: string | undefined;
    let requests = 0;
    setApiSession("expired-test-token", (kind) => {
      failure = kind;
    });
    server.use(
      mock.get(overviewUrl, () => {
        requests++;
        return new HttpResponse(null, { status: 401 });
      }),
    );
    await expect(api.overview()).rejects.toMatchObject({
      kind: "unauthorized",
    });
    expect(requests).toBe(1);
    expect(failure).toBe("unauthorized");
  });

  it("shows an accessible error when the backend is down", async () => {
    server.use(
      mock.get(overviewUrl, () => new HttpResponse(null, { status: 503 })),
    );
    render(
      <QueryClientProvider client={createQueryClient()}>
        <DemoPanel />
      </QueryClientProvider>,
    );
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Backend LAVA belum dapat dijangkau",
    );
  });
});

describe("monitoring data semantics", () => {
  const real = alertSchema.parse({
    id: "real",
    is_simulation: false,
    delivery_stats: { sent: 1, failed: 1, dry_run: 1 },
    deliveries: [
      {
        phone_masked: "private",
        status: "sent",
        sent_at: "2026-12-09T10:00:00",
      },
      { status: "failed", sent_at: "2026-12-09T22:00:00" },
      { status: "dry_run", sent_at: "2026-12-09T22:00:00" },
    ],
  });
  const simulated = alertSchema.parse({
    id: "demo",
    is_simulation: true,
    delivery_stats: { sent: 9, failed: 5 },
    deliveries: real.deliveries,
  });

  it("excludes simulations and dry runs from real totals and chart", () => {
    expect(deliveryTotals([real, simulated])).toEqual({ sent: 1, failed: 1 });
    expect(deliveryByDay([real, simulated])).toEqual([
      { day: "9 Des", sent: 1, failed: 0 },
      { day: "10 Des", sent: 0, failed: 1 },
    ]);
    expect(real.deliveries?.[0]).not.toHaveProperty("phone_masked");
  });

  it("treats unknown fields as unavailable rather than zero", () => {
    expect(deliveryTotals([{ id: "unclassified" }])).toBeUndefined();
    expect(number()).toBe("—");
  });

  it("formats backend timestamps and rejects executable URL schemes", () => {
    expect(timestamp("2026-12-09T22:00:00")).toContain("05.00 WIB");
    expect(sourceLink("javascript:alert(1)")).toBeUndefined();
    expect(sourceLink("https://magma.esdm.go.id/")).toBe(
      "https://magma.esdm.go.id/",
    );
  });

  it("parses citizen reports inbox and admin follow-up responses", async () => {
    setApiSession("admin-token");
    const sampleReport = {
      id: "rep-1",
      reference_code: "LAP-20261211-AB12",
      phone_masked: "62812****7890",
      reporter_name: "Warga Uji",
      category: "landslide",
      category_label: "Gerakan Tanah / Longsor",
      title: "Jalan tertutup longsor",
      area: "Kec. Cililin, Kabupaten Bandung Barat",
      regency: "Kabupaten Bandung Barat",
      province: "Jawa Barat",
      latitude: -6.9512,
      longitude: 107.4561,
      description: "Tanah longsor menutup jalan desa sejak pagi.",
      input_type: "text",
      language: "id",
      status: "new",
      status_label: "Baru Masuk",
      priority: "high",
      priority_label: "Tinggi",
      admin_notes: null,
      handled_by: null,
      handled_at: null,
      notified_reporter_at: null,
      created_at: "2026-12-11T02:00:00",
      updated_at: "2026-12-11T02:00:00",
    };

    server.use(
      mock.get(base + "/api/v1/admin/reports", () =>
        HttpResponse.json({
          status: "success",
          total: 1,
          counts: { total: 1, new: 1, in_progress: 0, resolved: 0, rejected: 0 },
          items: [sampleReport],
        }),
      ),
      mock.put(base + "/api/v1/admin/reports/rep-1", () =>
        HttpResponse.json({
          status: "success",
          whatsapp_notified: true,
          whatsapp_error: null,
          item: {
            ...sampleReport,
            status: "in_progress",
            status_label: "Sedang Ditindaklanjuti",
            admin_notes: "Diteruskan ke BPBD.",
            handled_by: "admin@lava.id",
          },
        }),
      ),
    );

    const list = await api.reports();
    expect(list.counts.new).toBe(1);
    expect(list.items[0].reference_code).toBe("LAP-20261211-AB12");

    const updated = await api.updateReport("rep-1", {
      status: "in_progress",
      admin_notes: "Diteruskan ke BPBD.",
      notify_reporter: true,
    });
    expect(updated.whatsapp_notified).toBe(true);
    expect(updated.item.status).toBe("in_progress");
  });
});
