import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  ShieldAlert,
} from "lucide-react";
import { api } from "../../api/client";
import type { WaVerifyComplete, WaVerifyInspect } from "../../api/contracts";
import { Button, ErrorState } from "../../components/ui";
import { AuthLayout } from "../../layouts/AuthLayout";

export default function WhatsAppVerify() {
  const [params] = useSearchParams();
  const token = (params.get("token") || "").trim();

  const [inspecting, setInspecting] = useState(true);
  const [tokenInfo, setTokenInfo] = useState<WaVerifyInspect | null>(null);
  const [inspectError, setInspectError] = useState<string | null>(null);

  const [password, setPassword] = useState("");
  const [visible, setVisible] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>();
  const [completed, setCompleted] = useState<WaVerifyComplete | null>(null);

  useEffect(() => {
    if (!token) {
      setInspecting(false);
      setInspectError("Tautan verifikasi tidak lengkap atau token hilang.");
      return;
    }
    const controller = new AbortController();
    setInspecting(true);
    setInspectError(null);

    api
      .inspectWaVerify(token, controller.signal)
      .then((info) => setTokenInfo(info))
      .catch((err) => {
        if (!controller.signal.aborted) {
          setInspectError(
            err instanceof Error
              ? err.message
              : "Tautan autentikasi tidak valid atau sudah kedaluwarsa.",
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setInspecting(false);
      });

    return () => controller.abort();
  }, [token]);

  return (
    <AuthLayout>
      <div className="auth-form-card">
        <div className="page-icon">
          {completed ? (
            <CheckCircle2 size={21} />
          ) : inspectError ? (
            <ShieldAlert size={21} />
          ) : (
            <LockKeyhole size={21} />
          )}
        </div>
        <h1>Verifikasi Admin WhatsApp</h1>

        {inspecting ? (
          <p style={{ display: "inline-flex", alignItems: "center", gap: "0.5rem" }}>
            <LoaderCircle size={16} className="spin" /> Memeriksa tautan autentikasi...
          </p>
        ) : completed ? (
          <div style={{ display: "grid", gap: "0.85rem" }}>
            <p>
              Sesi admin WhatsApp untuk <strong>{completed.admin_name}</strong> (
              {completed.admin_email}) pada nomor{" "}
              <strong>{completed.phone_masked}</strong> berhasil diaktifkan.
            </p>
            <p style={{ fontSize: "0.86rem", color: "#475569" }}>
              Anda sekarang dapat kembali ke WhatsApp untuk langsung mengunggah
              dokumen PDF/DOCX/TXT/MD ke Knowledge Base LAVA, atau membuka
              dashboard admin.
            </p>
            <Link className="button button-primary" to="/knowledge-base">
              Buka Knowledge Base
            </Link>
          </div>
        ) : inspectError || !tokenInfo ? (
          <div style={{ display: "grid", gap: "0.85rem" }}>
            <p style={{ color: "#991b1b" }}>
              {inspectError || "Tautan autentikasi tidak valid."}
            </p>
            <p style={{ fontSize: "0.86rem", color: "#475569" }}>
              Kirim ulang perintah <code>/login</code> di WhatsApp untuk
              mendapatkan tautan verifikasi baru.
            </p>
            <Link className="button button-secondary" to="/login">
              Kembali ke Login Dashboard
            </Link>
          </div>
        ) : (
          <>
            <p>
              Masukkan kata sandi akun admin{" "}
              <strong>{tokenInfo.email}</strong> untuk mengaktifkan sesi
              WhatsApp pada nomor <strong>{tokenInfo.phone_masked}</strong>.
              Tautan ini hanya berlaku sekali pakai.
            </p>
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!password.trim()) return;
                setSubmitting(true);
                setSubmitError(undefined);
                try {
                  const res = await api.completeWaVerify({ token, password });
                  setCompleted(res);
                  setPassword("");
                } catch (err) {
                  setSubmitError(err);
                } finally {
                  setSubmitting(false);
                }
              }}
            >
              <div className="field">
                <label htmlFor="wa-verify-password">Kata sandi admin</label>
                <div className="password-field">
                  <input
                    id="wa-verify-password"
                    type={visible ? "text" : "password"}
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    required
                  />
                  <Button
                    variant="icon"
                    aria-label={
                      visible ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"
                    }
                    onClick={() => setVisible((v) => !v)}
                  >
                    {visible ? <EyeOff size={18} /> : <Eye size={18} />}
                  </Button>
                </div>
              </div>
              {Boolean(submitError) && <ErrorState error={submitError} />}
              <Button
                type="submit"
                variant="primary"
                disabled={submitting || !password.trim()}
              >
                {submitting ? (
                  <>
                    Memverifikasi <LoaderCircle size={16} className="spin" />
                  </>
                ) : (
                  "Verifikasi & Aktifkan Sesi WhatsApp"
                )}
              </Button>
            </form>
          </>
        )}
      </div>
    </AuthLayout>
  );
}
