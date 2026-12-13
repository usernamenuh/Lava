import { useState } from "react";
import { Navigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import {
  ArrowRight,
  Eye,
  EyeOff,
  LoaderCircle,
  LockKeyhole,
  MessageCircle,
} from "lucide-react";
import { useAuth } from "./session";
import { Button, ErrorState } from "../../components/ui";
import { AuthLayout } from "../../layouts/AuthLayout";

const credentialsSchema = z.object({
  email: z.email("Masukkan alamat email yang valid."),
  password: z.string().min(1, "Masukkan kata sandi."),
});

export default function Login() {
  const { admin, signIn, reason } = useAuth();
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState<unknown>();
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<z.infer<typeof credentialsSchema>>({
    resolver: zodResolver(credentialsSchema),
  });
  if (admin) return <Navigate to="/dashboard" replace />;
  return (
    <AuthLayout>
      <div className="auth-form-card">
        <div className="page-icon">
          <LockKeyhole size={21} />
        </div>
        <h1 id="login-title">Masuk ke LAVA</h1>
        <p>
          Masuk dengan akun admin untuk memantau informasi MAGMA dan layanan
          WhatsApp.
        </p>
        {reason === "unauthorized" && (
          <div role="status" className="notice">
            Sesi berakhir. Silakan masuk kembali.
          </div>
        )}
        <form
          noValidate
          onSubmit={handleSubmit(async (credentials) => {
            setError(undefined);
            try {
              await signIn(credentials);
            } catch (failure) {
              setError(failure);
            }
          })}
        >
          <div className="field">
            <label htmlFor="email">Email admin</label>
            <input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="nama@organisasi.id"
              aria-invalid={Boolean(errors.email)}
              aria-describedby={errors.email ? "email-error" : undefined}
              {...register("email")}
            />
            {errors.email && (
              <span id="email-error" className="field-error">
                {errors.email.message}
              </span>
            )}
          </div>
          <div className="field">
            <label htmlFor="password">Kata sandi</label>
            <div className="password-field">
              <input
                id="password"
                type={visible ? "text" : "password"}
                autoComplete="current-password"
                aria-invalid={Boolean(errors.password)}
                aria-describedby={
                  errors.password ? "password-error" : undefined
                }
                {...register("password")}
              />
              <Button
                variant="icon"
                aria-label={
                  visible ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"
                }
                aria-pressed={visible}
                onClick={() => setVisible(!visible)}
              >
                {visible ? <EyeOff size={18} /> : <Eye size={18} />}
              </Button>
            </div>
            {errors.password && (
              <span id="password-error" className="field-error">
                {errors.password.message}
              </span>
            )}
          </div>
          {Boolean(error) && <ErrorState error={error} />}
          <Button type="submit" variant="primary" disabled={isSubmitting}>
            {isSubmitting ? (
              <>
                Memeriksa akun <LoaderCircle size={17} className="spin" />
              </>
            ) : (
              <>
                Masuk ke workspace <ArrowRight size={17} />
              </>
            )}
          </Button>
        </form>
        <a
          className="button auth-whatsapp-link"
          href="https://wa.me/6281235038988?text=%2Fhelp"
          target="_blank"
          rel="noopener noreferrer"
        >
          <MessageCircle size={18} aria-hidden="true" />
          Coba chatbot WhatsApp
        </a>
      </div>
    </AuthLayout>
  );
}
