import { Pause, Play } from "lucide-react";
import type { ReactNode } from "react";
import { Brand, Button } from "../components/ui";
import { useLoginScenes } from "../design-system/motion/useLoginScenes";

export function AuthLayout({ children }: { children: ReactNode }) {
  const {
    disasterCanvas,
    earthquakeCanvas,
    paused,
    animationUnavailable,
    togglePlayback,
  } = useLoginScenes();

  return (
    <main id="main-content">
      <section className="hero auth-screen" aria-labelledby="login-title">
        <div className="wrap auth-layout">
          <div className="auth-content">
            <canvas
              className="earthquake-scene"
              ref={earthquakeCanvas}
              aria-hidden="true"
            />
            <div className="auth-brand">
              <Brand />
              <span className="auth-brand-label">Workspace internal</span>
            </div>
            {children}
          </div>
          <div className="disaster-scene">
            <canvas
              ref={disasterCanvas}
              role="img"
              aria-label="Ilustrasi erupsi gunung api dan gelombang tsunami"
            />
            {!animationUnavailable && (
              <Button
                className="disaster-scene-control"
                onClick={togglePlayback}
              >
                {paused ? (
                  <Play aria-hidden="true" />
                ) : (
                  <Pause aria-hidden="true" />
                )}
                {paused ? "Putar animasi" : "Jeda animasi"}
              </Button>
            )}
          </div>
        </div>
      </section>
    </main>
  );
}
