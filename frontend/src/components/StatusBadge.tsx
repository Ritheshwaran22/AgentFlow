import {
  AlertCircle,
  CheckCircle2,
  Clock,
  ShieldAlert,
  ShieldCheck,
  XCircle,
} from "lucide-react";

interface StatusBadgeProps {
  value: string;
  size?: "sm" | "md";
}

type Tone = "success" | "warning" | "danger" | "info" | "neutral";

const TONE_MAP: Record<string, Tone> = {
  ALLOW: "success",
  delivered: "success",
  active: "success",
  succeeded: "success",
  approved: "success",
  completed: "success",

  REQUIRE_APPROVAL: "warning",
  awaiting_approval: "warning",
  pending: "warning",
  placed: "info",
  shipped: "info",
  paused: "warning",
  partial_failure: "warning",

  REJECT: "danger",
  rejected: "danger",
  failed: "danger",
  blocked: "danger",
  cancelled: "neutral",
  expired: "neutral",
  refunded: "info",
  duplicate_blocked: "warning",
  not_required: "neutral",
};

const TONE_CLASSES: Record<Tone, string> = {
  success: "bg-emerald-50 text-emerald-800 border-emerald-200",
  warning: "bg-amber-50 text-amber-800 border-amber-200",
  danger: "bg-rose-50 text-rose-800 border-rose-200",
  info: "bg-sky-50 text-sky-800 border-sky-200",
  neutral: "bg-slate-100 text-slate-700 border-slate-200",
};

function renderIcon(tone: Tone, value: string) {
  const cls = "h-3.5 w-3.5 shrink-0";
  if (value === "ALLOW" || value === "approved") {
    return <ShieldCheck className={cls} aria-hidden="true" />;
  }
  if (value === "REQUIRE_APPROVAL" || value === "awaiting_approval" || value === "pending") {
    return <Clock className={cls} aria-hidden="true" />;
  }
  if (value === "REJECT") {
    return <ShieldAlert className={cls} aria-hidden="true" />;
  }
  if (tone === "success") {
    return <CheckCircle2 className={cls} aria-hidden="true" />;
  }
  if (tone === "danger") {
    return <XCircle className={cls} aria-hidden="true" />;
  }
  if (tone === "warning") {
    return <AlertCircle className={cls} aria-hidden="true" />;
  }
  return <CheckCircle2 className={cls} aria-hidden="true" />;
}

function formatLabel(value: string): string {
  return value.replace(/_/g, " ");
}

export function StatusBadge({ value, size = "sm" }: StatusBadgeProps) {
  const tone = TONE_MAP[value] ?? "neutral";
  const padding = size === "sm" ? "px-2 py-0.5 text-xs" : "px-2.5 py-1 text-xs";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border font-medium capitalize ${padding} ${TONE_CLASSES[tone]}`}
    >
      {renderIcon(tone, value)}
      <span>{formatLabel(value)}</span>
    </span>
  );
}
