import { lazy, Suspense } from "react";
import {
  BrowserRouter,
  Link,
  Navigate,
  Outlet,
  Route,
  Routes,
} from "react-router-dom";
import { ShieldX } from "lucide-react";
import { useAuth } from "../features/auth/session";
import { Busy, GlassCard } from "../components/ui";

const WorkspaceLayout = lazy(() => import("../layouts/WorkspaceLayout"));
const Login = lazy(() => import("../features/auth/Login"));
const WhatsAppVerify = lazy(() => import("../features/auth/WhatsAppVerify"));
const Dashboard = lazy(() => import("../features/overview/Dashboard"));
const Monitoring = lazy(() => import("../features/monitoring/Monitoring"));
const Locations = lazy(() => import("../features/locations/Locations"));
const Notifications = lazy(
  () => import("../features/notifications/Notifications"),
);
const AiMonitoring = lazy(
  () => import("../features/ai-monitoring/AiMonitoring"),
);
const KnowledgeBase = lazy(
  () => import("../features/knowledge-base/KnowledgeBase"),
);
const Reports = lazy(() => import("../features/reports/Reports"));

function Guard() {
  const { admin, restoring, reason } = useAuth();
  if (restoring) return <Busy />;
  if (admin) return <Outlet />;
  return <Navigate replace to={reason === "forbidden" ? "/403" : "/login"} />;
}

function RouteMessage({ forbidden = false }: { forbidden?: boolean }) {
  const { admin, signOut } = useAuth();
  return (
    <main id="main-content" className="standalone-state">
      <GlassCard>
        <ShieldX aria-hidden="true" />
        <h1>{forbidden ? "Akses ditolak" : "Halaman tidak ditemukan"}</h1>
        <Link
          className="button button-secondary"
          to={admin ? "/dashboard" : "/login"}
          onClick={forbidden ? signOut : undefined}
        >
          {admin ? "Buka dashboard" : "Kembali ke login"}
        </Link>
      </GlassCard>
    </main>
  );
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <a
        className="skip-link"
        href="#main-content"
        onClick={(event) => {
          event.preventDefault();
          const target = document.getElementById("main-content");
          target?.setAttribute("tabindex", "-1");
          target?.focus();
        }}
      >
        Lewati ke konten
      </a>
      <Suspense fallback={<Busy />}>
        <Routes>
          <Route path="/" element={<Guard />}>
            <Route index element={<Navigate replace to="/dashboard" />} />
          </Route>
          <Route path="/login" element={<Login />} />
          <Route path="/wa-verify" element={<WhatsAppVerify />} />
          <Route path="/403" element={<RouteMessage forbidden />} />
          <Route element={<Guard />}>
            <Route element={<WorkspaceLayout />}>
              <Route path="/dashboard" element={<Dashboard />} />
              <Route path="/monitoring" element={<Monitoring />} />
              <Route path="/locations" element={<Locations />} />
              <Route path="/notifications" element={<Notifications />} />
              <Route path="/ai-monitoring" element={<AiMonitoring />} />
              <Route path="/knowledge-base" element={<KnowledgeBase />} />
              <Route path="/reports" element={<Reports />} />
            </Route>
          </Route>
          <Route path="*" element={<RouteMessage />} />
        </Routes>
      </Suspense>
    </BrowserRouter>
  );
}
