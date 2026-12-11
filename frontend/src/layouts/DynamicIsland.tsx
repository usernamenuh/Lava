import { useEffect, useState, useSyncExternalStore } from "react";
import {
  ChevronDown,
  CircleAlert,
  Radio,
  RefreshCw,
  Server,
  WifiOff,
} from "lucide-react";
import { onlineManager, useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Link } from "react-router-dom";
import { queries } from "../api/queries";
import { gatewayState, magmaState, timestamp } from "../api/presentation";
import { Badge } from "../components/ui";

const subscribeOnline = (listener: () => void) =>
  onlineManager.subscribe(listener);
const isOnline = () => onlineManager.isOnline();

export function useOnline() {
  return useSyncExternalStore(subscribeOnline, isOnline);
}

export function DynamicIsland() {
  const [expanded, setExpanded] = useState(false);
  const [seen, setSeen] = useState<string | null>();
  const reduceMotion = useReducedMotion();
  const online = useOnline();
  const health = useQuery(queries.health);
  const gateway = useQuery(queries.gateway);
  const overview = useQuery(queries.overview);
  const alerts = useQuery(queries.alerts);
  const recent = alerts.data?.items.find(
    (item) => item.is_simulation === false,
  );
  const recentId = recent?.id ?? null;
  useEffect(() => {
    if (alerts.data)
      setSeen((previous) => (previous === undefined ? recentId : previous));
  }, [alerts.data, recentId]);

  const newAlert = seen !== undefined && recentId !== null && seen !== recentId;
  const whatsApp = gatewayState(gateway.data);
  const magma = magmaState(health.data?.magma_auth, health.isError);
  const apiUp = health.data?.status === "ok";
  const fetching = [health, gateway, overview, alerts].some(
    (query) => query.isFetching,
  );
  const stale = [health, gateway, overview, alerts].some(
    (query) =>
      Boolean(query.data) && (query.isError || query.fetchStatus === "paused"),
  );
  const failure =
    [health, gateway, overview, alerts].some((query) => query.isError) ||
    whatsApp.tone === "bad";
  const lastRead = Math.max(
    health.dataUpdatedAt,
    gateway.dataUpdatedAt,
    overview.dataUpdatedAt,
    alerts.dataUpdatedAt,
  );
  const signal = !online
    ? "Offline"
    : stale
      ? "Data terakhir"
      : failure
        ? "Perlu perhatian"
        : newAlert
          ? "Peringatan baru"
          : fetching
            ? "Memuat"
            : apiUp
              ? "Terpantau"
              : "Menunggu data";

  return (
    <div
      className="island-position"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          setExpanded(false);
          event.currentTarget.querySelector("button")?.focus();
        }
      }}
    >
      <motion.div
        layout={reduceMotion ? false : "size"}
        className={`island ${expanded ? "expanded" : ""}`}
        transition={{ type: "spring", stiffness: 320, damping: 30 }}
      >
        <motion.button
          type="button"
          className="island-toggle"
          aria-expanded={expanded}
          aria-controls={expanded ? "island-details" : undefined}
          whileTap={reduceMotion ? undefined : { scale: 0.985 }}
          transition={{ type: "spring", stiffness: 520, damping: 34 }}
          onClick={() => {
            setExpanded(!expanded);
            if (newAlert) setSeen(recentId);
          }}
        >
          <span className="sr-only">Status layanan</span>
          <span
            className={`island-pulse ${online && apiUp && !failure && !newAlert ? "online" : ""}`}
          >
            {!online ? (
              <WifiOff size={14} />
            ) : newAlert || failure ? (
              <CircleAlert size={14} />
            ) : fetching ? (
              <RefreshCw size={14} className="spin" />
            ) : (
              <Radio size={14} />
            )}
          </span>
          <span className="island-summary">
            <span className="island-service">
              API <b>{apiUp && !health.isError ? "aktif" : "—"}</b>
            </span>
            <i />
            <span className="island-service">
              WhatsApp{" "}
              <b>
                {whatsApp.tone === "good" && !gateway.isError ? "aktif" : "—"}
              </b>
            </span>
            <i />
            <span className="island-time">
              {lastRead ? timestamp(lastRead).split(", ").at(-1) : signal}
            </span>
            <span className="island-compact">{signal}</span>
          </span>
          <ChevronDown className={expanded ? "flipped" : undefined} size={15} />
        </motion.button>
        <AnimatePresence initial={false}>
          {expanded && (
            <motion.div
              id="island-details"
              className="island-details"
              data-lenis-prevent
              initial={reduceMotion ? false : { opacity: 0, y: -4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? undefined : { opacity: 0, y: -4 }}
            >
              <div className="island-detail-title">
                <Server size={16} />
                Status layanan
              </div>
              <dl>
                <div>
                  <dt>FastAPI</dt>
                  <dd>
                    <Badge
                      tone={
                        apiUp && !health.isError
                          ? "good"
                          : health.isError
                            ? "bad"
                            : "muted"
                      }
                    >
                      {health.isError
                        ? "Tidak terjangkau"
                        : apiUp
                          ? "Aktif"
                          : "Belum tersedia"}
                    </Badge>
                  </dd>
                </div>
                <div>
                  <dt>Gateway WhatsApp</dt>
                  <dd>
                    <Badge tone={gateway.isError ? "bad" : whatsApp.tone}>
                      {gateway.isError ? "Tidak terjangkau" : whatsApp.label}
                    </Badge>
                  </dd>
                </div>
                <div>
                  <dt>Koneksi MAGMA</dt>
                  <dd>
                    <Badge tone={magma.tone}>{magma.label}</Badge>
                  </dd>
                </div>
                <div>
                  <dt>Status permintaan</dt>
                  <dd aria-live="polite">{signal}</dd>
                </div>
                <div>
                  <dt>Frontend mengambil data</dt>
                  <dd>{timestamp(lastRead)}</dd>
                </div>
                <div>
                  <dt>Ringkasan dibuat</dt>
                  <dd>{timestamp(overview.data?.generated_at)}</dd>
                </div>
              </dl>
              <div className="island-links">
                <Link to="/dashboard" onClick={() => setExpanded(false)}>
                  Ringkasan
                </Link>
                <Link to="/notifications" onClick={() => setExpanded(false)}>
                  Peringatan
                </Link>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </div>
  );
}
