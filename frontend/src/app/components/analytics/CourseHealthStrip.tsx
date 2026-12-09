import { AlertCircle, CheckCircle2, Layers, Link2, MessageSquareText, Target } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import type { AnalyticsWorkspaceResponse } from "../../lib/api";

interface CourseHealthStripProps {
  health: NonNullable<AnalyticsWorkspaceResponse["health_strip"]>;
  headline: string;
}

function RingGauge({
  pct,
  strokeColor,
  label,
}: {
  pct: number;
  strokeColor: string;
  label: string;
}) {
  const T = useTheme();
  const clamped = Math.max(0, Math.min(100, pct));
  const r = 18;
  const circ = 2 * Math.PI * r;
  const dashOffset = circ * (1 - clamped / 100);

  return (
    <svg
      width="48"
      height="48"
      viewBox="0 0 48 48"
      role="img"
      aria-label={`${label}: ${clamped}%`}
      className="shrink-0"
    >
      <circle
        cx="24"
        cy="24"
        r={r}
        fill="none"
        stroke={T.border}
        strokeWidth="4.5"
      />
      <circle
        cx="24"
        cy="24"
        r={r}
        fill="none"
        stroke={strokeColor}
        strokeWidth="4.5"
        strokeLinecap="round"
        strokeDasharray={circ}
        strokeDashoffset={dashOffset}
        transform="rotate(-90 24 24)"
      />
      <text
        x="24"
        y="27"
        textAnchor="middle"
        fontSize="10"
        fontWeight="700"
        fill={T.text}
      >
        {Math.round(clamped)}%
      </text>
    </svg>
  );
}

function MiniSparkline({ values, color }: { values: number[]; color: string }) {
  const safe = values.length > 0 ? values : [0];
  const maxVal = Math.max(1, ...safe);
  const w = 68;
  const h = 22;
  const barW = Math.max(4, Math.floor((w - (safe.length - 1) * 2) / Math.max(1, safe.length)));

  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true" className="shrink-0">
      {safe.slice(0, 8).map((v, idx) => {
        const bh = Math.max(2, Math.round((Math.max(0, v) / maxVal) * (h - 2)));
        const x = idx * (barW + 2);
        return (
          <rect
            key={idx}
            x={x}
            y={h - bh}
            width={barW}
            height={bh}
            rx={1.5}
            fill={color}
            fillOpacity={v > 0 ? 0.85 : 0.25}
          />
        );
      })}
    </svg>
  );
}

export function CourseHealthStrip({ health, headline }: CourseHealthStripProps) {
  const T = useTheme();

  const tiles = [
    {
      key: "co",
      title: "CO Coverage",
      metric: `${health.co_coverage.mapped_cos}/${health.co_coverage.total_cos || 0}`,
      sub: `${health.co_coverage.total_lo_pi_links} LO-PI links`,
      pct: health.co_coverage.pct,
      color: T.accent,
      icon: Target,
      spark: health.co_coverage.sparkline,
    },
    {
      key: "bloom",
      title: "Bloom's Spread",
      metric: `${health.bloom_coverage.active_levels}/6`,
      sub: `${health.bloom_coverage.hots_pct}% HOTS (L4-L6)`,
      pct: health.bloom_coverage.pct,
      color: T.status.info.text,
      icon: Layers,
      spark: health.bloom_coverage.sparkline,
    },
    {
      key: "resources",
      title: "Verified Resources",
      metric: `${health.verified_resources.verified_count}/${health.verified_resources.total_count}`,
      sub: `${health.verified_resources.dropped_count} dropped/flagged`,
      pct: health.verified_resources.pct,
      color: health.verified_resources.pct >= 75 ? T.status.success.text : T.status.warning.text,
      icon: Link2,
      spark: health.verified_resources.sparkline,
    },
    {
      key: "docs",
      title: "Sections Approved",
      metric: `${health.documents_approved.approved_sections}/${health.documents_approved.total_sections}`,
      sub: `${health.documents_approved.docs_fully_approved}/${health.documents_approved.total_docs} docs ready`,
      pct: health.documents_approved.pct,
      color: health.documents_approved.pct >= 80 ? T.status.success.text : T.accent,
      icon: CheckCircle2,
      spark: health.documents_approved.sparkline,
    },
    {
      key: "comments",
      title: "Review Comments",
      metric: `${health.review_comments.open_count} open`,
      sub: `${health.review_comments.resolved_count} resolved`,
      pct:
        health.review_comments.total_count > 0
          ? (health.review_comments.resolved_count / health.review_comments.total_count) * 100
          : 100,
      color: health.review_comments.open_count > 0 ? T.status.warning.text : T.status.success.text,
      icon: health.review_comments.open_count > 0 ? AlertCircle : MessageSquareText,
      spark: health.review_comments.sparkline,
    },
  ];

  return (
    <section aria-label="Course Health Overview Strip" className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs font-medium" style={{ color: T.textAccent }}>
          {headline}
        </p>
        <span className="text-xs" style={{ color: T.textMuted }}>
          5 live readiness gauges synced with approved artifacts
        </span>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        {tiles.map((t) => {
          const Icon = t.icon;
          return (
            <div
              key={t.key}
              className="rounded-xl border p-3 flex items-center justify-between gap-2.5"
              style={{
                background: T.surface,
                borderColor: T.border,
              }}
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-start gap-1.5">
                  <Icon className="w-3.5 h-3.5 shrink-0 mt-0.5" style={{ color: t.color }} aria-hidden="true" />
                  <span className="text-[11px] font-medium leading-tight" style={{ color: T.textSecondary }}>
                    {t.title}
                  </span>
                </div>
                <div className="text-lg font-bold tracking-tight tabular-nums" style={{ color: T.text }}>
                  {t.metric}
                </div>
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs truncate" style={{ color: T.textMuted }}>
                    {t.sub}
                  </span>
                </div>
                <div className="pt-1">
                  <MiniSparkline values={t.spark} color={t.color} />
                </div>
              </div>
              <RingGauge pct={t.pct} strokeColor={t.color} label={t.title} />
            </div>
          );
        })}
      </div>
    </section>
  );
}
