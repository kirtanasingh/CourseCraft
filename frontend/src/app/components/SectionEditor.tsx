import { useState } from "react";
import { Plus, Trash2, Save, Loader2 } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

type Theme = ReturnType<typeof useTheme>;

const BLOOMS = ["remember", "understand", "apply", "analyze", "evaluate", "create"];

function isStringArray(v: unknown): v is string[] {
  return Array.isArray(v) && v.every((x) => typeof x === "string");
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
function mappingColumns(rows: Array<Record<string, any>>): string[] {
  const found = new Set<string>();
  rows.forEach((r) => Object.keys(r.mappings ?? {}).forEach((k) => found.add(k)));
  return [...found].sort((a, b) => {
    const na = parseInt(a.replace(/\D/g, ""), 10) || 999;
    const nb = parseInt(b.replace(/\D/g, ""), 10) || 999;
    return na - nb;
  });
}

const inputStyle = (T: Theme): React.CSSProperties => ({
  background: T.inputBg,
  border: `1px solid ${T.inputBorder}`,
  borderRadius: 6,
  color: T.inputColor,
  padding: "6px 8px",
  fontSize: 13,
  width: "100%",
});

const thStyle: React.CSSProperties = {
  background: "#1F3864",
  color: "#fff",
  padding: "8px 10px",
  fontSize: 12,
  fontWeight: 600,
  textAlign: "left",
};
const tdStyle: React.CSSProperties = { padding: "4px 6px", verticalAlign: "top" };

function RowActions({ onRemove, T }: { onRemove: () => void; T: Theme }) {
  return (
    <button onClick={onRemove} style={{ color: "#F87171" }} title="Remove">
      <Trash2 className="w-3.5 h-3.5" />
    </button>
  );
}

interface SectionEditorProps {
  sectionKey: string;
  content: unknown;
  forceRaw: boolean;
  saving: boolean;
  onSave: (content: unknown) => void;
}

export function SectionEditor({ content, forceRaw, saving, onSave }: SectionEditorProps) {
  const T = useTheme();
  const [draft, setDraft] = useState<any>(() => structuredClone(content ?? null));
  const [rawText, setRawText] = useState<string>(() => JSON.stringify(content ?? null, null, 2));
  const [rawError, setRawError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);

  const markDirty = (next: any) => {
    setDraft(next);
    setDirty(true);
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
    <div className="flex items-center justify-between mt-4">
      <span className="text-xs" style={{ color: dirty ? "#F59E0B" : T.textMuted }}>
        {dirty ? "Unsaved changes" : "No changes"}
      </span>
      <button
        onClick={handleSaveClick}
        disabled={saving || !dirty}
        className="flex items-center gap-1.5 text-xs px-4 py-2 rounded-lg font-medium"
        style={{
          background: dirty ? "#4F46E5" : T.divider,
          color: dirty ? "#fff" : T.textMuted,
          cursor: dirty ? "pointer" : "default",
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
        {rawError && <p className="text-xs mt-2" style={{ color: "#F87171" }}>{rawError}</p>}
        {SaveBar}
      </div>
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
              <textarea
                value={line}
                onChange={(e) => {
                  const next = [...items];
                  next[i] = e.target.value;
                  markDirty(next);
                }}
                rows={2}
                style={inputStyle(T)}
              />
              <RowActions T={T} onRemove={() => markDirty(items.filter((_, idx) => idx !== i))} />
            </div>
          ))}
        </div>
        <button
          onClick={() => markDirty([...items, ""])}
          className="flex items-center gap-1.5 text-xs mt-3 px-3 py-1.5 rounded-lg border w-fit"
          style={{ borderColor: "#4F46E5", color: "#818CF8" }}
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
              <th style={thStyle}></th>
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
                    style={inputStyle(T)}
                  />
                </td>
                <td style={tdStyle}>
                  <textarea
                    value={row.statement ?? ""}
                    rows={2}
                    onChange={(e) => {
                      const next = [...rows];
                      next[i] = { ...next[i], statement: e.target.value };
                      markDirty(next);
                    }}
                    style={inputStyle(T)}
                  />
                </td>
                <td style={{ ...tdStyle, width: 160 }}>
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
                <td style={{ ...tdStyle, width: 36 }}>
                  <RowActions T={T} onRemove={() => markDirty(rows.filter((_, idx) => idx !== i))} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button
          onClick={() => markDirty([...rows, { co_id: `CO${rows.length + 1}`, statement: "", blooms_level: null }])}
          className="flex items-center gap-1.5 text-xs mt-3 px-3 py-1.5 rounded-lg border w-fit"
          style={{ borderColor: "#4F46E5", color: "#818CF8" }}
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
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        <table className="w-full border-collapse text-sm" style={{ border: `1px solid ${T.divider}` }}>
          <thead>
            <tr>
              <th style={thStyle}>CO</th>
              {cols.map((c) => <th key={c} style={{ ...thStyle, width: 60 }}>{c}</th>)}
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
              </tr>
            ))}
          </tbody>
        </table>
        {SaveBar}
      </div>
    );
  }

  // -------------------- NBA ANNEXURE (read-only) --------------------
  if (isPlainObject(draft)) {
    const entries = Object.entries(draft);
    return (
      <div className="flex-1 overflow-auto">
        <p className="text-xs mb-3" style={{ color: T.textMuted }}>
          Computed automatically from your other sections. Edit the relevant section instead of this summary.
        </p>
        <table className="w-full border-collapse text-sm" style={{ border: `1px solid ${T.divider}` }}>
          <thead><tr><th style={thStyle}>Check</th><th style={thStyle}>Result</th></tr></thead>
          <tbody>
            {entries.map(([k, v]) => (
              <tr key={k} style={{ borderBottom: `1px solid ${T.divider}` }}>
                <td style={tdStyle}>{humanize(k)}</td>
                <td style={tdStyle}>{typeof v === "object" ? JSON.stringify(v) : String(v)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }

  // -------------------- GENERIC OBJECT-ARRAY TABLE --------------------
  if (isObjectArray(draft)) {
    const rows = draft as Array<Record<string, any>>;
    const keys = Object.keys(rows[0]).slice(0, 6);
    return (
      <div className="flex-1 flex flex-col overflow-auto">
        <table className="w-full border-collapse text-sm" style={{ border: `1px solid ${T.divider}` }}>
          <thead>
            <tr>
              {keys.map((k) => <th key={k} style={thStyle}>{humanize(k)}</th>)}
              <th style={thStyle}></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, i) => (
              <tr key={i} style={{ borderBottom: `1px solid ${T.divider}` }}>
                {keys.map((k) => (
                  <td key={k} style={tdStyle}>
                    <textarea
                      value={typeof row[k] === "object" ? JSON.stringify(row[k]) : String(row[k] ?? "")}
                      rows={1}
                      onChange={(e) => {
                        const next = [...rows];
                        const original = row[k];
                        const value: any = typeof original === "number" && !isNaN(Number(e.target.value))
                          ? Number(e.target.value)
                          : e.target.value;
                        next[i] = { ...next[i], [k]: value };
                        markDirty(next);
                      }}
                      style={inputStyle(T)}
                    />
                  </td>
                ))}
                <td style={{ ...tdStyle, width: 36 }}>
                  <RowActions T={T} onRemove={() => markDirty(rows.filter((_, idx) => idx !== i))} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <button
          onClick={() => {
            const blank = Object.fromEntries(keys.map((k) => [k, ""]));
            markDirty([...rows, blank]);
          }}
          className="flex items-center gap-1.5 text-xs mt-3 px-3 py-1.5 rounded-lg border w-fit"
          style={{ borderColor: "#4F46E5", color: "#818CF8" }}
        >
          <Plus className="w-3.5 h-3.5" /> Add row
        </button>
        {SaveBar}
      </div>
    );
  }

  // -------------------- FALLBACK --------------------
  return (
    <div className="flex-1 flex flex-col overflow-hidden">
      <p className="text-xs mb-2" style={{ color: T.textMuted }}>
        This section's shape isn't recognized for structured editing yet — edit it as JSON instead.
      </p>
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
      {rawError && <p className="text-xs mt-2" style={{ color: "#F87171" }}>{rawError}</p>}
      <div className="flex items-center justify-between mt-4">
        <span className="text-xs" style={{ color: dirty ? "#F59E0B" : T.textMuted }}>{dirty ? "Unsaved changes" : "No changes"}</span>
        <button
          onClick={() => {
            try {
              const parsed = JSON.parse(rawText);
              setRawError(null);
              onSave(parsed);
              setDirty(false);
            } catch {
              setRawError("This isn't valid JSON.");
            }
          }}
          disabled={saving || !dirty}
          className="flex items-center gap-1.5 text-xs px-4 py-2 rounded-lg font-medium"
          style={{ background: dirty ? "#4F46E5" : T.divider, color: dirty ? "#fff" : T.textMuted }}
        >
          {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
          Save changes
        </button>
      </div>
    </div>
  );
}