import { useState } from "react";
import { Plus, Trash2, Save, Loader2, ChevronUp, ChevronDown, AlertTriangle } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { CurriculumMappingEditor } from "./CurriculumMappingEditor";

type Theme = ReturnType<typeof useTheme>;

const BLOOMS = ["remember", "understand", "apply", "analyze", "evaluate", "create"];

const SUBFIELD_SCHEMAS: Record<string, string[]> = {
  prerequisites: ["code", "course_name", "semester", "topics"],
  future_courses: ["code", "course_name", "semester"],
  real_life_scenarios: ["scenario", "concept"],
  textbooks: ["title", "authors", "publisher", "edition", "modules", "url", "available_in_library"],
  reference_books: ["title", "authors", "publisher", "edition", "modules", "url", "available_in_library"],
  ebooks: ["title", "authors", "publisher", "edition", "modules", "url", "available_in_library"],
  research_papers: ["paper_name", "authors", "published_date", "journal", "problem_statement", "url"],
  problem_statements: ["statement"],
  companies: ["name", "url", "student_internship", "student_placement", "faculty_internship"],
  guest_speakers: ["name", "designation", "company", "url"],
  technical_competitions: ["name", "relevance", "organized_by", "date", "url"],
  faculty_top_schools: ["university", "course_name", "faculty", "url"],
  top_university_courses: ["university", "course_name", "faculty", "date_of_delivery", "remarks", "url"],
  certifications: ["course", "agency", "hours", "introductory", "advanced", "done_on", "proposed_on", "remarks", "url"],
  refresher_training: ["course", "agency", "done_on", "proposed_on", "remarks", "url"],
  best_practices: ["item", "univ_1", "univ_2", "univ_3"],
  web_links: ["title", "url", "modules"],
  mooc_courses: ["title", "conducted_by", "duration", "certificate", "url"],
  activity_comparisons: ["university", "course_name", "activity", "evidence_quote", "url", "relevance", "suggested_implementation"],
  office_hours: ["division", "day", "time", "venue"],
};

