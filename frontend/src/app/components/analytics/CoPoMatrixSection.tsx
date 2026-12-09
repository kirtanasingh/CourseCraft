import { useMemo, useState } from "react";
import { GitMerge, Grid3X3 } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import type { AnalyticsCoPoMatrix } from "../../lib/api";
import { AnalyticsChartCard, type CsvColumn } from "./AnalyticsChartCard";

interface CoPoMatrixSectionProps {
  matrix: AnalyticsCoPoMatrix;
  headline: string;
  selectedCo: string | null;
  onSelectCo: (co: string | null) => void;
}

export function CoPoMatrixSection({
  matrix,
  headline,
  selectedCo,
  onSelectCo,
}: CoPoMatrixSectionProps) {
  const T = useTheme();
  const [mode, setMode] = useState<"heatmap" | "flow">("heatmap");
  const [hoveredCell, setHoveredCell] = useState<{
    co: string;
    col: string;
    display: string;
    tags: string[];
  } | null>(null);

  const allCols = useMemo(
    () => [...matrix.po_cols, ...matrix.pso_cols],
    [matrix.po_cols, matrix.pso_cols]
  );

  const cellLookup = useMemo(() => {
    const map = new Map<
      string,
      { raw: string; n: number; N: number; ratio: number; lo_pi_tags: string[] }
    >();
    for (const c of [...matrix.po_cells, ...matrix.pso_cells]) {
      map.set(`${c.co}|${c.col}`, c);
    }
    return map;
  }, [matrix.po_cells, matrix.pso_cells]);

  const csvColumns = useMemo<CsvColumn[]>(
    () => [
      { key: "co", label: "CO" },
      { key: "bloom", label: "Bloom" },
      { key: "modules", label: "Modules" },
      ...allCols.map((c) => ({ key: c, label: c })),
    ],
    [allCols]
  );

  const csvRows = useMemo(
    () =>
      matrix.co_keys.map((co) => {
        const row: Record<string, string | number> = {
          co,
          bloom: matrix.co_blooms[co] || "—",
          modules: (matrix.co_modules[co] || []).map((m) => `M${m}`).join(", ") || "—",
        };
        for (const col of allCols) {
          row[col] = cellLookup.get(`${co}|${col}`)?.raw || "—";
        }
        return row;
      }),
    [matrix.co_keys, matrix.co_blooms, matrix.co_modules, allCols, cellLookup]
  );

  // Build SVG Sankey layout for CO -> PO/PSO flow
  const flowLayout = useMemo(() => {
    const activeLinks = matrix.sankey_links;
    const targetTotals = new Map<string, number>();
    const sourceTotals = new Map<string, number>();
    for (const l of activeLinks) {
      sourceTotals.set(l.source, (sourceTotals.get(l.source) || 0) + l.value);
      targetTotals.set(l.target, (targetTotals.get(l.target) || 0) + l.value);
    }
    const sources = matrix.co_keys;
    const targets = allCols.filter((c) => (targetTotals.get(c) || 0) > 0);

    const svgW = 780;
    const svgH = Math.max(300, Math.max(sources.length, targets.length) * 42 + 40);
    const leftX = 96;
    const rightX = svgW - 110;
    const nodeW = 16;

    const srcPositions = new Map<string, { y: number; h: number }>();
    const srcStep = (svgH - 40) / Math.max(1, sources.length);
    sources.forEach((s, i) => {
      srcPositions.set(s, { y: 20 + i * srcStep + 4, h: Math.max(20, srcStep - 12) });
    });

    const tgtPositions = new Map<string, { y: number; h: number }>();
    const tgtStep = (svgH - 40) / Math.max(1, targets.length);
    targets.forEach((t, i) => {
      tgtPositions.set(t, { y: 20 + i * tgtStep + 4, h: Math.max(16, tgtStep - 10) });
    });

    const maxWeight = Math.max(1, ...activeLinks.map((l) => l.value));
    const curves = activeLinks.map((l) => {
      const sp = srcPositions.get(l.source);
      const tp = tgtPositions.get(l.target);
      if (!sp || !tp) return null;
      const y1 = sp.y + sp.h / 2;
      const y2 = tp.y + tp.h / 2;
      const x1 = leftX + nodeW;
      const x2 = rightX;
      const cx = (x1 + x2) / 2;
      const strokeW = Math.max(2, (l.value / maxWeight) * 14);
      const path = `M ${x1} ${y1} C ${cx} ${y1}, ${cx} ${y2}, ${x2} ${y2}`;
      return { ...l, path, strokeW };
    }).filter(Boolean) as Array<{
      source: string;
      target: string;
      value: number;
      N: number;
      raw: string;
      path: string;
      strokeW: number;
    }>;

    return { svgW, svgH, leftX, rightX, nodeW, sources, targets, srcPositions, tgtPositions, curves };
  }, [matrix.sankey_links, matrix.co_keys, allCols]);

  const bloomShort = (b?: string) => {
    if (!b) return "";
    const map: Record<string, string> = {
      Remember: "L1",
      Understand: "L2",
      Apply: "L3",
      Analyze: "L4",
      Evaluate: "L5",
      Create: "L6",
    };
    return map[b] || b.slice(0, 2);
  };

  if (!matrix.co_keys.length) {
    return (
      <AnalyticsChartCard
        title="Which Programme Outcomes does each Course Outcome reinforce?"
        headline={headline}
        howToRead="Map COs to LOs and POs in the AAP Mapping step to inspect exact n/N coverage cells."
        csvFilename="co-po-matrix.csv"
      >
        <div
          className="py-10 text-center text-xs rounded-lg border"
          style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
        >
          No computed CO → LO → PO mapping matrix stored yet for this course.
        </div>
      </AnalyticsChartCard>
    );
  }

  return (
    <AnalyticsChartCard
      id="analytics-co-po"
      title="Which Programme Outcomes does each Course Outcome reinforce?"
      headline={headline}
      howToRead={`Each cell shows n/${matrix.total_los || "N"} mapped Learning Outcomes from compute_mappings. Click any CO row to cross-filter every chart below; hover a cell for PI tags.`}
      activeFilterLabel={selectedCo}
      onClearFilter={() => onSelectCo(null)}
      csvFilename="co-po-matrix.csv"
      csvColumns={csvColumns}
      csvRows={csvRows}
      tableCaption="CO to PO and PSO mapping counts derived from compute_mappings"
      extraControls={
        <div
          className="inline-flex rounded-lg border p-0.5"
          style={{ background: T.surfaceSunken, borderColor: T.border }}
          role="group"
          aria-label="CO-PO visualization mode"
        >
          <button
            type="button"
            onClick={() => setMode("heatmap")}
            aria-pressed={mode === "heatmap"}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer"
            style={{
              background: mode === "heatmap" ? T.surface : "transparent",
              color: mode === "heatmap" ? T.text : T.textMuted,
            }}
          >
            <Grid3X3 className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Heatmap</span>
          </button>
          <button
            type="button"
            onClick={() => setMode("flow")}
            aria-pressed={mode === "flow"}
            className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer"
            style={{
              background: mode === "flow" ? T.surface : "transparent",
              color: mode === "flow" ? T.text : T.textMuted,
            }}
          >
            <GitMerge className="w-3.5 h-3.5" aria-hidden="true" />
            <span>Flow</span>
          </button>
        </div>
      }
    >
      {mode === "heatmap" ? (
        <div className="space-y-3">
          {/* Interactive Hover / Focus Inspector Strip */}
          <div
            className="px-3 py-2 rounded-lg border text-xs flex flex-wrap items-center justify-between gap-2 min-h-[36px]"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
            aria-live="polite"
          >
            {hoveredCell ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold" style={{ color: T.textAccent }}>
                  {hoveredCell.co} × {hoveredCell.col}: {hoveredCell.display}
                </span>
                <span style={{ color: T.textSecondary }}>
                  {hoveredCell.tags.length > 0
                    ? hoveredCell.tags.join("  •  ")
                    : matrix.co_descriptions[hoveredCell.co] || "Mapped learning outcome indicator"}
                </span>
              </div>
            ) : selectedCo ? (
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-semibold" style={{ color: T.textAccent }}>
                  {selectedCo} ({matrix.co_blooms[selectedCo] || "—"})
                </span>
                <span style={{ color: T.textSecondary }}>
                  {matrix.co_descriptions[selectedCo] || "Filtering charts by selected Course Outcome."}
                </span>
              </div>
            ) : (
              <span style={{ color: T.textMuted }}>
                Click any CO row to filter charts across this page, or hover/focus a mapped cell to inspect exact LO → PI evidence tags.
              </span>
            )}
          </div>

          {/* Heatmap Grid */}
          <div className="overflow-x-auto">
            <div className="min-w-[760px]">
              {/* Column headers */}
              <div
                className="grid items-center gap-1 pb-2 text-xs font-semibold text-center"
                style={{
                  gridTemplateColumns: `124px repeat(${matrix.po_cols.length}, minmax(36px, 1fr)) 10px repeat(${matrix.pso_cols.length}, minmax(40px, 1fr))`,
                  color: T.textSecondary,
                }}
              >
                <div className="text-left pl-2">Outcome</div>
                {matrix.po_cols.map((col) => (
                  <div key={col} className="truncate">{col}</div>
                ))}
                <div aria-hidden="true" />
                {matrix.pso_cols.map((col) => (
                  <div key={col} className="truncate" style={{ color: T.textAccent }}>
                    {col}
                  </div>
                ))}
              </div>

              {/* CO rows */}
              <div className="space-y-1.5">
                {matrix.co_keys.map((co) => {
                  const isRowSelected = selectedCo === co;
                  const isDimmed = selectedCo !== null && !isRowSelected;
                  const bloom = matrix.co_blooms[co];
                  return (
                    <div
                      key={co}
                      className="grid items-center gap-1 rounded-lg transition-opacity"
                      style={{
                        gridTemplateColumns: `124px repeat(${matrix.po_cols.length}, minmax(36px, 1fr)) 10px repeat(${matrix.pso_cols.length}, minmax(40px, 1fr))`,
                        opacity: isDimmed ? 0.42 : 1,
                        outline: isRowSelected ? `2px solid ${T.accent}` : "none",
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => onSelectCo(isRowSelected ? null : co)}
                        aria-pressed={isRowSelected}
                        title={matrix.co_descriptions[co] || `Filter by ${co}`}
                        className="flex items-center justify-between gap-1.5 px-2.5 py-2 rounded-lg border text-left text-xs font-semibold cursor-pointer"
                        style={{
                          background: isRowSelected ? T.navActiveBg : T.surfaceSunken,
                          borderColor: isRowSelected ? T.accent : T.border,
                          color: isRowSelected ? T.textAccent : T.text,
                        }}
                      >
                        <span>{co}</span>
                        {bloom && (
                          <span
                            className="px-1.5 py-0.5 rounded text-[10px] font-medium"
                            style={{ background: T.surface, color: T.textMuted, border: `1px solid ${T.border}` }}
                          >
                            {bloomShort(bloom)}
                          </span>
                        )}
                      </button>

                      {matrix.po_cols.map((col) => {
                        const cell = cellLookup.get(`${co}|${col}`);
                        const n = cell?.n || 0;
                        const mixPct = n > 0 ? Math.min(82, Math.max(18, Math.round((cell?.ratio || 0.25) * 90))) : 0;
                        return (
                          <button
                            key={col}
                            type="button"
                            onClick={() => onSelectCo(isRowSelected ? null : co)}
                            onMouseEnter={() =>
                              n > 0 &&
                              setHoveredCell({
                                co,
                                col,
                                display: cell?.raw || String(n),
                                tags: cell?.lo_pi_tags || [],
                              })
                            }
                            onFocus={() =>
                              n > 0 &&
                              setHoveredCell({
                                co,
                                col,
                                display: cell?.raw || String(n),
                                tags: cell?.lo_pi_tags || [],
                              })
                            }
                            onMouseLeave={() => setHoveredCell(null)}
                            aria-label={`${co} to ${col}: ${n > 0 ? `${cell?.raw} mapped learning outcomes` : "no mapping"}`}
                            className="h-9 rounded-md border text-[11px] font-semibold tabular-nums cursor-pointer flex items-center justify-center transition-transform"
                            style={{
                              background:
                                n > 0
                                  ? `color-mix(in srgb, ${T.accent} ${mixPct}%, ${T.surface})`
                                  : T.surfaceSunken,
                              borderColor: n > 0 ? T.accentBorder : T.divider,
                              color:
                                n > 0
                                  ? mixPct >= 52
                                    ? T.textOnAccent
                                    : T.text
                                  : T.textMuted,
                            }}
                          >
                            {n > 0 ? cell?.raw : "—"}
                          </button>
                        );
                      })}

                      <div className="h-9 flex items-center justify-center" aria-hidden="true">
                        <div className="w-px h-6" style={{ background: T.divider }} />
                      </div>

                      {matrix.pso_cols.map((col) => {
                        const cell = cellLookup.get(`${co}|${col}`);
                        const n = cell?.n || 0;
                        const mixPct = n > 0 ? Math.min(80, Math.max(18, Math.round((cell?.ratio || 0.25) * 90))) : 0;
                        return (
                          <button
                            key={col}
                            type="button"
                            onClick={() => onSelectCo(isRowSelected ? null : co)}
                            onMouseEnter={() =>
                              n > 0 &&
                              setHoveredCell({
                                co,
                                col,
                                display: cell?.raw || String(n),
                                tags: cell?.lo_pi_tags || [],
                              })
                            }
                            onFocus={() =>
                              n > 0 &&
                              setHoveredCell({
                                co,
                                col,
                                display: cell?.raw || String(n),
                                tags: cell?.lo_pi_tags || [],
                              })
                            }
                            onMouseLeave={() => setHoveredCell(null)}
                            aria-label={`${co} to ${col}: ${n > 0 ? `${cell?.raw} mapped learning outcomes` : "no mapping"}`}
                            className="h-9 rounded-md border text-[11px] font-semibold tabular-nums cursor-pointer flex items-center justify-center"
                            style={{
                              background:
                                n > 0
                                  ? `color-mix(in srgb, ${T.status.info.text} ${mixPct}%, ${T.surface})`
                                  : T.surfaceSunken,
                              borderColor: n > 0 ? T.status.info.border : T.divider,
                              color:
                                n > 0
                                  ? mixPct >= 52
                                    ? T.textOnAccent
                                    : T.text
                                  : T.textMuted,
                            }}
                          >
                            {n > 0 ? cell?.raw : "—"}
                          </button>
                        );
                      })}
                    </div>
                  );
                })}
              </div>
            </div>
          </div>

          {/* Color scale + meaning legend (never color alone) */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs pt-1" style={{ color: T.textMuted }}>
            <div className="flex items-center gap-2">
              <span>Low share</span>
              <div className="flex items-center gap-1" aria-hidden="true">
                {[20, 40, 62, 82].map((pct) => (
                  <span
                    key={pct}
                    className="w-5 h-3 rounded-sm border"
                    style={{
                      background: `color-mix(in srgb, ${T.accent} ${pct}%, ${T.surface})`,
                      borderColor: T.border,
                    }}
                  />
                ))}
              </div>
              <span>High share of {matrix.total_los || "N"} LOs</span>
            </div>
            <span>Verbatim values sourced directly from AAP / Detailed Syllabus CO-PO matrix</span>
          </div>
        </div>
      ) : (
        /* Interactive CO -> PO/PSO Flow Ribbon SVG */
        <div className="overflow-x-auto">
          <svg
            viewBox={`0 0 ${flowLayout.svgW} ${flowLayout.svgH}`}
            className="w-full min-w-[600px] h-auto"
            role="img"
            aria-label="CO to PO and PSO mapping flow diagram"
          >
            {flowLayout.curves.map((c, idx) => {
              const active = !selectedCo || selectedCo === c.source;
              const isPso = c.target.startsWith("PSO");
              return (
                <path
                  key={`${c.source}-${c.target}-${idx}`}
                  d={c.path}
                  fill="none"
                  stroke={isPso ? T.status.info.text : T.accent}
                  strokeWidth={c.strokeW}
                  strokeOpacity={active ? 0.55 : 0.1}
                >
                  <title>{`${c.source} → ${c.target}: ${c.raw}`}</title>
                </path>
              );
            })}

            {flowLayout.sources.map((src) => {
              const pos = flowLayout.srcPositions.get(src)!;
              const active = !selectedCo || selectedCo === src;
              return (
                <g
                  key={src}
                  className="cursor-pointer"
                  onClick={() => onSelectCo(selectedCo === src ? null : src)}
                >
                  <rect
                    x={flowLayout.leftX}
                    y={pos.y}
                    width={flowLayout.nodeW}
                    height={pos.h}
                    rx={4}
                    fill={T.accent}
                    fillOpacity={active ? 0.95 : 0.3}
                  />
                  <text
                    x={flowLayout.leftX - 8}
                    y={pos.y + pos.h / 2 + 4}
                    textAnchor="end"
                    fontSize="12"
                    fontWeight="700"
                    fill={active ? T.text : T.textMuted}
                  >
                    {src} ({bloomShort(matrix.co_blooms[src]) || "CO"})
                  </text>
                </g>
              );
            })}

            {flowLayout.targets.map((tgt) => {
              const pos = flowLayout.tgtPositions.get(tgt)!;
              const isPso = tgt.startsWith("PSO");
              return (
                <g key={tgt}>
                  <rect
                    x={flowLayout.rightX}
                    y={pos.y}
                    width={flowLayout.nodeW}
                    height={pos.h}
                    rx={4}
                    fill={isPso ? T.status.info.text : T.status.success.text}
                    fillOpacity={0.9}
                  />
                  <text
                    x={flowLayout.rightX + flowLayout.nodeW + 8}
                    y={pos.y + pos.h / 2 + 4}
                    textAnchor="start"
                    fontSize="12"
                    fontWeight="600"
                    fill={T.text}
                  >
                    {tgt}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      )}
    </AnalyticsChartCard>
  );
}
