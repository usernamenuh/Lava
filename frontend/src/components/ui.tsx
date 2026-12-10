import type { ComponentProps, ReactNode } from "react";
import { cva } from "class-variance-authority";
import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";
import {
  Activity,
  AlertCircle,
  ArrowUpRight,
  Database,
  Inbox,
  LoaderCircle,
  RotateCw,
  X,
} from "lucide-react";
import * as Dialog from "@radix-ui/react-dialog";
import { motion, useReducedMotion } from "motion/react";
import type { HTMLMotionProps } from "motion/react";
import type { UseQueryResult } from "@tanstack/react-query";
import { ApiError, messages } from "../api/client";
import { levels, sourceLink, timestamp } from "../api/presentation";

export const cn = (...values: Parameters<typeof clsx>) =>
  twMerge(clsx(...values));
export type Tone = "good" | "warn" | "bad" | "muted" | "neutral";

const button = cva("button", {
  variants: {
    variant: {
      primary: "button-primary",
      secondary: "button-secondary",
      ghost: "button-ghost",
      icon: "button-icon",
    },
  },
  defaultVariants: { variant: "secondary" },
});

export function Button({
  variant,
  className,
  type = "button",
  disabled,
  ...props
}: HTMLMotionProps<"button"> & {
  variant?: "primary" | "secondary" | "ghost" | "icon";
}) {
  const reduced = useReducedMotion();
  return (
    <motion.button
      {...props}
      type={type}
      disabled={disabled}
      whileTap={disabled || reduced ? undefined : { scale: 0.975 }}
      transition={{ type: "spring", stiffness: 560, damping: 34 }}
      className={cn(button({ variant }), className)}
    />
  );
}

export function Brand() {
  return (
    <img
      className="brand"
      src="/lava-logo.webp"
      alt="LAVA"
      width={320}
      height={320}
    />
  );
}

export function Badge({
  tone = "neutral",
  children,
}: {
  tone?: Tone;
  children: ReactNode;
}) {
  return (
    <span className={`badge tone-${tone}`}>
      <span className="status-dot" aria-hidden="true" />
      {children}
    </span>
  );
}

export function VolcanoStatus({ level }: { level?: number | null }) {
  const data = levels.find((item) => item.id === level);
  if (!data) return <Badge tone="muted">Level tidak tersedia</Badge>;
  return (
    <span className={`level-pill level-${data.id}`}>
      <span aria-hidden="true" className="status-dot" />
      {data.roman} · {data.label}
    </span>
  );
}

export function GlassCard({ className, ...props }: ComponentProps<"div">) {
  return <div {...props} className={cn("glass-card", className)} />;
}

export function PageHeader({
  title,
  description,
  children,
  icon,
}: {
  title: string;
  description?: string;
  children?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="page-header">
      <div>
        {icon && <div className="page-icon">{icon}</div>}
        <h1>{title}</h1>
        {description && <p>{description}</p>}
      </div>
      {children && <div className="page-actions">{children}</div>}
    </div>
  );
}

export function Panel({
  title,
  description,
  action,
  className,
  children,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={cn("glass-card panel", className)}>
      <div className="panel-head">
        <div>
          <h2>{title}</h2>
          {description && <p>{description}</p>}
        </div>
        {action}
      </div>
      {children}
    </section>
  );
}

export function MetricCard({
  icon,
  label,
  value,
  hint,
  accent = "neutral",
}: {
  icon: ReactNode;
  label: string;
  value: string;
  hint?: string;
  accent?: "neutral" | "lava" | "good" | "bad";
}) {
  return (
    <GlassCard className={`metric metric-${accent}`}>
      <div className="metric-head">
        <span>{label}</span>
        <span className="metric-icon">{icon}</span>
      </div>
      <strong>{value}</strong>
      {hint && <span className="metric-hint">{hint}</span>}
    </GlassCard>
  );
}

export function EmptyState({
  title = "Belum ada data",
  description,
  icon = <Inbox size={24} />,
}: {
  title?: string;
  description?: string;
  icon?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="empty-icon">{icon}</span>
      <p>{title}</p>
      {description && <small>{description}</small>}
    </div>
  );
}

