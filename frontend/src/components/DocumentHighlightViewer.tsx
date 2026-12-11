import { useEffect, useMemo, useRef, useState } from "react";
import * as pdfjsLib from "pdfjs-dist";
import type { PDFDocumentProxy } from "pdfjs-dist";
import {
  ChevronLeft,
  ChevronRight,
  Database,
  Eye,
  EyeOff,
  FileText,
  LoaderCircle,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { api } from "../api/client";
import type { RagChunk, RagDocument } from "../api/contracts";
import { number } from "../api/presentation";
import { Badge, Button } from "./ui";

// Bundle worker locally via Vite (zero external CDN requests, strict CSP compliant)
pdfjsLib.GlobalWorkerOptions.workerSrc = new URL(
  "pdfjs-dist/build/pdf.worker.min.mjs",
  import.meta.url,
).toString();

type OverlayBox = {
  chunk: RagChunk;
  boxIndex: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
};

type Props = {
  document: RagDocument;
  chunks: RagChunk[];
  selectedChunkId: string | null;
  onSelectChunk: (chunkId: string) => void;
};

export function DocumentHighlightViewer({
  document: doc,
  chunks,
  selectedChunkId,
  onSelectChunk,
}: Props) {
  const isPdf = doc.file_type.toLowerCase() === "pdf" && doc.has_stored_file;
  const totalPages = Math.max(1, doc.total_pages || 1);

  const [page, setPage] = useState(1);
  const [zoom, setZoom] = useState(1.1);
  const [showBoxes, setShowBoxes] = useState(true);
  const [pdfDoc, setPdfDoc] = useState<PDFDocumentProxy | null>(null);
  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [canvasSize, setCanvasSize] = useState({ width: 595, height: 842 });
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const storedChunks = useMemo(
    () => chunks.filter((c) => c.storage_status === "stored"),
    [chunks],
  );

  // Sync viewer page when admin selects a chunk from another page
  useEffect(() => {
    if (!selectedChunkId) return;
    const found = storedChunks.find((c) => c.id === selectedChunkId);
    if (found && found.page_number !== page) {
      setPage(Math.min(totalPages, Math.max(1, found.page_number)));
    }
  }, [selectedChunkId, storedChunks, totalPages]);

  // Reset page when document changes
  useEffect(() => {
    setPage(1);
    setZoom(1.1);
    setPdfError(null);
  }, [doc.id]);

  // Load authenticated PDF binary into pdf.js
  useEffect(() => {
    if (!isPdf) {
      setPdfDoc(null);
      return;
    }
    const controller = new AbortController();
    let loadingTask: ReturnType<typeof pdfjsLib.getDocument> | null = null;
    setPdfLoading(true);
    setPdfError(null);

    api
      .documentFileArrayBuffer(doc.id, controller.signal)
      .then(async (buffer) => {
        loadingTask = pdfjsLib.getDocument({ data: new Uint8Array(buffer) });
        const loaded = await loadingTask.promise;
        setPdfDoc(loaded);
      })
      .catch((err) => {
        if (!controller.signal.aborted) {
          setPdfError(
            err instanceof Error
              ? err.message
              : "Preview PDF belum dapat dimuat.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setPdfLoading(false);
      });

    return () => {
      controller.abort();
      if (loadingTask) {
        void loadingTask.destroy();
      }
    };
  }, [doc.id, isPdf]);

  // Render active PDF page onto canvas whenever pdfDoc, page, or zoom changes
  useEffect(() => {
    if (!pdfDoc || !canvasRef.current) return;
    let cancelled = false;
    let renderTask: ReturnType<
      Awaited<ReturnType<PDFDocumentProxy["getPage"]>>["render"]
    > | null = null;

    pdfDoc
      .getPage(Math.min(pdfDoc.numPages, Math.max(1, page)))
      .then((pdfPage) => {
        if (cancelled || !canvasRef.current) return;
        const viewport = pdfPage.getViewport({ scale: zoom });
        const canvas = canvasRef.current;
        const ctx = canvas.getContext("2d");
        if (!ctx) return;

        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.floor(viewport.width * dpr);
        canvas.height = Math.floor(viewport.height * dpr);
        canvas.style.width = `${viewport.width}px`;
        canvas.style.height = `${viewport.height}px`;
        setCanvasSize({ width: viewport.width, height: viewport.height });

        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        renderTask = pdfPage.render({
          canvasContext: ctx,
          viewport,
          canvas,
        });
        return renderTask.promise;
      })
      .catch(() => {
        // Ignore cancellation errors during rapid zoom/page switching
      });

    return () => {
      cancelled = true;
      if (renderTask) {
        try {
          renderTask.cancel();
        } catch {
          // ignore
        }
      }
    };
  }, [pdfDoc, page, zoom]);

  // Collect exact normalized red boxes belonging to stored chunks on the current page
  const pageBoxes = useMemo<OverlayBox[]>(() => {
    const boxes: OverlayBox[] = [];
    for (const chunk of storedChunks) {
      for (let i = 0; i < chunk.bboxes.length; i += 1) {
        const b = chunk.bboxes[i];
        if (b.page === page) {
          boxes.push({
            chunk,
            boxIndex: i,
            x0: Math.max(0, Math.min(1, b.x0)),
            y0: Math.max(0, Math.min(1, b.y0)),
            x1: Math.max(0, Math.min(1, b.x1)),
            y1: Math.max(0, Math.min(1, b.y1)),
          });
        }
      }
    }
    return boxes;
  }, [storedChunks, page]);

  const pageChunks = useMemo(
    () =>
      storedChunks.filter(
        (c) =>
          c.page_number === page || c.bboxes.some((b) => b.page === page),
      ),
    [storedChunks, page],
  );

  const selectedChunk = useMemo(
    () => storedChunks.find((c) => c.id === selectedChunkId) ?? pageChunks[0] ?? null,
    [storedChunks, selectedChunkId, pageChunks],
  );

  const pageMeta = doc.page_dimensions.find((p) => p.page === page);

  return (
    <div style={{ display: "grid", gap: "1rem" }}>
      {/* Toolbar: Page navigation + Zoom + Red Highlight Toggle */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.65rem",
          padding: "0.65rem 0.9rem",
          borderRadius: "12px",
          border: "1px solid var(--border-subtle, #e2e8f0)",
          background: "var(--surface-soft, #f8fafc)",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
          <Button
            variant="secondary"
            disabled={page <= 1}
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            aria-label="Halaman sebelumnya"
          >
            <ChevronLeft size={16} />
          </Button>
          <span
            style={{
              fontSize: "0.875rem",
              fontWeight: 600,
              minWidth: "105px",
              textAlign: "center",
            }}
          >
            Hal. {page} / {totalPages}
          </span>
          <Button
            variant="secondary"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            aria-label="Halaman berikutnya"
          >
            <ChevronRight size={16} />
          </Button>
          {pageMeta && (
            <Badge tone={pageMeta.has_text ? "good" : "muted"}>
              {pageMeta.has_text
                ? `${number(pageMeta.char_count)} kar · ${pageChunks.length} chunk DB`
                : "Tanpa teks terekstrak"}
            </Badge>
          )}
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
          <Button
            variant="secondary"
            disabled={zoom <= 0.6}
            onClick={() => setZoom((z) => Math.max(0.6, +(z - 0.15).toFixed(2)))}
            aria-label="Perkecil"
          >
            <ZoomOut size={15} />
          </Button>
          <span style={{ fontSize: "0.82rem", minWidth: "46px", textAlign: "center" }}>
            {Math.round(zoom * 100)}%
          </span>
          <Button
            variant="secondary"
            disabled={zoom >= 2.2}
            onClick={() => setZoom((z) => Math.min(2.2, +(z + 0.15).toFixed(2)))}
            aria-label="Perbesar"
          >
            <ZoomIn size={15} />
          </Button>
          <Button
            variant={showBoxes ? "primary" : "secondary"}
            onClick={() => setShowBoxes((v) => !v)}
          >
            {showBoxes ? <Eye size={15} /> : <EyeOff size={15} />}
            {showBoxes ? "Garis merah aktif" : "Tampilkan garis merah"}
          </Button>
        </div>
      </div>

      {/* Legend banner */}
      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          alignItems: "center",
          justifyContent: "space-between",
          gap: "0.5rem",
          fontSize: "0.82rem",
          color: "var(--text-muted, #475569)",
        }}
      >
        <span style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
          <span
            aria-hidden="true"
            style={{
              display: "inline-block",
              width: "16px",
              height: "12px",
              border: "2px solid #dc2626",
              background: "rgba(220, 38, 38, 0.12)",
              borderRadius: "2px",
            }}
          />
          Kotak bergaris merah menandai teks yang{" "}
          <strong>benar-benar terekstrak, di-embedding, dan tersimpan di database</strong>.
          Gambar/area non-teks tidak ditandai. Klik kotak merah untuk melihat detail chunk.
        </span>
        <span>
          Total masuk DB: <strong>{number(doc.stored_chunks)} chunk</strong> ·{" "}
          <strong>{number(doc.total_words)} kata</strong> ·{" "}
          <strong>{number(doc.total_characters)} karakter</strong>
        </span>
      </div>

      {/* Side-by-side Document Preview Canvas + Active Chunk Inspector */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "minmax(0, 1.45fr) minmax(270px, 1fr)",
          gap: "1rem",
          alignItems: "start",
        }}
      >
        {/* Document Canvas Viewport */}
        <div
          style={{
            border: "1px solid var(--border-subtle, #cbd5e1)",
            borderRadius: "14px",
            background: "#e2e8f0",
            padding: "1rem",
            overflow: "auto",
            maxHeight: "640px",
            display: "flex",
            justifyContent: "center",
          }}
        >
          {isPdf ? (
            pdfLoading ? (
              <div
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: "0.5rem",
                  padding: "3rem",
                  color: "#334155",
                }}
              >
                <LoaderCircle size={18} className="spin" /> Memuat preview PDF asli...
              </div>
            ) : pdfError ? (
              <div style={{ padding: "2rem", color: "#991b1b" }}>{pdfError}</div>
            ) : (
              <div
                style={{
                  position: "relative",
                  width: `${canvasSize.width}px`,
                  height: `${canvasSize.height}px`,
                  background: "#ffffff",
                  boxShadow: "0 10px 30px rgba(15, 23, 42, 0.16)",
                  flexShrink: 0,
                }}
              >
                <canvas
                  ref={canvasRef}
                  style={{ display: "block", width: "100%", height: "100%" }}
                />
                {showBoxes && (
                  <div
                    aria-label="Penanda teks tersimpan di database"
                    style={{
                      position: "absolute",
                      inset: 0,
                      pointerEvents: "none",
                    }}
                  >
                    {pageBoxes.map((item) => {
                      const active = selectedChunk?.id === item.chunk.id;
                      return (
                        <button
                          key={`${item.chunk.id}-${item.boxIndex}`}
                          type="button"
                          onClick={() => onSelectChunk(item.chunk.id)}
                          title={`Chunk #${item.chunk.chunk_index + 1} (Hal. ${item.chunk.page_number}) — ${item.chunk.char_count} karakter tersimpan di DB`}
                          style={{
                            position: "absolute",
                            left: `${item.x0 * 100}%`,
                            top: `${item.y0 * 100}%`,
                            width: `${Math.max(0.5, (item.x1 - item.x0) * 100)}%`,
                            height: `${Math.max(0.8, (item.y1 - item.y0) * 100)}%`,
                            border: active
                              ? "2.5px solid #b91c1c"
                              : "1.75px solid #dc2626",
                            background: active
                              ? "rgba(220, 38, 38, 0.22)"
                              : "rgba(220, 38, 38, 0.08)",
                            borderRadius: "2px",
                            cursor: "pointer",
                            pointerEvents: "auto",
                            padding: 0,
                            transition: "background 120ms ease, border-color 120ms ease",
                          }}
                        />
                      );
                    })}
                  </div>
                )}
              </div>
            )
          ) : (
            /* Paginated sheet preview for DOCX / TXT / MD with red boxes framing every stored DB chunk */
            <div
              style={{
                width: `${Math.round(560 * zoom)}px`,
                minHeight: `${Math.round(700 * zoom)}px`,
                background: "#ffffff",
                padding: `${Math.round(28 * zoom)}px`,
                boxShadow: "0 10px 30px rgba(15, 23, 42, 0.14)",
                display: "grid",
                gap: "0.75rem",
                alignContent: "start",
              }}
            >
              <div
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  alignItems: "center",
                  borderBottom: "1px solid #e2e8f0",
                  paddingBottom: "0.45rem",
                  fontSize: "0.78rem",
                  color: "#64748b",
                }}
              >
                <span style={{ display: "inline-flex", alignItems: "center", gap: "0.35rem" }}>
                  <FileText size={14} /> {doc.original_filename}
                </span>
                <span>Halaman {page}</span>
              </div>
              {pageChunks.length === 0 ? (
                <p style={{ color: "#64748b", fontSize: "0.88rem" }}>
                  Tidak ada chunk tersimpan pada halaman ini.
                </p>
              ) : (
                pageChunks.map((chunk) => {
                  const active = selectedChunk?.id === chunk.id;
                  return (
                    <button
                      key={chunk.id}
                      type="button"
                      onClick={() => onSelectChunk(chunk.id)}
                      style={{
                        textAlign: "left",
                        whiteSpace: "pre-wrap",
                        fontFamily: "inherit",
                        fontSize: `${(0.86 * zoom).toFixed(2)}rem`,
                        lineHeight: 1.55,
                        color: "#0f172a",
                        padding: "0.65rem 0.8rem",
                        borderRadius: "6px",
                        cursor: "pointer",
                        border: showBoxes
                          ? active
                            ? "2.5px solid #b91c1c"
                            : "1.75px solid #dc2626"
                          : "1px solid #e2e8f0",
                        borderLeft: showBoxes ? "4px solid #dc2626" : undefined,
                        background:
                          showBoxes && active
                            ? "rgba(220, 38, 38, 0.1)"
                            : showBoxes
                              ? "rgba(220, 38, 38, 0.03)"
                              : "#ffffff",
                      }}
                    >
                      {chunk.content}
                    </button>
                  );
                })
              )}
            </div>
          )}
        </div>

        {/* Selected Chunk Details Panel */}
        <div
          style={{
            border: "1px solid var(--border-subtle, #e2e8f0)",
            borderRadius: "14px",
            padding: "1rem",
            background: "var(--surface-card, #ffffff)",
            display: "grid",
            gap: "0.75rem",
          }}
        >
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.5rem" }}>
            <strong style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem", fontSize: "0.95rem" }}>
              <Database size={16} /> Detail Chunk Tersimpan
            </strong>
            {selectedChunk && (
              <Badge tone="good">
                {selectedChunk.storage_status === "stored" ? "Tersimpan di DB" : selectedChunk.storage_status}
              </Badge>
            )}
          </div>

          {selectedChunk ? (
            <>
              <div
                style={{
                  display: "grid",
                  gridTemplateColumns: "1fr 1fr",
                  gap: "0.5rem",
                  fontSize: "0.82rem",
                  padding: "0.65rem",
                  borderRadius: "10px",
                  background: "var(--surface-soft, #f8fafc)",
                }}
              >
                <div>
                  <span style={{ color: "#64748b", display: "block" }}>Chunk</span>
                  <strong>#{selectedChunk.chunk_index + 1}</strong>
                </div>
                <div>
                  <span style={{ color: "#64748b", display: "block" }}>Halaman</span>
                  <strong>Halaman {selectedChunk.page_number}</strong>
                </div>
                <div>
                  <span style={{ color: "#64748b", display: "block" }}>Jumlah Karakter</span>
                  <strong>{number(selectedChunk.char_count)} kar</strong>
                </div>
                <div>
                  <span style={{ color: "#64748b", display: "block" }}>Jumlah Kata</span>
                  <strong>{number(selectedChunk.word_count)} kata</strong>
                </div>
                <div style={{ gridColumn: "1 / -1" }}>
                  <span style={{ color: "#64748b", display: "block" }}>ID Chunk</span>
                  <code style={{ fontSize: "0.74rem", wordBreak: "break-all" }}>
                    {selectedChunk.id}
                  </code>
                </div>
                <div style={{ gridColumn: "1 / -1" }}>
                  <span style={{ color: "#64748b", display: "block" }}>Embedding</span>
                  <span>
                    {selectedChunk.embedding_dim} dimensi ({selectedChunk.embedding_model || "-"})
                  </span>
                </div>
              </div>

              <div>
                <span style={{ fontSize: "0.78rem", color: "#64748b", display: "block", marginBottom: "0.35rem" }}>
                  Isi Teks Tersimpan (offset {selectedChunk.char_start}–{selectedChunk.char_end}):
                </span>
                <div
                  style={{
                    maxHeight: "260px",
                    overflow: "auto",
                    padding: "0.75rem",
                    borderRadius: "10px",
                    border: "1px solid #fecaca",
                    background: "#fff5f5",
                    fontSize: "0.84rem",
                    lineHeight: 1.55,
                    whiteSpace: "pre-wrap",
                    color: "#0f172a",
                  }}
                >
                  {selectedChunk.content}
                </div>
              </div>

              {pageChunks.length > 1 && (
                <div>
                  <span style={{ fontSize: "0.78rem", color: "#64748b", display: "block", marginBottom: "0.35rem" }}>
                    Chunk lain pada halaman {page}:
                  </span>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
                    {pageChunks.map((c) => (
                      <Button
                        key={c.id}
                        variant={selectedChunk.id === c.id ? "primary" : "secondary"}
                        onClick={() => onSelectChunk(c.id)}
                      >
                        #{c.chunk_index + 1} ({c.char_count} kar)
                      </Button>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : (
            <p style={{ color: "#64748b", fontSize: "0.85rem" }}>
              Pilih kotak bergaris merah pada preview dokumen untuk melihat detail chunk yang tersimpan di database.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
