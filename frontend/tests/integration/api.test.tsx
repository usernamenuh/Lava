import { AxiosError } from "axios";
import { afterAll, afterEach, beforeAll, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { QueryClientProvider, useQuery } from "@tanstack/react-query";
import { delay, http as mock, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { api, http, setApiSession } from "../../src/api/client";
import { alertSchema } from "../../src/api/contracts";
import {
  deliveryActivityByDay,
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

  it("builds a continuous 7-day WIB activity series including previous days and real alerts", () => {
    const earlierReal = alertSchema.parse({
      id: "real-older",
      is_simulation: false,
      created_at: "2026-12-09T04:00:00",
      delivery_stats: { sent: 0, failed: 0 },
      deliveries: [],
    });
    const todayReal = alertSchema.parse({
      id: "real-today",
      is_simulation: false,
      created_at: "2026-12-11T08:20:00",
      delivery_stats: { sent: 2, failed: 0 },
      deliveries: [
        { status: "sent", sent_at: "2026-12-11T08:20:25" },
        { status: "sent", sent_at: "2026-12-11T08:20:27" },
        { status: "dry_run", sent_at: "2026-12-11T09:00:00" },
      ],
    });
    const series = deliveryActivityByDay(
      [earlierReal, todayReal, simulated],
      7,
      new Date("2026-12-12T04:00:00+07:00"),
    );
    expect(series).toHaveLength(7);
    expect(series.map((d) => d.day)).toEqual([
      "6 Des",
      "7 Des",
      "8 Des",
      "9 Des",
      "10 Des",
      "11 Des",
      "12 Des",
    ]);
    expect(series.find((d) => d.day === "9 Des")).toEqual({
      day: "9 Des",
      alerts: 1,
      sent: 0,
      failed: 0,
    });
    expect(series.find((d) => d.day === "11 Des")).toEqual({
      day: "11 Des",
      alerts: 1,
      sent: 2,
      failed: 0,
    });
    expect(deliveryActivityByDay([simulated], 7)).toEqual([]);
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

  it("parses Knowledge Base documents, red bounding-box detail, toggle, and validation errors", async () => {
    const sampleDoc = {
      id: "doc-1",
      title: "Panduan Evakuasi Merapi",
      original_filename: "Panduan_Evakuasi_Merapi.pdf",
      file_type: "pdf",
      mime_type: "application/pdf",
      file_size_bytes: 12450,
      content_hash: "a".repeat(64),
      upload_source: "whatsapp",
      uploaded_by: "admin@lava.pvmbg.go.id",
      uploaded_by_admin_id: "adm-1",
      whatsapp_phone_masked: "62812****890",
      processing_status: "Completed",
      validation_code: "ok_digital",
      error_detail: null,
      is_active: true,
      total_pages: 2,
      pages_with_text: 2,
      total_images: 0,
      total_words: 120,
      total_characters: 780,
      total_chunks: 2,
      stored_chunks: 2,
      stored_embeddings: 2,
      embedding_model: "lava-multilingual-hash-384",
      page_dimensions: [
        { page: 1, width: 595, height: 842, char_count: 420, image_count: 0, has_text: true },
      ],
      has_stored_file: true,
      uploaded_at: "2026-12-12T03:00:00",
      processing_started_at: "2026-12-12T03:00:00",
      processing_completed_at: "2026-12-12T03:00:01",
      updated_at: "2026-12-12T03:00:01",
    };

    server.use(
      mock.get(base + "/api/v1/admin/documents", () =>
        HttpResponse.json({
          counts: {
            total: 1,
            active: 1,
            completed: 1,
            processing: 0,
            failed: 0,
            stored_chunks: 2,
            stored_embeddings: 2,
          },
          items: [sampleDoc],
        }),
      ),
      mock.get(base + "/api/v1/admin/documents/doc-1", () =>
        HttpResponse.json({
          status: "success",
          document: { ...sampleDoc, extracted_text_preview: "Prosedur evakuasi..." },
          chunks: [
            {
              id: "ch-1",
              document_id: "doc-1",
              chunk_index: 0,
              page_number: 1,
              char_start: 0,
              char_end: 80,
              char_count: 80,
              word_count: 12,
              content: "Prosedur evakuasi warga lereng selatan menuju barak pengungsian.",
              bboxes: [{ page: 1, x0: 0.1, y0: 0.2, x1: 0.9, y1: 0.28 }],
              embedding_dim: 384,
              embedding_model: "lava-multilingual-hash-384",
              storage_status: "stored",
              created_at: "2026-12-12T03:00:01",
            },
          ],
          jobs: [],
        }),
      ),
      mock.put(base + "/api/v1/admin/documents/doc-1/toggle", () =>
        HttpResponse.json({
          status: "success",
          item: { ...sampleDoc, is_active: false },
        }),
      ),
      mock.post(base + "/api/v1/admin/documents/upload", () =>
        HttpResponse.json(
          {
            detail: {
              code: "scanned_document",
              message: "Dokumen hasil scan belum didukung oleh fitur ini.",
            },
          },
          { status: 422 },
        ),
      ),
    );

    const docs = await api.documents();
    expect(docs.counts.stored_chunks).toBe(2);
    expect(docs.items[0].upload_source).toBe("whatsapp");

    const detail = await api.documentDetail("doc-1");
    expect(detail.chunks[0].bboxes[0].x0).toBeCloseTo(0.1);
    expect(detail.chunks[0].storage_status).toBe("stored");

    const toggled = await api.toggleDocument("doc-1", false);
    expect(toggled.item.is_active).toBe(false);

    await expect(
      api.uploadDocument(new File(["dummy"], "scan.pdf", { type: "application/pdf" })),
    ).rejects.toThrow("Dokumen hasil scan belum didukung oleh fitur ini.");
  });

  it("parses WhatsApp admin one-time verification inspect and completion responses", async () => {
    server.use(
      mock.get(base + "/api/v1/auth/whatsapp-verify/tok-1234567890123456", () =>
        HttpResponse.json({
          status: "success",
          valid: true,
          email: "admin@lava.pvmbg.go.id",
          phone_masked: "62812****890",
          expires_at: "2026-12-12T03:30:00",
        }),
      ),
      mock.post(base + "/api/v1/auth/whatsapp-verify", () =>
        HttpResponse.json({
          status: "success",
          ok: true,
          session_id: "wa-sess-1",
          admin_name: "Admin PVMBG",
          admin_email: "admin@lava.pvmbg.go.id",
          phone_masked: "62812****890",
          expires_at: "2026-12-12T11:30:00",
        }),
      ),
    );

    const info = await api.inspectWaVerify("tok-1234567890123456");
    expect(info.valid).toBe(true);
    expect(info.email).toBe("admin@lava.pvmbg.go.id");

    const done = await api.completeWaVerify({
      token: "tok-1234567890123456",
      password: "PasswordKuat123!",
    });
    expect(done.ok).toBe(true);
    expect(done.session_id).toBe("wa-sess-1");
  });
});
