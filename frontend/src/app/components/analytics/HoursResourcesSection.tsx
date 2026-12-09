import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertOctagon, CheckCircle2, ChevronRight, ExternalLink, Layers } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import type { AnalyticsHoursWeightage, AnalyticsResourceQuality } from "../../lib/api";
import { AnalyticsChartCard, type CsvColumn } from "./AnalyticsChartCard";

interface HoursResourcesSectionProps {
  hoursWeightage: AnalyticsHoursWeightage;
  resourceQuality: AnalyticsResourceQuality;
  hoursHeadline: string;
  resourcesHeadline: string;
  selectedCo: string | null;
  selectedModuleNo: number | null;
  onSelectModuleNo: (mno: number | null) => void;
  onSelectCo: (co: string | null) => void;
}

export function HoursResourcesSection({
  hoursWeightage,
  resourceQuality,
  hoursHeadline,
  resourcesHeadline,
  selectedCo,
  selectedModuleNo,
  onSelectModuleNo,
  onSelectCo,
}: HoursResourcesSectionProps) {
  const T = useTheme();
  const [showDroppedList, setShowDroppedList] = useState(false);

  const selectedModObj = useMemo(
    () => hoursWeightage.modules.find((m) => m.module_no === selectedModuleNo) || null,
    [hoursWeightage.modules, selectedModuleNo]
  );

  // Module Treemap/Proportion CSV
  const hoursCsvCols: CsvColumn[] = [
    { key: "module_no", label: "Module #" },
    { key: "title", label: "Module Title" },
    { key: "hours", label: "Teaching Hours" },
    { key: "pct_hours", label: "Share %" },
    { key: "topic_count", label: "Topics" },
    { key: "mapped_cos", label: "Mapped COs" },
  ];

  const hoursCsvRows = useMemo(
    () =>
      hoursWeightage.modules.map((m) => ({
        module_no: `M${m.module_no}`,
        title: m.title,
        hours: m.hours,
        pct_hours: `${m.pct_hours}%`,
        topic_count: m.topic_count,
        mapped_cos: m.mapped_cos.join(", ") || "—",
      })),
    [hoursWeightage.modules]
  );

  // Resource Quality CSV & Bar dataset (only sections with items or top 16 sections)
  const resourceSections = useMemo(() => {
    const active = resourceQuality.sections.filter((s) => s.total_count > 0);
    return active.length > 0 ? active : resourceQuality.sections.slice(0, 8);
  }, [resourceQuality.sections]);

  const resCsvCols: CsvColumn[] = [
    { key: "section_code", label: "Section" },
    { key: "label", label: "Category" },
    { key: "verified_count", label: "Verified" },
    { key: "unverified_count", label: "Unverified" },
    { key: "total_count", label: "Total" },
  ];

  const modAccents = [
    T.accent,
    T.status.info.text,
    T.status.success.text,
    T.status.running.text,
    T.status.warning.text,
    T.textAccent,
  ];

  const ringCirc = 2 * Math.PI * 30;
  const ringOffset = ringCirc * (1 - Math.max(0, Math.min(100, resourceQuality.verified_pct)) / 100);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
      {/* (d) Hours, Credits & ISA/MSE/ESE Weightage */}
      <AnalyticsChartCard
        id="analytics-hours"
        title="How are teaching hours and ISA / MSE / ESE marks distributed?"
        headline={hoursHeadline}
        howToRead="Proportional blocks size each syllabus module by lecture hours. Click any module block to drill down into its topics and linked COs."
        activeFilterLabel={
          selectedModuleNo != null
            ? `Module ${selectedModuleNo}`
            : selectedCo
              ? `${selectedCo} modules`
              : null
        }
        onClearFilter={() => {
          onSelectModuleNo(null);
          onSelectCo(null);
        }}
        csvFilename="hours-and-weightage.csv"
        csvColumns={hoursCsvCols}
        csvRows={hoursCsvRows}
        tableCaption="Module teaching hours, topic counts, and assessment weightage"
        badge={
          hoursWeightage.credits > 0 ? (
            <span
              className="px-2 py-0.5 rounded-full text-xs font-medium border"
              style={{
                background: T.surfaceSunken,
                borderColor: T.border,
                color: T.textSecondary,
              }}
            >
              {hoursWeightage.credits} Credits • L:{hoursWeightage.theory_hours}h P:{hoursWeightage.practical_hours}h
            </span>
          ) : null
        }
      >
        <div className="space-y-5">
          {/* Proportional Treemap-style Module Blocks */}
          {hoursWeightage.modules.length > 0 ? (
            <div className="space-y-2.5">
              <div className="text-xs font-semibold flex items-center justify-between" style={{ color: T.textSecondary }}>
                <span>Module Hours Share ({hoursWeightage.total_hours} hrs total)</span>
                <span className="text-[11px]" style={{ color: T.textMuted }}>
                  Click a module to inspect topics
                </span>
              </div>
              <div className="flex flex-wrap gap-2">
                {hoursWeightage.modules.map((m, idx) => {
                  const color = modAccents[idx % modAccents.length];
                  const matchesCo = !selectedCo || m.mapped_cos.includes(selectedCo);
                  const isSel = selectedModuleNo === m.module_no;
                  const basisPct = Math.max(18, Math.min(48, Math.round((m.pct_hours || 16) * 1.4)));
                  return (
                    <button
                      key={m.module_no}
                      type="button"
                      onClick={() => onSelectModuleNo(isSel ? null : m.module_no)}
                      aria-pressed={isSel}
                      className="text-left rounded-lg border p-3 cursor-pointer transition-all flex flex-col justify-between gap-1.5"
                      style={{
                        flex: `1 1 ${basisPct}%`,
                        minWidth: "138px",
                        background: isSel
                          ? `color-mix(in srgb, ${color} 18%, ${T.surface})`
                          : `color-mix(in srgb, ${color} 8%, ${T.surfaceSunken})`,
                        borderColor: isSel ? color : T.border,
                        outline: isSel ? `2px solid ${color}` : "none",
                        opacity: matchesCo ? 1 : 0.35,
                      }}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-bold" style={{ color }}>
                          Module {m.module_no}
                        </span>
                        <span className="text-xs font-semibold tabular-nums" style={{ color: T.text }}>
                          {m.hours}h ({m.pct_hours}%)
                        </span>
                      </div>
                      <div className="text-xs font-medium line-clamp-2" style={{ color: T.text }}>
                        {m.title}
                      </div>
                      <div className="flex items-center justify-between text-[11px]" style={{ color: T.textMuted }}>
                        <span>{m.topic_count} topics</span>
                        <span>{m.mapped_cos.join(", ") || "—"}</span>
                      </div>
                    </button>
                  );
                })}
              </div>

              {/* Drill-down Topic Inspector */}
              {selectedModObj && (
                <div
                  className="p-3.5 rounded-lg border space-y-2"
                  style={{ background: T.surfaceSunken, borderColor: T.accentBorder }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold" style={{ color: T.textAccent }}>
                      <Layers className="w-3.5 h-3.5" aria-hidden="true" />
                      <span>
                        Drill-down: Module {selectedModObj.module_no} — {selectedModObj.title} ({selectedModObj.hours}h)
                      </span>
                    </div>
                    <div className="flex items-center gap-1">
                      {selectedModObj.mapped_cos.map((c) => (
                        <button
                          key={c}
                          type="button"
                          onClick={() => onSelectCo(selectedCo === c ? null : c)}
                          className="px-1.5 py-0.5 rounded text-[11px] font-semibold border cursor-pointer"
                          style={{
                            background: selectedCo === c ? T.accent : T.surface,
                            borderColor: T.accentBorder,
                            color: selectedCo === c ? T.textOnAccent : T.textAccent,
                          }}
                        >
                          {c}
                        </button>
                      ))}
                    </div>
                  </div>
                  {selectedModObj.topics.length > 0 ? (
                    <ul className="grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-xs" style={{ color: T.textSecondary }}>
                      {selectedModObj.topics.map((top, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <ChevronRight className="w-3.5 h-3.5 mt-0.5 shrink-0" style={{ color: T.accent }} aria-hidden="true" />
                          <span>{top}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-xs" style={{ color: T.textMuted }}>
                      No granular sub-topic lines stored on this module yet.
                    </p>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div
              className="py-6 text-center text-xs rounded-lg border"
              style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
            >
              No syllabus module hour breakdown stored yet.
            </div>
          )}

          {/* ISA / MSE / ESE 100% Stacked Bar */}
          {hoursWeightage.assessment_components.length > 0 && (
            <div className="space-y-2">
              <div className="text-xs font-semibold" style={{ color: T.textSecondary }}>
                Assessment Weightage Split (ISA / MSE / ESE marks)
              </div>
              <div className="h-36 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={hoursWeightage.assessment_components}
                    layout="vertical"
                    margin={{ top: 4, right: 20, left: 10, bottom: 4 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke={T.divider} horizontal={false} />
                    <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fill: T.textMuted, fontSize: 11 }} stroke={T.border} />
                    <YAxis type="category" dataKey="component" width={70} tick={{ fill: T.textSecondary, fontSize: 11 }} stroke={T.border} />
                    <Tooltip
                      contentStyle={{
                        backgroundColor: T.tooltipBg,
                        borderColor: T.tooltipBorder,
                        color: T.text,
                        fontSize: "12px",
                        borderRadius: "8px",
                      }}
                      formatter={(val: number, name: string) => [`${val}%`, name]}
                    />
                    <Legend wrapperStyle={{ fontSize: "11px" }} />
                    <Bar dataKey="isa_pct" name="ISA %" stackId="w" fill={T.status.info.text} barSize={20}>
                      <LabelList dataKey="isa" position="center" formatter={(v: number) => (v > 0 ? `${v}m` : "")} style={{ fill: T.textOnAccent, fontSize: 10, fontWeight: 700 }} />
                    </Bar>
                    <Bar dataKey="mse_pct" name="MSE %" stackId="w" fill={T.accent} barSize={20}>
                      <LabelList dataKey="mse" position="center" formatter={(v: number) => (v > 0 ? `${v}m` : "")} style={{ fill: T.textOnAccent, fontSize: 10, fontWeight: 700 }} />
                    </Bar>
                    <Bar dataKey="ese_pct" name="ESE %" stackId="w" fill={T.status.success.text} barSize={20}>
                      <LabelList dataKey="ese" position="center" formatter={(v: number) => (v > 0 ? `${v}m` : "")} style={{ fill: T.textOnAccent, fontSize: 10, fontWeight: 700 }} />
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>
      </AnalyticsChartCard>

      {/* (f) Resource Quality (AAP Section 4) */}
      <AnalyticsChartCard
        id="analytics-resources"
        title="How reliable and verified are AAP Section 4 resources?"
        headline={resourcesHeadline}
        howToRead="Stacked bars split Verified links (solid) vs Unverified items (striped/muted) across Sections 4.a–4.p. Click the audit button to inspect flagged links and unfilled '--' fields."
        csvFilename="section4-resource-quality.csv"
        csvColumns={resCsvCols}
        csvRows={resourceQuality.sections}
        tableCaption="AAP Section 4 verification breakdown"
      >
        {resourceQuality.total_items === 0 ? (
          <div
            className="py-10 text-center text-xs rounded-lg border"
            style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
          >
            No AAP Section 4 resources recorded yet for this course.
          </div>
        ) : (
          <div className="space-y-4">
            {/* Link-Health Ring + Counts Summary */}
            <div
              className="p-3 rounded-lg border flex flex-wrap items-center justify-between gap-4"
              style={{ background: T.surfaceSunken, borderColor: T.border }}
            >
              <div className="flex items-center gap-3">
                <svg width="72" height="72" viewBox="0 0 72 72" role="img" aria-label={`Link health ${resourceQuality.verified_pct}%`}>
                  <circle cx="36" cy="36" r="30" fill="none" stroke={T.border} strokeWidth="6" />
                  <circle
                    cx="36"
                    cy="36"
                    r="30"
                    fill="none"
                    stroke={resourceQuality.verified_pct >= 75 ? T.status.success.text : T.status.warning.text}
                    strokeWidth="6"
                    strokeLinecap="round"
                    strokeDasharray={ringCirc}
                    strokeDashoffset={ringOffset}
                    transform="rotate(-90 36 36)"
                  />
                  <text x="36" y="40" textAnchor="middle" fontSize="13" fontWeight="700" fill={T.text}>
                    {Math.round(resourceQuality.verified_pct)}%
                  </text>
                </svg>
                <div className="space-y-0.5 text-xs">
                  <div className="font-semibold flex items-center gap-1.5" style={{ color: T.text }}>
                    <CheckCircle2 className="w-3.5 h-3.5" style={{ color: T.status.success.text }} aria-hidden="true" />
                    <span>
                      {resourceQuality.total_verified} / {resourceQuality.total_items} items verified
                    </span>
                  </div>
                  <div style={{ color: T.textMuted }}>
                    {resourceQuality.dropped_count} dropped/flagged in link audit • {resourceQuality.missing_placeholder_count} &ldquo;--&rdquo; fields
                  </div>
                </div>
              </div>

              {(resourceQuality.dropped_count > 0 || resourceQuality.missing_placeholder_count > 0) && (
                <button
                  type="button"
                  onClick={() => setShowDroppedList((s) => !s)}
                  className="px-2.5 py-1.5 rounded-lg border text-xs font-medium cursor-pointer inline-flex items-center gap-1.5"
                  style={{
                    background: T.surface,
                    borderColor: T.status.warning.border,
                    color: T.status.warning.text,
                  }}
                >
                  <AlertOctagon className="w-3.5 h-3.5" aria-hidden="true" />
                  <span>{showDroppedList ? "Hide flagged & '--' items" : "Inspect flagged & '--' items"}</span>
                </button>
              )}
            </div>

            {/* Stacked Bars across 4.a-4.p */}
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={resourceSections}
                  layout="vertical"
                  margin={{ top: 4, right: 20, left: 10, bottom: 4 }}
                >
                  <defs>
                    <pattern id="ccUnverifiedHatch" width="6" height="6" patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">
                      <line x1="0" y1="0" x2="0" y2="6" stroke={T.status.warning.text} strokeWidth="2.5" strokeOpacity="0.65" />
                    </pattern>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke={T.divider} horizontal={false} />
                  <XAxis type="number" allowDecimals={false} tick={{ fill: T.textMuted, fontSize: 11 }} stroke={T.border} />
                  <YAxis
                    type="category"
                    dataKey="section_code"
                    width={42}
                    interval={0}
                    tick={{ fill: T.textSecondary, fontSize: 10 }}
                    stroke={T.border}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: T.tooltipBg,
                      borderColor: T.tooltipBorder,
                      color: T.text,
                      fontSize: "12px",
                      borderRadius: "8px",
                    }}
                    formatter={(val: number, name: string) => [val, name]}
                    labelFormatter={(lbl) => {
                      const found = resourceSections.find((s) => s.section_code === lbl);
                      return found ? `${found.section_code} — ${found.label}` : String(lbl);
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: "11px" }} />
                  <Bar dataKey="verified_count" name="Verified" stackId="res" fill={T.status.success.text} barSize={14} />
                  <Bar dataKey="unverified_count" name="Unverified (hatched)" stackId="res" fill="url(#ccUnverifiedHatch)" stroke={T.status.warning.border} barSize={14} />
                </BarChart>
              </ResponsiveContainer>
            </div>

            {/* Expandable Flagged & Dropped Links Drawer */}
            {showDroppedList && (
              <div
                className="rounded-lg border p-3 space-y-2.5 max-h-56 overflow-y-auto text-xs"
                style={{ background: T.surfaceSunken, borderColor: T.border }}
              >
                {resourceQuality.dropped_items.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="font-semibold" style={{ color: T.text }}>
                      Flagged / Dropped Links ({resourceQuality.dropped_count})
                    </div>
                    {resourceQuality.dropped_items.map((d, idx) => (
                      <div
                        key={idx}
                        className="p-2 rounded border flex flex-wrap items-center justify-between gap-2"
                        style={{ background: T.surface, borderColor: T.divider }}
                      >
                        <div className="min-w-0 flex-1">
                          <span className="font-semibold" style={{ color: T.text }}>
                            [{d.section_code}] {d.entity}
                          </span>
                          {d.url && (
                            <span className="ml-2 inline-flex items-center gap-0.5 truncate" style={{ color: T.textMuted }}>
                              <ExternalLink className="w-3 h-3" aria-hidden="true" />
                              {d.url}
                            </span>
                          )}
                        </div>
                        <span
                          className="px-2 py-0.5 rounded font-medium"
                          style={{ background: T.status.warning.bg, color: T.status.warning.text }}
                        >
                          {d.reason}
                        </span>
                      </div>
                    ))}
                  </div>
                )}

                {resourceQuality.missing_placeholder_fields.length > 0 && (
                  <div className="space-y-1">
                    <div className="font-semibold" style={{ color: T.text }}>
                      Faculty &ldquo;--&rdquo; Placeholder Fields ({resourceQuality.missing_placeholder_count})
                    </div>
                    <ul className="space-y-1" style={{ color: T.textSecondary }}>
                      {resourceQuality.missing_placeholder_fields.map((m, idx) => (
                        <li key={idx}>
                          • {m.section || "AAP"}: {m.label || m.field || "Placeholder"} {m.reason ? `(${m.reason})` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </AnalyticsChartCard>
    </div>
  );
}
