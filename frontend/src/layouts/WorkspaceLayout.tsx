import { useId, useState } from "react";
import {
  LayoutGroup,
  motion,
  MotionConfig,
  useReducedMotion,
} from "motion/react";
import { NavLink, useLocation, useOutlet } from "react-router-dom";
import {
  Activity,
  Bell,
  BookOpenText,
  ChartNoAxesCombined,
  ChevronsLeft,
  ClipboardList,
  LayoutDashboard,
  LogOut,
  MapPin,
  Menu,
  MountainSnow,
} from "lucide-react";
import { Brand, Button, Drawer, cn } from "../components/ui";
import { useAuth } from "../features/auth/session";
import { DynamicIsland, useOnline } from "./DynamicIsland";
import { useWorkspaceScroll } from "../design-system/motion/useWorkspaceScroll";

const navigation = [
  { path: "/dashboard", label: "Ringkasan", icon: LayoutDashboard },
  { path: "/monitoring", label: "Monitoring bencana", icon: MountainSnow },
  { path: "/locations", label: "Lokasi pengguna", icon: MapPin },
  { path: "/notifications", label: "Pusat notifikasi", icon: Bell },
  { path: "/ai-monitoring", label: "Performa AI", icon: ChartNoAxesCombined },
  { path: "/knowledge-base", label: "Knowledge Base", icon: BookOpenText },
  { path: "/reports", label: "Laporan", icon: ClipboardList },
];

function Navigation({
  collapsed,
  onSelect,
}: {
  collapsed?: boolean;
  onSelect?: () => void;
}) {
  const id = useId();
  const reduced = useReducedMotion();
  return (
    <nav aria-label="Navigasi workspace" className="workspace-nav">
      <LayoutGroup id={id}>
        {navigation.map(({ path, label, icon: Icon }) => (
          <NavLink
            to={path}
            key={path}
            title={collapsed ? label : undefined}
            onClick={onSelect}
            aria-label={label}
            className={({ isActive }) => cn("nav-item", isActive && "active")}
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <motion.span
                    className="nav-marker"
                    aria-hidden="true"
                    initial={false}
                    layoutId={reduced ? undefined : "active-route"}
                    transition={{ type: "spring", stiffness: 410, damping: 34 }}
                  />
                )}
                <Icon size={19} aria-hidden="true" />
                {!collapsed && <span className="nav-label">{label}</span>}
              </>
            )}
          </NavLink>
        ))}
      </LayoutGroup>
    </nav>
  );
}

function FloatingSidebar({
  collapsed,
  onToggle,
}: {
  collapsed: boolean;
  onToggle: () => void;
}) {
  const reduced = useReducedMotion();
  return (
    <motion.aside
      className="floating-sidebar"
      initial={reduced ? false : { opacity: 0, x: -5 }}
      animate={{ opacity: 1, x: 0 }}
      transition={{ duration: 0.22 }}
    >
      {!collapsed && <p className="sidebar-title">Workspace admin</p>}
      <Navigation collapsed={collapsed} />
      <div className="sidebar-foot">
        <Button
          onClick={onToggle}
          variant="ghost"
          aria-label={collapsed ? "Bentangkan sidebar" : "Ringkas sidebar"}
          aria-expanded={!collapsed}
        >
          <ChevronsLeft
            size={18}
            className={collapsed ? "flipped-x" : undefined}
          />
          {!collapsed && "Ringkas sidebar"}
        </Button>
      </div>
    </motion.aside>
  );
}

export default function WorkspaceLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileNav, setMobileNav] = useState(false);
  const { admin, signOut } = useAuth();
  const location = useLocation();
  const outlet = useOutlet();
  const online = useOnline();
  const reduced = useReducedMotion();
  useWorkspaceScroll(location.pathname);
  return (
    <MotionConfig reducedMotion="user">
      <div className={cn("workspace", collapsed && "rail")}>
        <header className="workspace-header">
          <div className="workspace-brand">
            <Button
              className="mobile-menu"
              variant="icon"
              aria-label="Buka navigasi"
              aria-expanded={mobileNav}
              onClick={() => setMobileNav(true)}
            >
              <Menu size={22} />
            </Button>
            <NavLink to="/dashboard" aria-label="LAVA beranda">
              <Brand />
            </NavLink>
            <span className="workspace-title">
              Volcanic Intelligence
              <br />
              Workspace
            </span>
          </div>
          <DynamicIsland />
          <div className="profile">
            <span className="avatar" aria-hidden="true">
              {(admin?.name || admin?.email || "A").slice(0, 1).toUpperCase()}
            </span>
            <div className="profile-name">
              <strong>{admin?.name || "Admin"}</strong>
              <small>Administrator</small>
            </div>
            <Button
              variant="icon"
              aria-label="Keluar"
              title="Keluar"
              onClick={signOut}
            >
              <LogOut size={17} />
            </Button>
          </div>
        </header>
        <FloatingSidebar
          collapsed={collapsed}
          onToggle={() => setCollapsed(!collapsed)}
        />
        <Drawer
          open={mobileNav}
          onOpenChange={setMobileNav}
          title="Navigasi workspace"
          description="Buka halaman admin LAVA."
          restoreFocus={() =>
            document.querySelector<HTMLButtonElement>(".mobile-menu")?.focus()
          }
        >
          <Navigation onSelect={() => setMobileNav(false)} />
        </Drawer>
        <main id="main-content" className="workspace-main">
          {!online && (
            <div className="notice" role="status">
              <Activity size={16} /> Perangkat offline. Data terakhir tetap
              tersedia jika sudah dimuat.
            </div>
          )}
          <motion.div
            key={location.pathname}
            initial={reduced ? false : { opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18 }}
          >
            {outlet}
          </motion.div>
          <footer className="workspace-footer">
            <span>
              LAVA · Data kebencanaan dari MAGMA Indonesia, PVMBG (bukan kanal
              peringatan resmi PVMBG)
            </span>
            <a
              href="https://www.usgs.gov/media/images/pre-dawn-lava-fountains-and-flows-halemaumau-crater"
              target="_blank"
              rel="noreferrer"
            >
              Foto D. Downs / USGS
            </a>
          </footer>
        </main>
      </div>
    </MotionConfig>
  );
}
