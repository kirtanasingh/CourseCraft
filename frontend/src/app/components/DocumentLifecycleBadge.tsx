import type { CSSProperties } from "react";
import { CheckCircle2, Clock, Edit3, RotateCcw, ShieldCheck } from "lucide-react";

export type LifecycleState = "ai_generated" | "faculty_approved" | "mentor_approved";

const LIFECYCLE_STYLES: Record<"faculty_approved" | "mentor_approved", { label: string; bg: string; fg: string; border: string; Icon: typeof CheckCircle2 }> = {
  faculty_approved: {
    label: "Faculty approved",
    bg: "#DBEAFE",
    fg: "#1D4ED8",
    border: "#60A5FA",
    Icon: CheckCircle2,
  },
  mentor_approved: {
    label: "Mentor approved",
    bg: "#D1FAE5",
    fg: "#047857",
    border: "#34D399",
    Icon: ShieldCheck,
  },
};

export function DocumentLifecycleBadge({
  state,
  compact = false,
}: {
  state: LifecycleState | string;
  compact?: boolean;
}) {
  if (state !== "faculty_approved" && state !== "mentor_approved") {
    return null;
  }
  const cfg = LIFECYCLE_STYLES[state];
  const Icon = cfg.Icon;
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full border font-semibold whitespace-nowrap"
      style={{
        background: cfg.bg,
        color: cfg.fg,
        borderColor: cfg.border,
        fontSize: compact ? 10 : 11,
        padding: compact ? "1px 7px" : "2px 9px",
      }}
    >
      <Icon className={compact ? "w-2.5 h-2.5" : "w-3 h-3"} />
      <span>{cfg.label}</span>
    </span>
  );
}

const STATUS_MAP: Record<string, { label: string; bg: string; fg: string; border: string; Icon: typeof Clock }> = {
  submitted: {
    label: "Pending review",
    bg: "#E0F2FE",
    fg: "#0369A1",
    border: "#38BDF8",
    Icon: Clock,
  },
  under_review: {
    label: "Under review",
    bg: "#EDE9FE",
    fg: "#6D28D9",
    border: "#A78BFA",
    Icon: Edit3,
  },
  changes_requested: {
    label: "Changes requested",
    bg: "#FEF2F2",
    fg: "#B91C1C",
    border: "#F87171",
    Icon: Edit3,
  },
  resubmitted: {
    label: "Resubmitted",
    bg: "#FEF3C7",
    fg: "#B45309",
    border: "#FBBF24",
    Icon: RotateCcw,
  },
  approved: {
    label: "Approved",
    bg: "#D1FAE5",
    fg: "#047857",
    border: "#34D399",
    Icon: ShieldCheck,
  },
  withdrawn: {
    label: "Withdrawn",
    bg: "#F1F5F9",
    fg: "#475569",
    border: "#CBD5E1",
    Icon: RotateCcw,
  },
};

export function ReviewStatusChip({ status }: { status: string }) {
  const cfg = STATUS_MAP[status] ?? STATUS_MAP.submitted;
  const Icon = cfg.Icon;
  return (
    <span
      className="inline-flex items-center gap-1 rounded-full border text-[11px] font-semibold px-2.5 py-0.5 whitespace-nowrap"
      style={{ background: cfg.bg, color: cfg.fg, borderColor: cfg.border } as CSSProperties}
    >
      <Icon className="w-3 h-3" />
      <span>{cfg.label}</span>
    </span>
  );
}

export function formatSnapshotValue(val: unknown): string {
  if (val === null || val === undefined) return "--";
  if (typeof val === "string") return val;
  if (typeof val === "number" || typeof val === "boolean") return String(val);
  try {
    return JSON.stringify(val, null, 2);
  } catch {
    return String(val);
  }
}