function isStringArray(v: unknown): v is string[] {
  return Array.isArray(v) && v.length > 0 && v.every((x) => typeof x === "string");
}
function isEmptyArrayForSchema(key: string, v: unknown): boolean {
  return Array.isArray(v) && v.length === 0 && (key in SUBFIELD_SCHEMAS || key.endsWith("s"));
}
function isCOArray(v: unknown): v is Array<Record<string, any>> {
  return Array.isArray(v) && v.length > 0 && v.every((x) => x && typeof x === "object" && "co_id" in x && "statement" in x);
}
function isMappingArray(v: unknown): v is Array<Record<string, any>> {
  return Array.isArray(v) && v.length > 0 && v.every((x) => x && typeof x === "object" && "co_id" in x && x.mappings && typeof x.mappings === "object");
}
function isObjectArray(v: unknown): v is Array<Record<string, any>> {
  return Array.isArray(v) && v.length > 0 && v.every((x) => x && typeof x === "object" && !Array.isArray(x));
}
function isPlainObject(v: unknown): v is Record<string, any> {
  return v !== null && typeof v === "object" && !Array.isArray(v);
}
function humanize(key: string): string {
  return key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
function isFacultyOnly(v: unknown): boolean {
  if (typeof v !== "string") return false;
  const s = v.trim().toLowerCase();
  return (
    s === "--" ||
    s === "-" ||
    s.startsWith("faculty to enter") ||
    s.startsWith("faculty to confirm") ||
    s.startsWith("faculty to add") ||
    s === "not found in marking scheme"
  );
}

function isMissing(v: unknown): boolean {
  if (v === null || v === undefined) return true;
  if (typeof v === "string") {
    if (isFacultyOnly(v)) return false;
    return !v.trim() || v.trim().toUpperCase() === "NA";
  }
  return false;
}

function moveRow<T>(arr: T[], from: number, to: number): T[] {
  if (to < 0 || to >= arr.length) return arr;
  const copy = [...arr];
  const [item] = copy.splice(from, 1);
  copy.splice(to, 0, item);
  return copy;
}

function mappingColumns(rows: Array<Record<string, any>>): string[] {
  const found = new Set<string>();
  rows.forEach((r) => Object.keys(r.mappings ?? {}).forEach((k) => found.add(k)));
  return [...found].sort((a, b) => {
    const na = parseInt(a.replace(/\D/g, ""), 10) || 999;
    const nb = parseInt(b.replace(/\D/g, ""), 10) || 999;
    return na - nb;
  });
}

const inputStyle = (T: Theme, isErr: boolean = false): React.CSSProperties => ({
  background: T.inputBg,
  border: `1px solid ${isErr ? T.status.warning.border : T.inputBorder}`,
  borderRadius: 6,
  color: T.inputColor,
  padding: "6px 8px",
  fontSize: 13,
  width: "100%",
});

const thStyle = (T: Theme): React.CSSProperties => ({
  background: T.surfaceRaised,
  color: T.text,
  padding: "8px 10px",
  fontSize: 12,
  fontWeight: 600,
  textAlign: "left",
  borderBottom: `1px solid ${T.border}`,
});
const tdStyle: React.CSSProperties = { padding: "4px 6px", verticalAlign: "top" };

function RowActions({
  onMoveUp,
  onMoveDown,
  onRemove,
  canMoveUp,
  canMoveDown,
  T,
}: {
  onMoveUp: () => void;
  onMoveDown: () => void;
  onRemove: () => void;
  canMoveUp: boolean;
  canMoveDown: boolean;
  T: Theme;
}) {
  return (
    <div className="flex items-center gap-1 justify-end">
      <button
        type="button"
        onClick={onMoveUp}
        disabled={!canMoveUp}
        style={{ color: canMoveUp ? T.textSecondary : T.textMuted, opacity: canMoveUp ? 1 : 0.25 }}
        title="Move Up"
        className="p-1 rounded transition-colors"
      >
        <ChevronUp className="w-3.5 h-3.5" />
      </button>
      <button
        type="button"
        onClick={onMoveDown}
        disabled={!canMoveDown}
        style={{ color: canMoveDown ? T.textSecondary : T.textMuted, opacity: canMoveDown ? 1 : 0.25 }}
        title="Move Down"
        className="p-1 rounded transition-colors"
      >
        <ChevronDown className="w-3.5 h-3.5" />
      </button>
      <button
        type="button"
        onClick={onRemove}
        style={{ color: T.status.danger.text }}
        title="Remove"
        className="p-1 rounded transition-colors"
      >
        <Trash2 className="w-3.5 h-3.5" />
      </button>
    </div>
  );
}

function MissingBadge() {
  const T = useTheme();
  return (
    <span
      className="inline-flex items-center gap-1 text-[10px] font-semibold px-1.5 py-0.5 rounded ml-1 border"
      style={{ background: T.status.warning.bg, color: T.status.warning.text, borderColor: T.status.warning.border }}
      title="Value is missing or NA"
    >
      <AlertTriangle className="w-2.5 h-2.5" /> NA
    </span>
  );
}

function FacultyOnlyBadge() {
  const T = useTheme();
  return (
    <span
      className="inline-flex items-center gap-1 text-[10px] font-medium px-1.5 py-0.5 rounded ml-1 border"
      style={{ background: T.status.info.bg, color: T.textAccent, borderColor: T.accentBorder }}
      title="Faculty-only or unverifiable placeholder (--)"
    >
      Faculty-only
    </span>
  );
}

interface SectionEditorProps {
  sectionKey: string;
  content: unknown;
  forceRaw: boolean;
  saving: boolean;
  onSave: (content: unknown) => void;
  courseId?: string;
  onReload?: () => void;
}

export function SectionEditor({
  sectionKey,
  content,
  forceRaw,
  saving,
  onSave,
  courseId,
  onReload,
}: SectionEditorProps) {
  const T = useTheme();
  const thStyle: React.CSSProperties = {
    background: T.surfaceRaised,
    color: T.text,
    padding: "8px 10px",
    fontSize: 12,
    fontWeight: 600,
    textAlign: "left",
    borderBottom: `1px solid ${T.border}`,
  };
  const [draft, setDraft] = useState<any>(() => structuredClone(content ?? null));
  const [rawText, setRawText] = useState<string>(() => JSON.stringify(content ?? null, null, 2));
  const [rawError, setRawError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);

  const markDirty = (next: any) => {
    setDraft(next);
    setDirty(true);
    setRawText(JSON.stringify(next, null, 2));
  };

  const handleSaveClick = () => {
    if (forceRaw) {
      try {
        const parsed = JSON.parse(rawText);
        setRawError(null);
        onSave(parsed);
        setDirty(false);
      } catch {
        setRawError("This isn't valid JSON. Fix the syntax before saving.");
      }
      return;
    }
    onSave(draft);
    setDirty(false);
  };

  const SaveBar = (
    <div className="flex items-center justify-between mt-4 pt-3 border-t" style={{ borderColor: T.divider }}>
      <span className="text-xs font-medium" style={{ color: dirty ? T.status.warning.text : T.textMuted }}>
        {dirty ? "• Unsaved changes (click Save to persist)" : "All changes saved"}
      </span>
      <button
        type="button"
        onClick={handleSaveClick}
        disabled={saving || !dirty}
        className="flex items-center gap-1.5 text-xs px-4 py-2 rounded-lg font-medium transition-all shadow-sm"
        style={{
          background: dirty ? T.accent : T.surfaceSunken,
          color: dirty ? T.textOnAccent : T.textMuted,
          cursor: dirty ? "pointer" : "default",
          border: `1px solid ${dirty ? T.accentBorder : T.border}`,
        }}
      >
        {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
        Save changes
      </button>
    </div>
  );

  // -------------------- RAW JSON MODE --------------------
  if (forceRaw) {
    return (
      <div className="flex-1 flex flex-col overflow-hidden">
        <textarea
          value={rawText}
          onChange={(e) => {
            setRawText(e.target.value);
            setDirty(true);
            setRawError(null);
          }}
          className="flex-1 rounded-xl border p-4 text-xs font-mono overflow-auto"
          style={{ background: T.inputBg, borderColor: T.divider, color: T.textSecondary, lineHeight: 1.7, resize: "none" }}
          spellCheck={false}
        />
        {rawError && <p className="text-xs mt-2" style={{ color: T.status.danger.text }}>{rawError}</p>}
        {SaveBar}
      </div>
    );
  }

  // -------------------- CURRICULUM MAPPING EVIDENCE CHAIN --------------------
  if (!forceRaw && (sectionKey === "curriculum_mapping" || (draft && typeof draft === "object" && "chain" in draft && "derived" in draft))) {
    return (
      <CurriculumMappingEditor
        courseId={courseId || ""}
        content={draft}
        saving={saving}
        onSave={onSave}
        onReload={onReload}
      />
    );
  }

  // -------------------- STRING LIST --------------------
  if (isStringArray(draft)) {
    const items = draft as string[];
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        <div className="space-y-2">
          {items.map((line, i) => (
            <div key={i} className="flex items-start gap-2">
              <div className="flex-1 relative">
                <textarea
                  value={line}
                  onChange={(e) => {
                    const next = [...items];
                    next[i] = e.target.value;
                    markDirty(next);
                  }}
                  rows={2}
                  style={inputStyle(T, isMissing(line))}
                />
                {isMissing(line) && (
                  <div className="absolute top-2 right-2">
                    <MissingBadge />
                  </div>
                )}
              </div>
              <RowActions
                T={T}
                canMoveUp={i > 0}
                canMoveDown={i < items.length - 1}
                onMoveUp={() => markDirty(moveRow(items, i, i - 1))}
                onMoveDown={() => markDirty(moveRow(items, i, i + 1))}
                onRemove={() => markDirty(items.filter((_, idx) => idx !== i))}
              />
            </div>
          ))}
        </div>
        <button
          type="button"
          onClick={() => markDirty([...items, ""])}
          className="flex items-center gap-1.5 text-xs mt-3 px-3 py-1.5 rounded-lg border w-fit"
          style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
        >
          <Plus className="w-3.5 h-3.5" /> Add item
        </button>
        {SaveBar}
      </div>
    );
  }

  // -------------------- COURSE OUTCOMES --------------------
  if (isCOArray(draft)) {
    const rows = draft as Array<Record<string, any>>;
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        <table className="w-full border-collapse text-sm" style={{ border: `1px solid ${T.divider}` }}>
          <thead>
            <tr>
              <th style={thStyle}>CO No.</th>
              <th style={thStyle}>Statement</th>
              <th style={thStyle}>Bloom's Level</th>
              <th style={{ ...thStyle, width: 85, textAlign: "right" }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderBottom: `1px solid ${T.divider}` }}>
                <td style={{ ...tdStyle, width: 90 }}>
                  <input
                    value={row.co_id ?? ""}
                    onChange={(e) => {
                      const next = [...rows];
                      next[i] = { ...next[i], co_id: e.target.value };
                      markDirty(next);
                    }}
                    style={inputStyle(T, isMissing(row.co_id))}
                  />
                </td>
                <td style={tdStyle}>
                  <div className="relative">
                    <textarea
                      value={row.statement ?? ""}
                      rows={2}
                      onChange={(e) => {
                        const next = [...rows];
                        next[i] = { ...next[i], statement: e.target.value };
                        markDirty(next);
                      }}
                      style={inputStyle(T, isMissing(row.statement))}
                    />
                    {isMissing(row.statement) && (
                      <div className="absolute top-2 right-2">
                        <MissingBadge />
                      </div>
                    )}
                  </div>
                </td>
                <td style={{ ...tdStyle, width: 140 }}>
                  <select
                    value={row.blooms_level ?? ""}
                    onChange={(e) => {
                      const next = [...rows];
                      next[i] = { ...next[i], blooms_level: e.target.value || null };
                      markDirty(next);
                    }}
                    style={inputStyle(T)}
                  >
                    <option value="">-</option>
                    {BLOOMS.map((b) => <option key={b} value={b}>{b}</option>)}
                  </select>
                </td>
                <td style={{ ...tdStyle, width: 85 }}>
                  <RowActions
                    T={T}
                    canMoveUp={i > 0}
                    canMoveDown={i < rows.length - 1}
                    onMoveUp={() => markDirty(moveRow(rows, i, i - 1))}
                    onMoveDown={() => markDirty(moveRow(rows, i, i + 1))}
                    onRemove={() => markDirty(rows.filter((_, idx) => idx !== i))}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button
          type="button"
          onClick={() => markDirty([...rows, { co_id: `CO${rows.length + 1}`, statement: "", blooms_level: "apply" }])}
          className="flex items-center gap-1.5 text-xs mt-3 px-3 py-1.5 rounded-lg border w-fit"
          style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
        >
          <Plus className="w-3.5 h-3.5" /> Add outcome
        </button>
        {SaveBar}
      </div>
    );
  }

  // -------------------- CO-PO / CO-PSO MAPPING --------------------
  if (isMappingArray(draft)) {
    const rows = draft as Array<Record<string, any>>;
    const cols = mappingColumns(rows);
    const hasMissingData =
      rows.length === 0 ||
      rows.some(
        (r) =>
          !r.mappings ||
          Object.keys(r.mappings).length === 0 ||
          cols.some(
            (c) =>
              r.mappings[c] === undefined ||
              r.mappings[c] === null ||
              r.mappings[c] === "" ||
              r.mappings[c] === "-"
          )
      );
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        {hasMissingData && (
          <div
            className="flex items-center gap-2 p-3 mb-3 rounded-lg border text-xs font-medium"
            style={{
              background: T.status.warning.bg,
              color: T.status.warning.text,
              borderColor: T.status.warning.border,
            }}
          >
            <AlertTriangle className="w-4 h-4 flex-shrink-0" />
            <span>Missing data: Unmapped cells will output as &quot;-&quot; in generated documents. Fill values or leave unmapped.</span>
          </div>
        )}
        <table className="w-full border-collapse text-sm" style={{ border: `1px solid ${T.divider}` }}>
          <thead>
            <tr>
              <th style={thStyle}>CO</th>
              {cols.map((c) => <th key={c} style={{ ...thStyle, width: 60, textAlign: "center" }}>{c}</th>)}
              <th style={{ ...thStyle, width: 85, textAlign: "right" }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderBottom: `1px solid ${T.divider}` }}>
                <td style={{ ...tdStyle, fontWeight: 600, color: T.textPrimary }}>{row.co_id}</td>
                {cols.map((c) => (
                  <td key={c} style={tdStyle}>
                    <input
                      type="number"
                      value={row.mappings?.[c] ?? ""}
                      onChange={(e) => {
                        const next = [...rows];
                        const mappings = { ...(next[i].mappings ?? {}) };
                        if (e.target.value === "") delete mappings[c];
                        else mappings[c] = Number(e.target.value);
                        next[i] = { ...next[i], mappings };
                        markDirty(next);
                      }}
                      style={{ ...inputStyle(T), textAlign: "center" }}
                    />
                  </td>
                ))}
                <td style={{ ...tdStyle, width: 85 }}>
                  <RowActions
                    T={T}
                    canMoveUp={i > 0}
                    canMoveDown={i < rows.length - 1}
                    onMoveUp={() => markDirty(moveRow(rows, i, i - 1))}
                    onMoveDown={() => markDirty(moveRow(rows, i, i + 1))}
                    onRemove={() => markDirty(rows.filter((_, idx) => idx !== i))}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {SaveBar}
      </div>
    );
  }

  // -------------------- GENERIC OBJECT-ARRAY TABLE --------------------
  if (isObjectArray(draft)) {
    const rows = draft as Array<Record<string, any>>;
    const keys = Object.keys(rows[0] || {}).slice(0, 8);
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        <table className="w-full border-collapse text-sm" style={{ border: `1px solid ${T.divider}` }}>
          <thead>
            <tr>
              {keys.map((k) => <th key={k} style={thStyle}>{humanize(k)}</th>)}
              <th style={{ ...thStyle, width: 85, textAlign: "right" }}>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderBottom: `1px solid ${T.divider}` }}>
                {keys.map((k) => {
                  const val = row[k];
                  const missing = isMissing(val);
                  const facOnly = isFacultyOnly(val);
                  return (
                    <td key={k} style={tdStyle}>
                      <div className="relative">
                        <textarea
                          value={typeof val === "object" ? JSON.stringify(val) : String(val ?? "")}
                          rows={typeof val === "string" && val.length > 50 ? 2 : 1}
                          onChange={(e) => {
                            const next = [...rows];
                            const original = row[k];
                            const value: any = typeof original === "number" && !isNaN(Number(e.target.value))
                              ? Number(e.target.value)
                              : typeof original === "boolean"
                              ? e.target.value === "true"
                              : e.target.value;
                            next[i] = { ...next[i], [k]: value };
                            markDirty(next);
                          }}
                          style={inputStyle(T, missing)}
                        />
                        {missing && (
                          <div className="absolute top-1 right-1">
                            <MissingBadge />
                          </div>
                        )}
                        {!missing && facOnly && (
                          <div className="absolute top-1 right-1">
                            <FacultyOnlyBadge />
                          </div>
                        )}
                      </div>
                    </td>
                  );
                })}
                <td style={{ ...tdStyle, width: 85 }}>
                  <RowActions
                    T={T}
                    canMoveUp={i > 0}
                    canMoveDown={i < rows.length - 1}
                    onMoveUp={() => markDirty(moveRow(rows, i, i - 1))}
                    onMoveDown={() => markDirty(moveRow(rows, i, i + 1))}
                    onRemove={() => markDirty(rows.filter((_, idx) => idx !== i))}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button
          type="button"
          onClick={() => {
            const blank = Object.fromEntries(keys.map((k) => [k, ""]));
            markDirty([...rows, blank]);
          }}
          className="flex items-center gap-1.5 text-xs mt-3 px-3 py-1.5 rounded-lg border w-fit"
          style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
        >
          <Plus className="w-3.5 h-3.5" /> Add row
        </button>
        {SaveBar}
      </div>
    );
  }

  // -------------------- PLAIN OBJECT WITH NESTED FIELDS --------------------
  if (isPlainObject(draft)) {
    const entries = Object.entries(draft);
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        <div className="space-y-4">
          {entries.map(([k, v]) => {
            if (isObjectArray(v) || isEmptyArrayForSchema(k, v)) {
              const subRows = (Array.isArray(v) ? v : []) as Array<Record<string, any>>;
              const subKeys = subRows.length > 0
                ? Object.keys(subRows[0] || {}).filter((sk) => sk !== "univ_headers").slice(0, 9)
                : (SUBFIELD_SCHEMAS[k] ?? ["title", "url"]);
              return (
                <div key={k} className="p-3 rounded-lg border" style={{ borderColor: T.divider, background: T.pageBg }}>
                  <div className="flex items-center justify-between mb-2">
                    <h4 className="text-xs font-semibold" style={{ color: T.textPrimary }}>{humanize(k)}</h4>
                    <button
                      type="button"
                      onClick={() => {
                        const blank = Object.fromEntries(subKeys.map((sk) => [sk, ""]));
                        markDirty({ ...draft, [k]: [...subRows, blank] });
                      }}
                      className="text-xs flex items-center gap-1 px-2 py-1 rounded border"
                      style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                    >
                      <Plus className="w-3 h-3" /> Add row
                    </button>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full border-collapse text-xs" style={{ border: `1px solid ${T.divider}` }}>
                      <thead>
                        <tr>
                          {subKeys.map((sk) => <th key={sk} style={thStyle}>{humanize(sk)}</th>)}
                          <th style={{ ...thStyle, width: 85, textAlign: "right" }}>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {subRows.length === 0 ? (
                          <tr>
                            <td colSpan={subKeys.length + 1} className="p-3 text-center text-xs" style={{ color: T.textMuted }}>
                              No rows yet. Click &quot;Add row&quot; to create one.
                            </td>
                          </tr>
                        ) : (
                          subRows.map((sRow, sIdx) => (
                            <tr key={sIdx} style={{ borderBottom: `1px solid ${T.divider}` }}>
                              {subKeys.map((sk) => {
                                const rawVal = sRow[sk];
                                const strVal = typeof rawVal === "object" && rawVal !== null ? JSON.stringify(rawVal) : String(rawVal ?? "");
                                return (
                                  <td key={sk} style={tdStyle}>
                                    <input
                                      value={strVal}
                                      onChange={(e) => {
                                        const updated = [...subRows];
                                        let nextVal: any = e.target.value;
                                        if (typeof rawVal === "object" && rawVal !== null) {
                                          try {
                                            nextVal = JSON.parse(e.target.value);
                                          } catch {
                                            nextVal = e.target.value;
                                          }
                                        }
                                        updated[sIdx] = { ...updated[sIdx], [sk]: nextVal };
                                        markDirty({ ...draft, [k]: updated });
                                      }}
                                      style={inputStyle(T, isMissing(rawVal))}
                                    />
                                  </td>
                                );
                              })}
                              <td style={{ ...tdStyle, width: 85 }}>
                                <RowActions
                                  T={T}
                                  canMoveUp={sIdx > 0}
                                  canMoveDown={sIdx < subRows.length - 1}
                                  onMoveUp={() => markDirty({ ...draft, [k]: moveRow(subRows, sIdx, sIdx - 1) })}
                                  onMoveDown={() => markDirty({ ...draft, [k]: moveRow(subRows, sIdx, sIdx + 1) })}
                                  onRemove={() => markDirty({ ...draft, [k]: subRows.filter((_, idx) => idx !== sIdx) })}
                                />
                              </td>
                            </tr>
                          ))
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              );
            }

            if (isStringArray(v)) {
              const strList = v as string[];
              return (
                <div key={k} className="p-3 rounded-lg border" style={{ borderColor: T.divider, background: T.pageBg }}>
                  <div className="flex items-center justify-between mb-2">
                    <h4 className="text-xs font-semibold" style={{ color: T.textPrimary }}>{humanize(k)}</h4>
                    <button
                      type="button"
                      onClick={() => markDirty({ ...draft, [k]: [...strList, ""] })}
                      className="text-xs flex items-center gap-1 px-2 py-1 rounded border"
                      style={{ borderColor: T.border, color: T.textAccent, background: T.surfaceSunken }}
                    >
                      <Plus className="w-3 h-3" /> Add item
                    </button>
                  </div>
                  <div className="space-y-1.5">
                    {strList.map((itemStr, sIdx) => (
                      <div key={sIdx} className="flex items-center gap-2">
                        <input
                          value={itemStr}
                          onChange={(e) => {
                            const updated = [...strList];
                            updated[sIdx] = e.target.value;
                            markDirty({ ...draft, [k]: updated });
                          }}
                          style={inputStyle(T, isMissing(itemStr))}
                        />
                        <RowActions
                          T={T}
                          canMoveUp={sIdx > 0}
                          canMoveDown={sIdx < strList.length - 1}
                          onMoveUp={() => markDirty({ ...draft, [k]: moveRow(strList, sIdx, sIdx - 1) })}
                          onMoveDown={() => markDirty({ ...draft, [k]: moveRow(strList, sIdx, sIdx + 1) })}
                          onRemove={() => markDirty({ ...draft, [k]: strList.filter((_, idx) => idx !== sIdx) })}
                        />
                      </div>
                    ))}
                  </div>
                </div>
              );
            }

            const missing = isMissing(v);
            const facOnly = isFacultyOnly(v);
            return (
              <div key={k} className="space-y-1">
                <div className="flex items-center justify-between">
                  <label className="text-xs font-medium" style={{ color: T.textPrimary }}>
                    {humanize(k)}
                    {missing && <MissingBadge />}
                    {!missing && facOnly && <FacultyOnlyBadge />}
                  </label>
                </div>
                {typeof v === "string" && v.length > 80 ? (
                  <textarea
                    value={v}
                    rows={3}
                    onChange={(e) => markDirty({ ...draft, [k]: e.target.value })}
                    style={inputStyle(T, missing)}
                  />
                ) : (
                  <input
                    value={typeof v === "object" ? JSON.stringify(v) : String(v ?? "")}
                    onChange={(e) => markDirty({ ...draft, [k]: e.target.value })}
                    style={inputStyle(T, missing)}
                  />
                )}
              </div>
            );
          })}
        </div>
        {SaveBar}
      </div>
    );
  }

  // -------------------- FALLBACK --------------------
  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      <textarea
        value={rawText}
        onChange={(e) => {
          setRawText(e.target.value);
          setDirty(true);
          setRawError(null);
        }}
        className="flex-1 rounded-xl border p-4 text-xs font-mono overflow-auto"
        style={{ background: T.inputBg, borderColor: T.divider, color: T.textSecondary, resize: "none" }}
        spellCheck={false}
      />
      {rawError && <p className="text-xs mt-2" style={{ color: T.status.danger.text }}>{rawError}</p>}
      {SaveBar}
    </div>
  );
}