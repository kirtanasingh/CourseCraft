import { useId, useRef, useState, type ReactNode } from "react";
import { motion, useReducedMotion } from "framer-motion";
import { BarChart3, Download, FileSpreadsheet, FilterX, Info, Table2 } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { MOTION_DURATION } from "../../lib/motion";

export type CsvColumn = {
  key: string;
  label: string;
};

export interface AnalyticsChartCardProps {
  id?: string;
  title: string;
  headline: string;
  howToRead: string;
  badge?: ReactNode;
  extraControls?: ReactNode;
  activeFilterLabel?: string | null;
  onClearFilter?: () => void;
  csvFilename?: string;
  csvColumns?: CsvColumn[];
  csvRows?: Array<Record<string, string | number | null | undefined>>;
  tableCaption?: string;
  tableEmptyText?: string;
  children: ReactNode;
  className?: string;
}

function escapeCsvCell(val: unknown): string {
  const s = val == null ? "" : String(val);
  if (/[",\n\r]/.test(s)) {
    return `"${s.replace(/"/g, '""')}"`;
  }
  return s;
}

export function AnalyticsChartCard({
  id,
  title,
  headline,
  howToRead,
  badge,
  extraControls,
  activeFilterLabel,
  onClearFilter,
  csvFilename = "analytics-export.csv",
  csvColumns = [],
  csvRows = [],
  tableCaption,
  tableEmptyText = "No underlying records available for tabular view.",
  children,
  className = "",
}: AnalyticsChartCardProps) {
  const T = useTheme();
  const shouldReduceMotion = useReducedMotion();
  const [viewMode, setViewMode] = useState<"chart" | "table">("chart");
  const bodyRef = useRef<HTMLDivElement>(null);
  const headingId = useId();

  const handleExportCsv = () => {
    if (!csvColumns.length) return;
    const headerLine = csvColumns.map((c) => escapeCsvCell(c.label)).join(",");
    const dataLines = csvRows.map((row) =>
      csvColumns.map((c) => escapeCsvCell(row[c.key])).join(",")
    );
    const blob = new Blob([`${headerLine}\n${dataLines.join("\n")}`], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = csvFilename.endsWith(".csv") ? csvFilename : `${csvFilename}.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handleExportPng = () => {
    const container = bodyRef.current;
    const baseName = csvFilename.replace(/\.csv$/i, "");
    const width = Math.max(780, container?.clientWidth || 780);
    const height = Math.max(360, (container?.clientHeight || 300) + 110);

    const canvas = document.createElement("canvas");
    const scale = 2;
    canvas.width = width * scale;
    canvas.height = height * scale;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    ctx.scale(scale, scale);
    ctx.fillStyle = T.surface;
    ctx.fillRect(0, 0, width, height);

    // Header band with title & headline
    ctx.fillStyle = T.text;
    ctx.font = "600 16px system-ui, -apple-system, sans-serif";
    ctx.fillText(title, 24, 34, width - 48);

    ctx.fillStyle = T.textSecondary;
    ctx.font = "400 13px system-ui, -apple-system, sans-serif";
    ctx.fillText(headline, 24, 58, width - 48);

    const svgEl = container?.querySelector("svg");
    if (svgEl) {
      const cloned = svgEl.cloneNode(true) as SVGSVGElement;
      const rect = svgEl.getBoundingClientRect();
      const svgW = Math.max(320, Math.round(rect.width || width - 48));
      const svgH = Math.max(200, Math.round(rect.height || 260));
      cloned.setAttribute("width", String(svgW));
      cloned.setAttribute("height", String(svgH));
      // Resolve CSS variables in SVG so standalone serialization preserves colours
      const computed = getComputedStyle(document.documentElement);
      let rawSvg = new XMLSerializer().serializeToString(cloned);
      rawSvg = rawSvg.replace(/var\((--[a-zA-Z0-9_-]+)\)/g, (_, vName) => {
        const val = computed.getPropertyValue(vName).trim();
        return val || T.accent;
      });
      const img = new Image();
      const svgBlob = new Blob([rawSvg], { type: "image/svg+xml;charset=utf-8" });
      const svgUrl = URL.createObjectURL(svgBlob);
      img.onload = () => {
        ctx.drawImage(img, 24, 78, Math.min(width - 48, svgW), Math.min(height - 96, svgH));
        URL.revokeObjectURL(svgUrl);
        canvas.toBlob((pngBlob) => {
          if (!pngBlob) return;
          const dlUrl = URL.createObjectURL(pngBlob);
          const a = document.createElement("a");
          a.href = dlUrl;
          a.download = `${baseName}.png`;
          document.body.appendChild(a);
          a.click();
          a.remove();
          URL.revokeObjectURL(dlUrl);
        }, "image/png");
      };
      img.onerror = () => {
        URL.revokeObjectURL(svgUrl);
      };
      img.src = svgUrl;
      return;
    }

    // Tabular / custom DOM fallback when no primary SVG is visible
    ctx.fillStyle = T.border;
    ctx.fillRect(24, 72, width - 48, 1);
    ctx.fillStyle = T.textMuted;
    ctx.font = "400 12px system-ui, -apple-system, sans-serif";
    ctx.fillText(howToRead, 24, 94, width - 48);
    csvRows.slice(0, 10).forEach((row, idx) => {
      const line = csvColumns.map((c) => `${c.label}: ${row[c.key] ?? ""}`).join("  |  ");
      ctx.fillStyle = T.text;
      ctx.fillText(line.slice(0, 120), 24, 122 + idx * 20, width - 48);
    });
    canvas.toBlob((pngBlob) => {
      if (!pngBlob) return;
      const dlUrl = URL.createObjectURL(pngBlob);
      const a = document.createElement("a");
      a.href = dlUrl;
      a.download = `${baseName}.png`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(dlUrl);
    }, "image/png");
  };

  return (
    <motion.section
      id={id}
      aria-labelledby={headingId}
      initial={shouldReduceMotion ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: shouldReduceMotion ? 0 : MOTION_DURATION.normal / 1000, ease: [0.22, 1, 0.36, 1] }}
      className={`rounded-xl border flex flex-col ${className}`}
      style={{
        background: T.surface,
        borderColor: T.border,
        color: T.text,
      }}
    >
      {/* Card Header */}
      <div
        className="px-5 pt-4 pb-3 border-b flex flex-col gap-2"
        style={{ borderColor: T.divider }}
      >
        <div className="flex flex-wrap items-start justify-between gap-2.5">
          <div className="min-w-[240px] flex-1 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2
                id={headingId}
                className="text-sm font-semibold tracking-tight leading-snug"
                style={{ color: T.text }}
              >
                {title}
              </h2>
              {badge}
              {activeFilterLabel && onClearFilter && (
                <button
                  type="button"
                  onClick={onClearFilter}
                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border cursor-pointer transition-colors"
                  style={{
                    background: T.status.info.bg,
                    borderColor: T.status.info.border,
                    color: T.status.info.text,
                  }}
                  title="Clear active cross-filter"
                >
                  <span>Filtered: {activeFilterLabel}</span>
                  <FilterX className="w-3 h-3" aria-hidden="true" />
                </button>
              )}
            </div>

            {/* Plain-language computed insight headline */}
            <p
              className="text-xs font-medium leading-relaxed"
              style={{ color: T.textAccent }}
            >
              {headline}
            </p>
          </div>

          {/* Card Action Strip */}
          <div className="flex flex-wrap items-center gap-1.5 shrink-0">
            {extraControls}

            <div
              className="inline-flex rounded-lg border p-0.5"
              style={{ background: T.surfaceSunken, borderColor: T.border }}
              role="group"
              aria-label={`View mode for ${title}`}
            >
              <button
                type="button"
                onClick={() => setViewMode("chart")}
                aria-pressed={viewMode === "chart"}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer transition-colors"
                style={{
                  background: viewMode === "chart" ? T.surface : "transparent",
                  color: viewMode === "chart" ? T.text : T.textMuted,
                }}
              >
                <BarChart3 className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Chart</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                aria-pressed={viewMode === "table"}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-md text-xs font-medium cursor-pointer transition-colors"
                style={{
                  background: viewMode === "table" ? T.surface : "transparent",
                  color: viewMode === "table" ? T.text : T.textMuted,
                }}
              >
                <Table2 className="w-3.5 h-3.5" aria-hidden="true" />
                <span>Table</span>
              </button>
            </div>

            {csvColumns.length > 0 && (
              <button
                type="button"
                onClick={handleExportCsv}
                aria-label={`Export CSV for ${title}`}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-xs font-medium cursor-pointer transition-colors"
                style={{
                  background: T.surfaceSunken,
                  borderColor: T.border,
                  color: T.textSecondary,
                }}
                title="Download CSV"
              >
                <FileSpreadsheet className="w-3.5 h-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">CSV</span>
              </button>
            )}

            <button
              type="button"
              onClick={handleExportPng}
              aria-label={`Export PNG for ${title}`}
              className="inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-xs font-medium cursor-pointer transition-colors"
              style={{
                background: T.surfaceSunken,
                borderColor: T.border,
                color: T.textSecondary,
              }}
              title="Download PNG image"
            >
              <Download className="w-3.5 h-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">PNG</span>
            </button>
          </div>
        </div>

        {/* One-line how-to-read caption */}
        <p
          className="text-xs flex items-center gap-1.5"
          style={{ color: T.textMuted }}
        >
          <Info className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
          <span>How to read: {howToRead}</span>
        </p>
      </div>

      {/* Card Body: Visual or Accessible Table Fallback */}
      <div ref={bodyRef} className="p-5 flex-1">
        {viewMode === "chart" ? (
          children
        ) : csvColumns.length > 0 && csvRows.length > 0 ? (
          <div className="overflow-x-auto max-h-96 overflow-y-auto rounded-lg border" style={{ borderColor: T.border }}>
            <table className="w-full text-left border-collapse text-xs">
              {tableCaption && <caption className="sr-only">{tableCaption}</caption>}
              <thead>
                <tr style={{ background: T.surfaceSunken, borderBottom: `1px solid ${T.border}` }}>
                  {csvColumns.map((col) => (
                    <th
                      key={col.key}
                      scope="col"
                      className="px-3 py-2 font-semibold whitespace-nowrap"
                      style={{ color: T.textSecondary }}
                    >
                      {col.label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {csvRows.map((row, idx) => (
                  <tr
                    key={idx}
                    style={{
                      borderBottom: idx < csvRows.length - 1 ? `1px solid ${T.divider}` : "none",
                      background: idx % 2 === 1 ? T.surfaceSunken : T.surface,
                    }}
                  >
                    {csvColumns.map((col, cIdx) => (
                      <td
                        key={col.key}
                        className={`px-3 py-2 whitespace-nowrap ${cIdx === 0 ? "font-medium" : "tabular-nums"}`}
                        style={{ color: cIdx === 0 ? T.text : T.textSecondary }}
                      >
                        {row[col.key] ?? "—"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div
            className="py-10 text-center text-xs rounded-lg border"
            style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
          >
            {tableEmptyText}
          </div>
        )}
      </div>
    </motion.section>
  );
}
