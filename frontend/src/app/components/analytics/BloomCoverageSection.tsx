import { useMemo, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { AlertTriangle, BarChart2, GitCommitHorizontal, Grid, Radar as RadarIcon } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import type { AnalyticsAssessmentCoverage, AnalyticsBloomAnalytics } from "../../lib/api";
import { AnalyticsChartCard, type CsvColumn } from "./AnalyticsChartCard";

interface BloomCoverageSectionProps {
  bloom: AnalyticsBloomAnalytics;
  coverage: AnalyticsAssessmentCoverage;
  bloomHeadline: string;
  coverageHeadline: string;
  selectedCo: string | null;
  selectedModuleNo: number | null;
  onSelectCo: (co: string | null) => void;
  onSelectModuleNo: (mno: number | null) => void;
}

export function BloomCoverageSection({
  bloom,
  coverage,
  bloomHeadline,
  coverageHeadline,
  selectedCo,
  selectedModuleNo,
  onSelectCo,
  onSelectModuleNo,
}: BloomCoverageSectionProps) {
  const T = useTheme();
  const [bloomChartMode, setBloomChartMode] = useState<"bars" | "radar">("bars");
  const [covChartMode, setCovChartMode] = useState<"matrix" | "sankey">("matrix");

  // Compute chart dataset responsive to selectedCo cross-filter
  const bloomChartData = useMemo(() => {
    const coMatch = selectedCo ? bloom.by_co.find((c) => c.co === selectedCo) : null;
    const coTotal = coMatch
      ? Object.values(coMatch.blooms).reduce((a, b) => a + b, 0)
      : 0;
    return bloom.target_vs_actual.map((r) => {
      if (coMatch) {
        const coMarks = coMatch.blooms[r.level] || 0;
        const coPct = coTotal > 0 ? Math.round((coMarks / coTotal) * 1000) / 10 : 0;
        const coTarget = coMatch.co_bloom === r.level ? 100 : 0;
        return {
          ...r,
          levelShort: `${r.short_label} ${r.level}`,
          displayTarget: coTarget,
          displayActual: coPct,
          displayMarks: coMarks,
        };
      }
      return {
        ...r,
        levelShort: `${r.short_label} ${r.level}`,
        displayTarget: r.target_pct,
        displayActual: r.actual_pct,
        displayMarks: r.actual_marks,
      };
    });
  }, [bloom.target_vs_actual, bloom.by_co, selectedCo]);

  const bloomCsvCols: CsvColumn[] = [
    { key: "level", label: "Bloom Level" },
    { key: "short_label", label: "Code" },
    { key: "co_count", label: "Mapped COs" },
    { key: "displayTarget", label: "CO Target %" },
    { key: "displayActual", label: "Assessed %" },
    { key: "displayMarks", label: "Assessed Marks" },
    { key: "qp_question_count", label: "QP Questions" },
  ];

  // Build 3-stage Sankey layout (Modules -> COs -> Assessments)
  const sankeyLayout = useMemo(() => {
    const nodes = coverage.sankey.nodes;
    const links = coverage.sankey.links.filter((l) => {
      if (selectedCo && l.co && l.co !== selectedCo) return false;
      if (selectedModuleNo != null && l.module_no != null && l.module_no !== selectedModuleNo) {
        return false;
      }
      return true;
    });
    const modNodes = nodes.filter((n) => n.stage === "module");
    const coNodes = nodes.filter((n) => n.stage === "co");
    const assessNodes = nodes.filter((n) => n.stage === "assessment");

    const maxRows = Math.max(4, modNodes.length, coNodes.length, assessNodes.length);
    const svgW = 780;
    const svgH = Math.max(300, maxRows * 46 + 32);

    const placeCol = (arr: typeof nodes, x: number) => {
      const step = (svgH - 36) / Math.max(1, arr.length);
      return arr.map((n, i) => ({
        ...n,
        x,
        y: 18 + i * step + 4,
        h: Math.max(22, step - 12),
      }));
    };

    const placedMods = placeCol(modNodes, 12);
    const placedCos = placeCol(coNodes, svgW / 2 - 42);
    const placedAssess = placeCol(assessNodes, svgW - 180);

    const posMap = new Map<string, { x: number; y: number; h: number; w: number; stage: string }>();
    placedMods.forEach((n) => posMap.set(n.id, { x: n.x, y: n.y, h: n.h, w: 155, stage: n.stage }));
    placedCos.forEach((n) => posMap.set(n.id, { x: n.x, y: n.y, h: n.h, w: 84, stage: n.stage }));
    placedAssess.forEach((n) => posMap.set(n.id, { x: n.x, y: n.y, h: n.h, w: 168, stage: n.stage }));

    const maxVal = Math.max(1, ...links.map((l) => l.value));
    const curves = links
      .map((l) => {
        const s = posMap.get(l.source);
        const t = posMap.get(l.target);
        if (!s || !t) return null;
        const x1 = s.x + s.w;
        const y1 = s.y + s.h / 2;
        const x2 = t.x;
        const y2 = t.y + t.h / 2;
        const cx = (x1 + x2) / 2;
        return {
          ...l,
          path: `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`,
          strokeW: Math.max(2, (l.value / maxVal) * 11),
        };
      })
      .filter(Boolean) as Array<{
      source: string;
      target: string;
      value: number;
      co?: string;
      module_no?: number;
      path: string;
      strokeW: number;
    }>;

    return { svgW, svgH, placedMods, placedCos, placedAssess, curves };
  }, [coverage.sankey, selectedCo, selectedModuleNo]);

  const covCsvCols: CsvColumn[] = [
    { key: "module", label: "Module" },
    ...coverage.co_cols.map((c) => ({ key: c, label: c })),
    { key: "total_marks", label: "Total Marks" },
  ];

  const covCsvRows = useMemo(
    () =>
      coverage.matrix_rows.map((r) => {
        const row: Record<string, string | number> = {
          module: `M${r.module_no}: ${r.module_title}`,
        };
        let sum = 0;
        for (const c of r.cells) {
          row[c.co] = c.marks > 0 ? `${c.marks}m (${c.question_count}Q)` : c.is_gap ? "GAP (0m)" : "—";
          sum += c.marks;
        }
        row.total_marks = sum;
        return row;
      }),
    [coverage.matrix_rows]
  );

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
      {/* (c) Bloom's Taxonomy Target vs Actual */}
      <AnalyticsChartCard
        id="analytics-bloom"
        title="Does assessment cognitive rigor match syllabus CO Bloom targets?"
        headline={bloomHeadline}
        howToRead="Compares expected CO Bloom share (%) against audited Question Paper marks (%). Gaps highlight unassessed cognitive levels."
        activeFilterLabel={selectedCo}
        onClearFilter={() => onSelectCo(null)}
        csvFilename="bloom-taxonomy.csv"
        csvColumns={bloomCsvCols}
        csvRows={bloomChartData}
        tableCaption="Bloom's Taxonomy target share vs actual assessed marks"
        extraControls={
          <div
            className="inline-flex rounded-lg border p-0.5"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
            role="group"
            aria-label="Bloom chart type"
          >
            <button
              type="button"
              onClick={() => setBloomChartMode("bars")}
              aria-pressed={bloomChartMode === "bars"}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer"
              style={{
                background: bloomChartMode === "bars" ? T.surface : "transparent",
                color: bloomChartMode === "bars" ? T.text : T.textMuted,
              }}
            >
              <BarChart2 className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Bars</span>
            </button>
            <button
              type="button"
              onClick={() => setBloomChartMode("radar")}
              aria-pressed={bloomChartMode === "radar"}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer"
              style={{
                background: bloomChartMode === "radar" ? T.surface : "transparent",
                color: bloomChartMode === "radar" ? T.text : T.textMuted,
              }}
            >
              <RadarIcon className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Radar</span>
            </button>
          </div>
        }
      >
        <div className="space-y-3">
          {bloom.gaps.length > 0 && (
            <div
              className="px-3 py-2 rounded-lg border flex flex-wrap items-center gap-2 text-xs"
              style={{
                background: T.status.warning.bg,
                borderColor: T.status.warning.border,
                color: T.status.warning.text,
              }}
            >
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              <span className="font-medium">
                {bloom.has_qp_audit
                  ? `Unassessed levels (0 marks): ${bloom.gaps.join(", ")}`
                  : `No Question Paper / Audit generated yet; displaying CO target distribution (${bloom.target_vs_actual.reduce((s, r) => s + r.co_count, 0)} COs).`}
              </span>
            </div>
          )}

          <div className="h-72 w-full">
            {bloomChartMode === "bars" ? (
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={bloomChartData}
                  layout="vertical"
                  margin={{ top: 6, right: 24, left: 20, bottom: 6 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke={T.divider} horizontal={false} />
                  <XAxis
                    type="number"
                    domain={[0, 100]}
                    unit="%"
                    tick={{ fill: T.textMuted, fontSize: 11 }}
                    stroke={T.border}
                  />
                  <YAxis
                    type="category"
                    dataKey="levelShort"
                    width={96}
                    tick={{ fill: T.textSecondary, fontSize: 11 }}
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
                    formatter={(value: number, name: string) => [`${value}%`, name]}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px", color: T.textSecondary }} />
                  <Bar
                    dataKey="displayTarget"
                    name="CO Target %"
                    fill={T.status.info.text}
                    fillOpacity={0.45}
                    radius={[0, 4, 4, 0]}
                    barSize={11}
                  />
                  <Bar
                    dataKey="displayActual"
                    name="Assessed Marks %"
                    fill={T.accent}
                    radius={[0, 4, 4, 0]}
                    barSize={11}
                  />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <ResponsiveContainer width="100%" height="100%">
                <RadarChart data={bloomChartData} outerRadius="72%">
                  <PolarGrid stroke={T.divider} />
                  <PolarAngleAxis dataKey="levelShort" tick={{ fill: T.textSecondary, fontSize: 11 }} />
                  <PolarRadiusAxis domain={[0, 100]} tick={{ fill: T.textMuted, fontSize: 10 }} />
                  <Radar
                    name="CO Target %"
                    dataKey="displayTarget"
                    stroke={T.status.info.text}
                    fill={T.status.info.text}
                    fillOpacity={0.2}
                  />
                  <Radar
                    name="Assessed Marks %"
                    dataKey="displayActual"
                    stroke={T.accent}
                    fill={T.accent}
                    fillOpacity={0.35}
                  />
                  <Legend wrapperStyle={{ fontSize: "12px" }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: T.tooltipBg,
                      borderColor: T.tooltipBorder,
                      color: T.text,
                      fontSize: "12px",
                      borderRadius: "8px",
                    }}
                  />
                </RadarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </AnalyticsChartCard>

      {/* (e) Assessment Coverage Matrix & Syllabus -> CO -> Assessment Sankey */}
      <AnalyticsChartCard
        id="analytics-coverage"
        title="Are all syllabus modules and COs assessed without blind spots?"
        headline={coverageHeadline}
        howToRead="Matrix plots Modules vs COs with marks per cell; red/amber Gap badges mark mapped Module×CO links with 0 exam marks. Toggle Flow to trace Modules → COs → Assessments."
        activeFilterLabel={
          selectedModuleNo != null
            ? `Module ${selectedModuleNo}${selectedCo ? ` • ${selectedCo}` : ""}`
            : selectedCo
        }
        onClearFilter={() => {
          onSelectModuleNo(null);
          onSelectCo(null);
        }}
        csvFilename="assessment-coverage.csv"
        csvColumns={covCsvCols}
        csvRows={covCsvRows}
        tableCaption="Module by CO assessment coverage matrix"
        extraControls={
          <div
            className="inline-flex rounded-lg border p-0.5"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
            role="group"
            aria-label="Coverage view mode"
          >
            <button
              type="button"
              onClick={() => setCovChartMode("matrix")}
              aria-pressed={covChartMode === "matrix"}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer"
              style={{
                background: covChartMode === "matrix" ? T.surface : "transparent",
                color: covChartMode === "matrix" ? T.text : T.textMuted,
              }}
            >
              <Grid className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Matrix</span>
            </button>
            <button
              type="button"
              onClick={() => setCovChartMode("sankey")}
              aria-pressed={covChartMode === "sankey"}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer"
              style={{
                background: covChartMode === "sankey" ? T.surface : "transparent",
                color: covChartMode === "sankey" ? T.text : T.textMuted,
              }}
            >
              <GitCommitHorizontal className="w-3.5 h-3.5" aria-hidden="true" />
              <span>Sankey</span>
            </button>
          </div>
        }
      >
        {!coverage.matrix_rows.length ? (
          <div
            className="py-10 text-center text-xs rounded-lg border"
            style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
          >
            No syllabus modules structured yet to build coverage matrix.
          </div>
        ) : covChartMode === "matrix" ? (
          <div className="space-y-3">
            {coverage.empty_gaps.length > 0 && (
              <div
                className="px-3 py-2 rounded-lg border flex items-center gap-2 text-xs"
                style={{
                  background: T.status.danger.bg,
                  borderColor: T.status.danger.border,
                  color: T.status.danger.text,
                }}
              >
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate font-medium">
                  {coverage.empty_gaps.length} mapped Module×CO gap(s): {coverage.empty_gaps[0]}
                </span>
              </div>
            )}

            <div className="overflow-x-auto">
              <div className="min-w-[390px] space-y-1.5">
                <div
                  className="grid gap-1 text-xs font-semibold pb-1 text-center"
                  style={{
                    gridTemplateColumns: `minmax(105px, 1.15fr) repeat(${coverage.co_cols.length}, minmax(38px, 1fr))`,
                    color: T.textSecondary,
                  }}
                >
                  <div className="text-left pl-1">Module</div>
                  {coverage.co_cols.map((co) => (
                    <button
                      key={co}
                      type="button"
                      onClick={() => onSelectCo(selectedCo === co ? null : co)}
                      className="cursor-pointer rounded px-1 py-0.5"
                      style={{
                        color: selectedCo === co ? T.textAccent : T.textSecondary,
                        background: selectedCo === co ? T.navActiveBg : "transparent",
                      }}
                    >
                      {co}
                    </button>
                  ))}
                </div>

                {coverage.matrix_rows.map((r) => {
                  const modSelected = selectedModuleNo === r.module_no;
                  const modDimmed = selectedModuleNo != null && !modSelected;
                  return (
                    <div
                      key={r.module_no}
                      className="grid gap-1 items-center"
                      style={{
                        gridTemplateColumns: `minmax(105px, 1.15fr) repeat(${coverage.co_cols.length}, minmax(38px, 1fr))`,
                        opacity: modDimmed ? 0.45 : 1,
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => onSelectModuleNo(modSelected ? null : r.module_no)}
                        className="text-left px-2.5 py-2 rounded-lg border text-xs font-medium truncate cursor-pointer"
                        style={{
                          background: modSelected ? T.navActiveBg : T.surfaceSunken,
                          borderColor: modSelected ? T.accent : T.border,
                          color: modSelected ? T.textAccent : T.text,
                        }}
                        title={`M${r.module_no}: ${r.module_title} (click to drill topics)`}
                      >
                        M{r.module_no}: {r.module_title}
                      </button>

                      {r.cells.map((cell) => {
                        const coDimmed = selectedCo !== null && selectedCo !== cell.co;
                        const bg =
                          cell.marks > 0
                            ? `color-mix(in srgb, ${T.status.success.text} 22%, ${T.surface})`
                            : cell.is_gap && coverage.has_qp
                              ? T.status.warning.bg
                              : cell.mapped_expected
                                ? T.status.info.bg
                                : T.surfaceSunken;
                        const border =
                          cell.marks > 0
                            ? T.status.success.border
                            : cell.is_gap && coverage.has_qp
                              ? T.status.warning.border
                              : T.divider;
                        const color =
                          cell.marks > 0
                            ? T.status.success.text
                            : cell.is_gap && coverage.has_qp
                              ? T.status.warning.text
                              : cell.mapped_expected
                                ? T.status.info.text
                                : T.textMuted;

                        return (
                          <button
                            key={cell.co}
                            type="button"
                            onClick={() => onSelectCo(selectedCo === cell.co ? null : cell.co)}
                            aria-label={`Module ${r.module_no} ${cell.co}: ${cell.marks > 0 ? `${cell.marks} marks, ${cell.question_count} questions` : cell.mapped_expected ? "mapped, unassessed gap" : "not mapped"}`}
                            className="h-9 rounded-md border text-[11px] font-semibold tabular-nums cursor-pointer flex items-center justify-center gap-0.5"
                            style={{
                              background: bg,
                              borderColor: border,
                              color,
                              opacity: coDimmed ? 0.35 : 1,
                            }}
                            title={
                              cell.marks > 0
                                ? `${cell.marks} marks across ${cell.question_count} Q(s) (${cell.blooms.join(", ")})`
                                : cell.mapped_expected
                                  ? "Mapped expected by CO-LO link — 0 QP marks"
                                  : "No direct mapping"
                            }
                          >
                            {cell.marks > 0 ? (
                              <span>{cell.marks}m</span>
                            ) : cell.is_gap && coverage.has_qp ? (
                              <span>Gap</span>
                            ) : cell.mapped_expected ? (
                              <span>LO</span>
                            ) : (
                              <span>—</span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <svg
              viewBox={`0 0 ${sankeyLayout.svgW} ${sankeyLayout.svgH}`}
              className="w-full min-w-[580px] h-auto"
              role="img"
              aria-label="Syllabus Modules to Course Outcomes to Assessments Sankey diagram"
            >
              {sankeyLayout.curves.map((lnk, idx) => (
                <path
                  key={`${lnk.source}-${lnk.target}-${idx}`}
                  d={lnk.path}
                  fill="none"
                  stroke={lnk.target.startsWith("ASSESS") ? T.status.success.text : T.accent}
                  strokeWidth={lnk.strokeW}
                  strokeOpacity={0.48}
                >
                  <title>{`${lnk.source} → ${lnk.target} (${lnk.value})`}</title>
                </path>
              ))}

              {sankeyLayout.placedMods.map((n) => (
                <g
                  key={n.id}
                  className="cursor-pointer"
                  onClick={() => onSelectModuleNo(selectedModuleNo === n.module_no ? null : (n.module_no ?? null))}
                >
                  <rect
                    x={n.x}
                    y={n.y}
                    width={155}
                    height={n.h}
                    rx={6}
                    fill={T.surfaceSunken}
                    stroke={selectedModuleNo === n.module_no ? T.accent : T.border}
                    strokeWidth={selectedModuleNo === n.module_no ? 2 : 1}
                  />
                  <text x={n.x + 8} y={n.y + n.h / 2 + 4} fontSize="11" fontWeight="600" fill={T.text}>
                    {n.label}
                  </text>
                </g>
              ))}

              {sankeyLayout.placedCos.map((n) => (
                <g
                  key={n.id}
                  className="cursor-pointer"
                  onClick={() => onSelectCo(selectedCo === n.co ? null : (n.co ?? null))}
                >
                  <rect
                    x={n.x}
                    y={n.y}
                    width={84}
                    height={n.h}
                    rx={6}
                    fill={selectedCo === n.co ? T.accent : T.navActiveBg}
                    stroke={T.accentBorder}
                  />
                  <text
                    x={n.x + 42}
                    y={n.y + n.h / 2 + 4}
                    textAnchor="middle"
                    fontSize="11"
                    fontWeight="700"
                    fill={selectedCo === n.co ? T.textOnAccent : T.textAccent}
                  >
                    {n.label}
                  </text>
                </g>
              ))}

              {sankeyLayout.placedAssess.map((n) => (
                <g key={n.id}>
                  <rect
                    x={n.x}
                    y={n.y}
                    width={168}
                    height={n.h}
                    rx={6}
                    fill={T.status.success.bg}
                    stroke={T.status.success.border}
                  />
                  <text x={n.x + 8} y={n.y + n.h / 2 + 4} fontSize="11" fontWeight="600" fill={T.status.success.text}>
                    {n.label}
                  </text>
                </g>
              ))}
            </svg>
          </div>
        )}
      </AnalyticsChartCard>
    </div>
  );
}
