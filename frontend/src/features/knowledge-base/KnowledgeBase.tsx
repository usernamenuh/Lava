import { useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import {
  AlertCircle,
  BookOpenText,
  CheckCircle2,
  Database,
  Eye,
  FileCheck2,
  FileWarning,
  Layers,
  LoaderCircle,
  Power,
  RefreshCw,
  Search,
  Trash2,
  Upload,
} from "lucide-react";
import { api } from "../../api/client";
import type { RagDocument } from "../../api/contracts";
import { number } from "../../api/presentation";
import { queries } from "../../api/queries";
import { DataTable } from "../../components/DataTable";
import { DocumentHighlightViewer } from "../../components/DocumentHighlightViewer";
import {
  Badge,
  Button,
  DetailList,
  EmptyState,
  MetricCard,
  PageHeader,
  Panel,
  QueryBoundary,
  Refresh,
  Timestamp,
  type Tone,
} from "../../components/ui";

function statusTone(status: RagDocument["processing_status"]): Tone {
  switch (status) {
    case "Completed":
      return "good";
    case "Failed":
      return "bad";
    case "Processing":
    case "Validating":
      return "warn";
    default:
      return "neutral";
  }
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export default function KnowledgeBase() {
  const queryClient = useQueryClient();
  const docsQuery = useQuery(queries.documents);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [titleInput, setTitleInput] = useState("");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);
  const [selectedChunkId, setSelectedChunkId] = useState<string | null>(null);
  const [detailTab, setDetailTab] = useState<"preview" | "text" | "chunks">("preview");
  const [feedback, setFeedback] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const detailQuery = useQuery({
    queryKey: ["lava", "document-detail", selectedDocId],
    queryFn: ({ signal }) => api.documentDetail(selectedDocId!, signal),
    enabled: Boolean(selectedDocId),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["lava", "documents"] });
    if (selectedDocId) {
      void queryClient.invalidateQueries({
        queryKey: ["lava", "document-detail", selectedDocId],
      });
    }
  };

  const uploadMutation = useMutation({
    mutationFn: () => {
      if (!selectedFile) throw new Error("Pilih dokumen terlebih dahulu.");
      return api.uploadDocument(selectedFile, titleInput);
    },
    onSuccess: (res) => {
      setFeedback({ kind: "ok", text: res.message });
      setSelectedFile(null);
      setTitleInput("");
      if (fileInputRef.current) fileInputRef.current.value = "";
      setSelectedDocId(res.item.id);
      setDetailTab("preview");
      invalidateAll();
    },
    onError: (err) => {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Dokumen gagal diproses.",
      });
      invalidateAll();
    },
  });

  const reprocessMutation = useMutation({
    mutationFn: (id: string) => api.reprocessDocument(id),
    onSuccess: (res) => {
      setFeedback({ kind: "ok", text: `Pemrosesan ulang selesai: ${res.message}` });
      invalidateAll();
    },
    onError: (err) => {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Pemrosesan ulang gagal.",
      });
      invalidateAll();
    },
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, is_active }: { id: string; is_active: boolean }) =>
      api.toggleDocument(id, is_active),
    onSuccess: (res) => {
      setFeedback({
        kind: "ok",
        text: res.item.is_active
          ? `Dokumen "${res.item.original_filename}" diaktifkan sebagai sumber pengetahuan.`
          : `Dokumen "${res.item.original_filename}" dinonaktifkan dari sumber pengetahuan.`,
      });
      invalidateAll();
    },
    onError: (err) => {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Gagal mengubah status dokumen.",
      });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => api.deleteDocument(id),
    onSuccess: (res) => {
      setFeedback({
        kind: "ok",
        text: "Dokumen beserta seluruh chunk dan embedding terkait berhasil dihapus.",
      });
      if (selectedDocId === res.deleted_id) {
        setSelectedDocId(null);
        setSelectedChunkId(null);
      }
      setConfirmDeleteId(null);
      invalidateAll();
    },
    onError: (err) => {
      setFeedback({
        kind: "err",
        text: err instanceof Error ? err.message : "Gagal menghapus dokumen.",
      });
    },
  });

  const counts = docsQuery.data?.counts ?? {
    total: 0,
    active: 0,
    completed: 0,
    processing: 0,
    failed: 0,
    stored_chunks: 0,
    stored_embeddings: 0,
  };

  const filteredItems = useMemo(() => {
    const items = docsQuery.data?.items ?? [];
    const q = search.trim().toLowerCase();
    return items.filter((d) => {
      if (statusFilter && d.processing_status !== statusFilter) return false;
      if (sourceFilter && d.upload_source !== sourceFilter) return false;
      if (!q) return true;
      return (
        d.original_filename.toLowerCase().includes(q) ||
        d.title.toLowerCase().includes(q) ||
        d.uploaded_by.toLowerCase().includes(q) ||
        (d.error_detail || "").toLowerCase().includes(q)
      );
    });
  }, [docsQuery.data?.items, search, statusFilter, sourceFilter]);

  const columns: ColumnDef<RagDocument>[] = [
    {
      header: "Dokumen",
      accessorKey: "original_filename",
      cell: ({ row }) => {
        const d = row.original;
        return (
          <div style={{ display: "grid", gap: "0.2rem" }}>
            <strong style={{ fontSize: "0.9rem" }}>{d.title}</strong>
            <span style={{ fontSize: "0.78rem", color: "#64748b" }}>
              {d.original_filename} · {d.file_type.toUpperCase()} · {formatBytes(d.file_size_bytes)}
            </span>
            {d.processing_status === "Failed" && d.error_detail && (
              <span style={{ fontSize: "0.78rem", color: "#b91c1c" }}>
                {d.error_detail}
              </span>
            )}
          </div>
        );
      },
    },
    {
      header: "Sumber",
      accessorKey: "upload_source",
      cell: ({ row }) => {
        const d = row.original;
        return (
          <div style={{ display: "grid", gap: "0.2rem" }}>
            <Badge tone={d.upload_source === "whatsapp" ? "good" : "neutral"}>
              {d.upload_source === "whatsapp" ? "WhatsApp" : "Web"}
            </Badge>
            <span style={{ fontSize: "0.75rem", color: "#64748b" }}>
              {d.uploaded_by}
            </span>
          </div>
        );
      },
    },
    {
      header: "Status",
      accessorKey: "processing_status",
      cell: ({ row }) => {
        const d = row.original;
        return (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
            <Badge tone={statusTone(d.processing_status)}>{d.processing_status}</Badge>
            {d.processing_status === "Completed" && (
              <Badge tone={d.is_active ? "good" : "muted"}>
                {d.is_active ? "Aktif" : "Nonaktif"}
              </Badge>
            )}
          </div>
        );
      },
    },
    {
      header: "Ekstraksi & DB",
      accessorKey: "stored_chunks",
      cell: ({ row }) => {
        const d = row.original;
        return (
          <div style={{ fontSize: "0.82rem", display: "grid", gap: "0.15rem" }}>
            <span>
              <strong>{number(d.stored_chunks)}/{number(d.total_chunks)}</strong> chunk ·{" "}
              <strong>{number(d.stored_embeddings)}</strong> emb
            </span>
            <span style={{ color: "#64748b" }}>
              {number(d.pages_with_text)}/{number(d.total_pages)} hal ·{" "}
              {number(d.total_words)} kata · {number(d.total_characters)} kar
            </span>
          </div>
        );
      },
    },
    {
      header: "Diunggah",
      accessorKey: "uploaded_at",
      cell: ({ row }) => <Timestamp value={row.original.uploaded_at} />,
    },
    {
      header: "Aksi",
      id: "actions",
      cell: ({ row }) => {
        const d = row.original;
        return (
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.35rem" }}>
            <Button
              variant={selectedDocId === d.id ? "primary" : "secondary"}
              onClick={() => {
                setSelectedDocId(d.id);
                setSelectedChunkId(null);
                setDetailTab("preview");
              }}
            >
              <Eye size={14} /> Preview
            </Button>
            {d.processing_status === "Completed" && (
              <Button
                variant="secondary"
                disabled={toggleMutation.isPending}
                onClick={() =>
                  toggleMutation.mutate({ id: d.id, is_active: !d.is_active })
                }
                title={d.is_active ? "Nonaktifkan dari Knowledge Base" : "Aktifkan ke Knowledge Base"}
              >
                <Power size={14} /> {d.is_active ? "Nonaktifkan" : "Aktifkan"}
              </Button>
            )}
            {d.has_stored_file && (
              <Button
                variant="secondary"
                disabled={reprocessMutation.isPending}
                onClick={() => reprocessMutation.mutate(d.id)}
                title="Proses ulang ekstraksi, chunk, dan embedding"
              >
                <RefreshCw size={14} />
              </Button>
            )}
            <Button
              variant="ghost"
              disabled={deleteMutation.isPending}
              onClick={() => setConfirmDeleteId(d.id)}
              aria-label={`Hapus ${d.original_filename}`}
            >
              <Trash2 size={14} />
            </Button>
          </div>
        );
      },
    },
  ];

  const activeDetail = detailQuery.data;

  return (
    <div className="page-stack">
      <PageHeader
        icon={<BookOpenText size={20} />}
        title="Knowledge Base (RAG)"
        description="Kelola dokumen sumber pengetahuan tambahan chatbot LAVA dari unggahan Web maupun WhatsApp Admin, lengkap dengan validasi isi dan verifikasi garis merah teks tersimpan di database."
      >
        <Refresh
          fetching={docsQuery.isFetching}
          onClick={() => void docsQuery.refetch()}
        />
      </PageHeader>

      {/* Top KPI Strip */}
      <div className="metric-grid">
        <MetricCard
          label="Total Dokumen"
          value={number(counts.total)}
          hint={`${number(counts.completed)} selesai diproses`}
          icon={<FileCheck2 size={18} />}
        />
        <MetricCard
          label="Aktif di Chatbot"
          value={number(counts.active)}
          hint="Digunakan untuk retrieval RAG"
          icon={<CheckCircle2 size={18} />}
          accent="good"
        />
        <MetricCard
          label="Chunk Tersimpan di DB"
          value={number(counts.stored_chunks)}
          hint={`${number(counts.stored_embeddings)} embedding terverifikasi`}
          icon={<Database size={18} />}
          accent="lava"
        />
        <MetricCard
          label="Ditolak / Gagal"
          value={number(counts.failed)}
          hint="Kosong, scan, gambar saja, rusak, atau duplikat"
          icon={<FileWarning size={18} />}
          accent={counts.failed > 0 ? "bad" : "neutral"}
        />
      </div>

      {/* Feedback Banner */}
      {feedback && (
        <div
          role={feedback.kind === "err" ? "alert" : "status"}
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "space-between",
            gap: "0.75rem",
            padding: "0.85rem 1rem",
            borderRadius: "12px",
            border:
              feedback.kind === "err"
                ? "1px solid #fecaca"
                : "1px solid #bbf7d0",
            background: feedback.kind === "err" ? "#fef2f2" : "#f0fdf4",
            color: feedback.kind === "err" ? "#991b1b" : "#166534",
            fontSize: "0.9rem",
          }}
        >
          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}>
            {feedback.kind === "err" ? (
              <AlertCircle size={17} />
            ) : (
              <CheckCircle2 size={17} />
            )}
            {feedback.text}
          </span>
          <Button variant="ghost" onClick={() => setFeedback(null)}>
            Tutup
          </Button>
        </div>
      )}

      {/* Upload Form Panel */}
      <Panel
        title="Unggah Dokumen ke Knowledge Base"
        description="Validasi berbasis isi: dokumen kosong, hasil scan tanpa lapisan teks, dokumen hanya berisi gambar, rusak, terenkripsi, atau duplikat akan ditolak otomatis."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setFeedback(null);
            uploadMutation.mutate();
          }}
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(220px, 1fr))",
            gap: "0.85rem",
            alignItems: "end",
          }}
        >
          <div className="field" style={{ margin: 0 }}>
            <label htmlFor="kb-file">Berkas Dokumen (PDF, DOCX, TXT, MD · maks. 10 MB)</label>
            <input
              ref={fileInputRef}
              id="kb-file"
              type="file"
              accept=".pdf,.docx,.txt,.md"
              onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
            />
          </div>
          <div className="field" style={{ margin: 0 }}>
            <label htmlFor="kb-title">Judul Dokumen (opsional)</label>
            <input
              id="kb-title"
              type="text"
              placeholder="Contoh: Panduan Mitigasi Erupsi PVMBG 2026"
              value={titleInput}
              onChange={(e) => setTitleInput(e.target.value)}
              maxLength={255}
            />
          </div>
          <div style={{ display: "flex", gap: "0.5rem" }}>
            <Button
              type="submit"
              variant="primary"
              disabled={!selectedFile || uploadMutation.isPending}
            >
              {uploadMutation.isPending ? (
                <>
                  <LoaderCircle size={15} className="spin" /> Memvalidasi & Memproses...
                </>
              ) : (
                <>
                  <Upload size={15} /> Unggah & Proses ke DB
                </>
              )}
            </Button>
          </div>
        </form>
      </Panel>

      {/* Documents List Panel */}
      <Panel
        title="Daftar Dokumen Knowledge Base"
        description="Menampilkan seluruh dokumen dari Web Dashboard dan WhatsApp Admin beserta status pemrosesan dan jumlah teks yang masuk ke database."
        action={
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.5rem" }}>
            <div style={{ position: "relative" }}>
              <Search
                size={15}
                style={{
                  position: "absolute",
                  left: "0.7rem",
                  top: "50%",
                  transform: "translateY(-50%)",
                  color: "#94a3b8",
                }}
              />
              <input
                type="search"
                placeholder="Cari dokumen..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ paddingLeft: "2rem", minWidth: "180px" }}
              />
            </div>
            <select
              aria-label="Filter status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">Semua status</option>
              <option value="Completed">Completed</option>
              <option value="Processing">Processing</option>
              <option value="Validating">Validating</option>
              <option value="Pending">Pending</option>
              <option value="Failed">Failed</option>
            </select>
            <select
              aria-label="Filter sumber"
              value={sourceFilter}
              onChange={(e) => setSourceFilter(e.target.value)}
            >
              <option value="">Semua sumber</option>
              <option value="web">Web Dashboard</option>
              <option value="whatsapp">WhatsApp Admin</option>
            </select>
          </div>
        }
      >
        <QueryBoundary query={docsQuery}>
          {() =>
            filteredItems.length === 0 ? (
              <EmptyState
                icon={<BookOpenText size={24} />}
                title="Belum ada dokumen di Knowledge Base"
                description="Unggah dokumen panduan resmi (PDF digital, DOCX, TXT, atau MD) lewat formulir di atas atau kirim langsung dari WhatsApp Admin setelah /login."
              />
            ) : (
              <DataTable
                columns={columns}
                data={filteredItems}
                label="Daftar dokumen Knowledge Base"
              />
            )
          }
        </QueryBoundary>
      </Panel>

      {/* Delete Confirmation Strip */}
      {confirmDeleteId && (
        <Panel
          title="Konfirmasi Penghapusan Dokumen"
          description="Tindakan ini menghapus dokumen fisik, seluruh chunk teks, dan seluruh vektor embedding terkait dari database secara permanen."
        >
          <div style={{ display: "flex", gap: "0.65rem" }}>
            <Button
              variant="primary"
              disabled={deleteMutation.isPending}
              onClick={() => deleteMutation.mutate(confirmDeleteId)}
            >
              <Trash2 size={15} /> Ya, Hapus Permanen
            </Button>
            <Button
              variant="secondary"
              onClick={() => setConfirmDeleteId(null)}
            >
              Batal
            </Button>
          </div>
        </Panel>
      )}

      {/* Selected Document Full Detail & Red Bounding-Box Inspector */}
      {selectedDocId && (
        <Panel
          title={
            activeDetail
              ? `Inspeksi Dokumen: ${activeDetail.document.title}`
              : "Memuat detail dokumen..."
          }
          description={
            activeDetail
              ? `${activeDetail.document.original_filename} · Sumber: ${
                  activeDetail.document.upload_source === "whatsapp"
                    ? "WhatsApp Admin"
                    : "Web Dashboard"
                } · Status: ${activeDetail.document.processing_status}`
              : undefined
          }
          action={
            <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem" }}>
              <Button
                variant={detailTab === "preview" ? "primary" : "secondary"}
                onClick={() => setDetailTab("preview")}
              >
                <Eye size={14} /> Preview & Garis Merah
              </Button>
              <Button
                variant={detailTab === "text" ? "primary" : "secondary"}
                onClick={() => setDetailTab("text")}
              >
                Hasil Ekstraksi Teks
              </Button>
              <Button
                variant={detailTab === "chunks" ? "primary" : "secondary"}
                onClick={() => setDetailTab("chunks")}
              >
                <Layers size={14} /> Detail Chunk ({activeDetail?.chunks.length ?? 0})
              </Button>
              <Button
                variant="ghost"
                onClick={() => {
                  setSelectedDocId(null);
                  setSelectedChunkId(null);
                }}
              >
                Tutup
              </Button>
            </div>
          }
        >
          {detailQuery.isLoading ? (
            <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", padding: "1.5rem" }}>
              <LoaderCircle size={18} className="spin" /> Memuat metadata, chunk, dan koordinat teks...
            </div>
          ) : activeDetail ? (
            <div style={{ display: "grid", gap: "1rem" }}>
              {/* Metadata Summary */}
              <DetailList
                items={[
                  { label: "ID Dokumen", value: activeDetail.document.id },
                  {
                    label: "Status Pemrosesan",
                    value: activeDetail.document.processing_status,
                  },
                  {
                    label: "Halaman Berteks",
                    value: `${number(activeDetail.document.pages_with_text)} / ${number(activeDetail.document.total_pages)} halaman`,
                  },
                  {
                    label: "Kata & Karakter Masuk DB",
                    value: `${number(activeDetail.document.total_words)} kata · ${number(activeDetail.document.total_characters)} karakter`,
                  },
                  {
                    label: "Chunk Tersimpan di DB",
                    value: `${number(activeDetail.document.stored_chunks)} / ${number(activeDetail.document.total_chunks)}`,
                  },
                  {
                    label: "Embedding Tersimpan di DB",
                    value: `${number(activeDetail.document.stored_embeddings)} / ${number(activeDetail.document.total_chunks)} (${activeDetail.document.embedding_model || "-"})`,
                  },
                  {
                    label: "Diunggah Oleh",
                    value: `${activeDetail.document.uploaded_by} (${activeDetail.document.upload_source})`,
                  },
                  {
                    label: "Detail Kegagalan",
                    value: activeDetail.document.error_detail || "Tidak ada",
                  },
                ]}
              />

              {activeDetail.document.processing_status === "Failed" ? (
                <div
                  role="alert"
                  style={{
                    padding: "1rem",
                    borderRadius: "12px",
                    border: "1px solid #fecaca",
                    background: "#fef2f2",
                    color: "#991b1b",
                  }}
                >
                  <strong>Pemrosesan Gagal ({activeDetail.document.validation_code || "error"}):</strong>{" "}
                  {activeDetail.document.error_detail || "Dokumen tidak valid."} Tidak ada chunk atau embedding yang disimpan ke Knowledge Base.
                </div>
              ) : detailTab === "preview" ? (
                <DocumentHighlightViewer
                  document={activeDetail.document}
                  chunks={activeDetail.chunks}
                  selectedChunkId={selectedChunkId}
                  onSelectChunk={setSelectedChunkId}
                />
              ) : detailTab === "text" ? (
                <div
                  style={{
                    maxHeight: "480px",
                    overflow: "auto",
                    padding: "1rem",
                    borderRadius: "12px",
                    border: "1px solid var(--border-subtle, #e2e8f0)",
                    background: "#f8fafc",
                    whiteSpace: "pre-wrap",
                    fontSize: "0.86rem",
                    lineHeight: 1.6,
                  }}
                >
                  {activeDetail.document.extracted_text_preview || "Belum ada teks terekstrak."}
                </div>
              ) : (
                <div style={{ display: "grid", gap: "0.65rem", maxHeight: "520px", overflow: "auto" }}>
                  {activeDetail.chunks.map((ch) => (
                    <div
                      key={ch.id}
                      style={{
                        padding: "0.8rem 0.95rem",
                        borderRadius: "10px",
                        border: "1px solid #fecaca",
                        borderLeft: "4px solid #dc2626",
                        background: "#ffffff",
                        display: "grid",
                        gap: "0.4rem",
                      }}
                    >
                      <div
                        style={{
                          display: "flex",
                          flexWrap: "wrap",
                          justifyContent: "space-between",
                          gap: "0.5rem",
                          fontSize: "0.8rem",
                        }}
                      >
                        <strong>
                          Chunk #{ch.chunk_index + 1} · Halaman {ch.page_number} ·{" "}
                          {number(ch.char_count)} kar · {number(ch.word_count)} kata
                        </strong>
                        <div style={{ display: "flex", gap: "0.35rem", alignItems: "center" }}>
                          <Badge tone="good">{ch.storage_status}</Badge>
                          <Button
                            variant="secondary"
                            onClick={() => {
                              setSelectedChunkId(ch.id);
                              setDetailTab("preview");
                            }}
                          >
                            Lihat garis merah
                          </Button>
                        </div>
                      </div>
                      <p style={{ margin: 0, fontSize: "0.84rem", whiteSpace: "pre-wrap", color: "#1e293b" }}>
                        {ch.content}
                      </p>
                      <span style={{ fontSize: "0.73rem", color: "#64748b" }}>
                        ID: {ch.id} · Bounding box: {ch.bboxes.length} kotak · Embedding: {ch.embedding_dim} dim
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ) : null}
        </Panel>
      )}
    </div>
  );
}