export function Skeleton({ label = "Memuat data" }: { label?: string }) {
  return (
    <div className="skeleton-group" role="status" aria-label={label}>
      <div />
      <div />
      <div />
    </div>
  );
}

export function ErrorState({
  error,
  retry,
}: {
  error: unknown;
  retry?: () => void;
}) {
  const message = error instanceof ApiError ? error.message : messages.server;
  return (
    <div className="error-state" role="alert">
      <AlertCircle size={17} aria-hidden="true" />
      <span>{message}</span>
      {retry && (
        <Button variant="ghost" onClick={retry}>
          <RotateCw size={14} /> Coba lagi
        </Button>
      )}
    </div>
  );
}

export function QueryBoundary<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined)
    return (
      <>
        {(query.isError || query.fetchStatus === "paused") && (
          <div className="notice" role="status">
            <Database size={16} /> Data terakhir yang berhasil dimuat sedang
            ditampilkan.
          </div>
        )}
        {children(query.data)}
      </>
    );
  if (query.fetchStatus === "paused")
    return (
      <ErrorState
        error={new ApiError("offline", messages.offline)}
        retry={() => {
          void query.refetch();
        }}
      />
    );
  if (query.isPending) return <Skeleton />;
  return (
    <ErrorState
      error={query.error}
      retry={() => {
        void query.refetch();
      }}
    />
  );
}

export function Refresh({
  fetching,
  onClick,
}: {
  fetching: boolean;
  onClick: () => void;
}) {
  return (
    <Button onClick={onClick} disabled={fetching}>
      <RotateCw size={15} className={fetching ? "spin" : undefined} /> Muat
      ulang
    </Button>
  );
}

export function Timestamp({ value }: { value?: string | number | null }) {
  return <span className="timestamp">{timestamp(value)}</span>;
}

export function SourceLink({ value }: { value?: string | null }) {
  const href = sourceLink(value);
  return href ? (
    <a
      className="text-link"
      href={href}
      target="_blank"
      rel="noopener noreferrer"
    >
      Buka laporan sumber <ArrowUpRight size={14} />
    </a>
  ) : null;
}

export function Drawer({
  title,
  description,
  open,
  onOpenChange,
  children,
  restoreFocus,
}: {
  title: string;
  description: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
  restoreFocus?: () => void;
}) {
  const reduced = useReducedMotion();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay asChild>
          <motion.div
            className="drawer-overlay"
            initial={reduced ? false : { opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.16 }}
            data-lenis-prevent
          />
        </Dialog.Overlay>
        <Dialog.Content
          asChild
          onCloseAutoFocus={
            restoreFocus
              ? (event) => {
                  event.preventDefault();
                  restoreFocus();
                }
              : undefined
          }
        >
          <motion.div
            className="drawer"
            initial={reduced ? false : { x: 26, opacity: 0 }}
            animate={{ x: 0, opacity: 1 }}
            transition={{ type: "spring", stiffness: 370, damping: 33 }}
            data-lenis-prevent
          >
            <div className="drawer-head">
              <div>
                <Dialog.Title>{title}</Dialog.Title>
                <Dialog.Description>{description}</Dialog.Description>
              </div>
              <Dialog.Close asChild>
                <Button variant="icon" aria-label="Tutup panel">
                  <X size={19} />
                </Button>
              </Dialog.Close>
            </div>
            <div className="drawer-body">{children}</div>
          </motion.div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

export function Busy({
  children = "Memuat halaman",
}: {
  children?: ReactNode;
}) {
  return (
    <div className="busy" role="status">
      <LoaderCircle size={20} className="spin" />
      {children}
    </div>
  );
}

export function DetailList({
  items,
}: {
  items: Array<{ label: string; value: ReactNode }>;
}) {
  return (
    <dl className="detail-list">
      {items.map(({ label, value }) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function Unavailable({ children }: { children: ReactNode }) {
  return (
    <div className="notice">
      <Activity size={16} aria-hidden="true" />
      <div>{children}</div>
    </div>
  );
}
