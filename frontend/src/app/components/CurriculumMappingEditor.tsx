import React, { useState } from "react";
import { useTheme } from "../context/ThemeContext";
import {
  Upload,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  Plus,
  Trash2,
  Save,
  Loader2,
  Info,
  Check,
  ChevronDown,
  ChevronRight,
  Database,
  ExternalLink,
} from "lucide-react";
import { sectionsApi } from "../lib/api";
import { toast } from "sonner";

interface LOItem {
  lo_id: string;
  module_number: number;
  statement: string;
  co_tags: string[];
  co_ids?: string[];
  pi_tags: string[];
  primary_pi_id?: string;
  primary_po?: number;
  pi_scores?: Record<string, number>;
  pso_tags?: string[];
  assessment_criteria?: string;
  status: "suggested" | "approved" | "faculty_must_decide" | "high_confidence";
  confidence_label?: "High confidence" | "Faculty must decide";
  auto_applied?: boolean;
  top_candidates?: Array<{
    id: string;
    po_num: number;
    text: string;
    blooms_level?: string;
    score: number;
    rank: number;
    reason: string;
  }>;
  top1_score_margin?: number;
  scoring_result?: any;
  consistency_check?: {
    decision: string;
    reason: string;
    confidence_label: string;
    is_large_margin?: boolean;
    auto_applied: boolean;
  };
  pass2_verification?: {
    decision: string;
    reason: string;
    confidence_label: string;
    auto_applied: boolean;
  };
  suggestion_reason?: string;
  blooms_level?: string;
}

interface CataloguePI {
  id: string;
  po_num: number;
  text: string;
  blooms_level?: string;
}

interface CataloguePO {
  id: string;
  po_num: number;
  name: string;
  description: string;
}

interface CataloguePSO {
  id: string;
  pso_num: number;
  name: string;
  description: string;
}

interface ProgramCatalogue {
  program_name: string;
  pos: CataloguePO[];
  psos: CataloguePSO[];
  pis: CataloguePI[];
  missing_pos?: number[];
}

interface MappingData {
  chain?: {
    course_name?: string;
    course_code?: string;
    program?: string;
    modules?: Array<{ module_number: number; title: string; hours?: number; topics?: string }>;
    course_outcomes?: Array<{ co_id: string; statement: string; blooms_level?: string }>;
    learning_outcomes?: LOItem[];
    approved?: boolean;
    po_justifications?: Record<string, string>;
    po6_12_justifications?: Record<string, string>;
  };
  derived?: {
    co_to_modules?: Record<string, string>;
    co_to_los?: Record<string, string>;
    module_pis?: Record<string, string>;
    co_po_matrix?: Record<string, Record<string, any>>;
    co_pso_matrix?: Record<string, Record<string, any>>;
    co_po_levels?: Record<string, Record<string, any>>;
    co_pso_levels?: Record<string, Record<string, any>>;
    cell_evidence?: Record<string, any>;
    active_pis?: CataloguePI[];
    bloom_warnings?: Array<{ type: string; lo_id: string; co_id: string; pi_id: string; co_bloom: string; pi_bloom: string; difference: number; reason: string }>;
    assessment_warnings?: Array<{ type: string; co_id: string; po_id: string; points: string; reason: string }>;
    po6_12_checks?: Array<{ type: string; po_id: string; po_num: number; points: number; justification: string; has_justification: boolean; status: string; reason: string }>;
    mapping_gaps?: {
      cos_with_no_po: Array<{ co_id: string; statement: string; reason: string }>;
      pos_with_single_or_weak_lo: Array<{ po_id: string; po_num: number; mapped_los: string[]; count: number; reason: string }>;
      los_with_no_pi: Array<{ lo_id: string; statement: string; reason: string }>;
      has_gaps: boolean;
      total_gaps_count: number;
      summary: string;
    };
  };
  catalogue?: ProgramCatalogue | null;
  validation?: {
    is_valid: boolean;
    errors: string[];
    row_errors?: Record<string, string[]>;
    warnings: string[];
    bloom_warnings?: Array<{ type: string; lo_id: string; co_id: string; pi_id: string; co_bloom: string; pi_bloom: string; difference: number; reason: string }>;
    assessment_warnings?: Array<{ type: string; co_id: string; po_id: string; points: string; reason: string }>;
    po6_12_checks?: Array<{ type: string; po_id: string; po_num: number; points: number; justification: string; has_justification: boolean; status: string; reason: string }>;
    mapping_gaps?: {
      cos_with_no_po: Array<{ co_id: string; statement: string; reason: string }>;
      pos_with_single_or_weak_lo: Array<{ po_id: string; po_num: number; mapped_los: string[]; count: number; reason: string }>;
      los_with_no_pi: Array<{ lo_id: string; statement: string; reason: string }>;
      has_gaps: boolean;
      total_gaps_count: number;
      summary: string;
    };
  };
  status?: string;
}

interface CurriculumMappingEditorProps {
  courseId: string;
  content: any;
  saving: boolean;
  onSave: (newContent: any) => void;
  onReload?: () => void;
}

export function CurriculumMappingEditor({
  courseId,
  content,
  saving,
  onSave,
  onReload,
}: CurriculumMappingEditorProps) {
  const T = useTheme();

  // Local draft state
  const [data, setData] = useState<MappingData>(() => structuredClone(content || {}));
  const [dirty, setDirty] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [activeModule, setActiveModule] = useState<number>(1);
  const [matrixOption, setMatrixOption] = useState<"n_over_N" | "levels">("n_over_N");

  // Faculty Manual PI Modal State
  const [showAddPIModal, setShowAddPIModal] = useState(false);
  const [newPICode, setNewPICode] = useState("");
  const [newPIBloom, setNewPIBloom] = useState("Applying");
  const [newPIText, setNewPIText] = useState("");
  const [addingPI, setAddingPI] = useState(false);
  const [showGapsPanel, setShowGapsPanel] = useState(true);

  // Evidence drawer state
  const [selectedCell, setSelectedCell] = useState<{
    co_id: string;
    target_id: string; // e.g. "PO1" or "PSO1"
    is_pso: boolean;
  } | null>(null);

  const chain = data.chain || {};
  const los = chain.learning_outcomes || [];
  const cos = chain.course_outcomes || [];
  const modules = chain.modules || [];
  const catalogue = data.catalogue;
  const pis = catalogue?.pis || [];
  const pos = catalogue?.pos || [];
  const psos = catalogue?.psos || [];
  const derived = data.derived || {};
  const validation = data.validation || { is_valid: false, errors: [], warnings: [] };

  const mappingGaps = derived.mapping_gaps || validation.mapping_gaps;
  const bloomWarnings = derived.bloom_warnings || validation.bloom_warnings || [];
  const assessmentWarnings = derived.assessment_warnings || validation.assessment_warnings || [];
  const po612Checks = derived.po6_12_checks || validation.po6_12_checks || [];

  const markDirty = (updatedChain: any) => {
    setData((prev) => ({
      ...prev,
      chain: updatedChain,
    }));
    setDirty(true);
  };

  const handleUpdatePOJustification = (poKey: string, justification: string) => {
    const existing = chain.po6_12_justifications || chain.po_justifications || {};
    const updated = {
      ...existing,
      [poKey]: justification,
    };
    markDirty({
      ...chain,
      po6_12_justifications: updated,
      po_justifications: updated,
    });
  };

  // Catalogue Upload handler
  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    try {
      const res = await sectionsApi.uploadProgrammeCatalogue(courseId, file);
      toast.success(res.message || "Programme catalogue uploaded successfully!");
      if (onReload) {
        onReload();
      }
    } catch (err: any) {
      toast.error(err instanceof Error ? err.message : "Failed to upload programme catalogue");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  // Auto-Suggest handler
  const handleSuggest = async () => {
    setSuggesting(true);
    try {
      const res = await sectionsApi.suggestMappingChain(courseId);
      setData(res);
      setDirty(false);
      toast.success("Fresh LO suggestions and catalogue links generated!");
      if (onReload) {
        onReload();
      }
    } catch (err: any) {
      toast.error(err instanceof Error ? err.message : "Failed to generate suggestions");
    } finally {
      setSuggesting(false);
    }
  };

  // Approve a single LO link
  const handleApproveLO = (loIdx: number) => {
    const updatedLos = [...los];
    updatedLos[loIdx] = {
      ...updatedLos[loIdx],
      status: "approved",
    };
    markDirty({ ...chain, learning_outcomes: updatedLos });
  };

  // Update an LO field
  const handleUpdateLO = (loIdx: number, updates: Partial<LOItem>) => {
    const updatedLos = [...los];
    updatedLos[loIdx] = {
      ...updatedLos[loIdx],
      ...updates,
    };
    markDirty({ ...chain, learning_outcomes: updatedLos });
  };

  // Add new LO to module
  const handleAddLO = (moduleNum: number) => {
    const modLos = los.filter((l) => l.module_number === moduleNum);
    const newIdx = modLos.length + 1;
    const newLo: LOItem = {
      lo_id: `LO ${moduleNum}.${newIdx}`,
      module_number: moduleNum,
      statement: "",
      co_tags: [`CO${Math.min(moduleNum, cos.length || 1)}`],
      pi_tags: pis.length > 0 ? [pis[0].id] : [],
      pso_tags: psos.length > 0 ? [psos[0].id] : [],
      assessment_criteria: "NA",
      status: "approved",
    };
    markDirty({ ...chain, learning_outcomes: [...los, newLo] });
  };

  // Remove LO
  const handleRemoveLO = (loIdx: number) => {
    const updatedLos = los.filter((_, idx) => idx !== loIdx);
    markDirty({ ...chain, learning_outcomes: updatedLos });
  };

  // Trigger Save
  const handleSaveClick = () => {
    onSave(data);
    setDirty(false);
  };

  // Cell Click Evidence Lookup
  const getCellDetails = () => {
    if (!selectedCell) return null;
    const { co_id, target_id, is_pso } = selectedCell;
    const key = `${co_id}_${target_id}`;
    const evidence = derived.cell_evidence?.[key];
    const co = cos.find((c) => c.co_id === co_id);
    const targetObj = is_pso
      ? psos.find((p) => p.id === target_id)
      : pos.find((p) => p.id === target_id);

    let supportingLOsList: any[] = [];
    if (Array.isArray(evidence)) {
      supportingLOsList = evidence.map((ev: any) => {
        const matchingLo = los.find(
          (l) => l.lo_id === ev.lo_id || l.lo_id === `LO ${ev.lo_id}` || (l as any).id === ev.lo_id
        );
        return {
          ...ev,
          lo_id: ev.lo_id ? (String(ev.lo_id).startsWith("LO") ? ev.lo_id : `LO ${ev.lo_id}`) : (matchingLo?.lo_id || "LO"),
          statement: matchingLo?.statement || ev.text,
          module_number: matchingLo?.module_number || 1,
          pi_tags: ev.pis || matchingLo?.pi_tags || [],
          primary_pi_id: ev.primary_pi_id || matchingLo?.primary_pi_id || (matchingLo?.pi_tags?.[0]),
          primary_po: ev.primary_po || matchingLo?.primary_po,
          has_multiple_pos: ev.has_multiple_pos,
          primary_po_rule: ev.primary_po_rule,
          suggestion_reason: matchingLo?.suggestion_reason || (matchingLo as any)?.reason,
        };
      });
    } else if (evidence?.supporting_los) {
      supportingLOsList = (evidence.supporting_los || []).map((loId: string) =>
        los.find((l) => l.lo_id === loId)
      ).filter(Boolean);
    }

    return {
      co,
      targetObj,
      evidence,
      supportingLOsList,
      co_id,
      target_id,
    };
  };

  // Manual PI submission handler
  const handleAddFacultyPI = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newPICode.trim() || !newPIText.trim()) {
      toast.error("Please provide both PI code and description.");
      return;
    }
    setAddingPI(true);
    try {
      const res = await sectionsApi.addFacultyPI(courseId, {
        code: newPICode.trim(),
        blooms_level: newPIBloom,
        text: newPIText.trim(),
      });
      setData((prev) => ({
        ...prev,
        catalogue: res.catalogue,
        derived: res.derived,
        validation: res.validation,
      }));
      toast.success(res.message || "PI added to catalogue successfully!");
      setNewPICode("");
      setNewPIText("");
      setShowAddPIModal(false);
      if (onReload) onReload();
    } catch (err: any) {
      toast.error(err instanceof Error ? err.message : "Failed to add PI to catalogue");
    } finally {
      setAddingPI(false);
    }
  };

  const cellDetails = getCellDetails();

  return (
    <div className="flex-1 flex flex-col gap-5 overflow-auto text-xs pb-10" style={{ color: T.textPrimary }}>
      {/* 1. REFERENCE CATALOGUE STATUS / UPLOAD BANNER */}
      {!catalogue || pis.length === 0 ? (
        <div
          className="p-4 rounded-xl border flex flex-col md:flex-row items-start md:items-center justify-between gap-4 shadow-sm"
          style={{
            background: T.status.danger.bg,
            borderColor: T.status.danger.border,
            color: T.status.danger.text,
          }}
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="w-5 h-5 flex-shrink-0 mt-0.5" />
            <div>
              <h4 className="font-semibold text-sm">Upload the PO/PSO/PI list for this programme</h4>
              <p className="mt-1 text-xs opacity-90">
                Accreditation mappings are strictly gated. No matrices can be generated without official reference catalogue data.
              </p>
            </div>
          </div>
          <label
            className="flex items-center gap-2 px-4 py-2 rounded-lg font-medium cursor-pointer shadow-sm border transition-all text-xs"
            style={{
              background: T.accent,
              color: T.textOnAccent,
              borderColor: T.accentBorder,
            }}
          >
            {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Upload className="w-4 h-4" />}
            Upload Catalogue (.docx, .pdf, .xlsx, .json)
            <input
              type="file"
              accept=".docx,.pdf,.xlsx,.json"
              onChange={handleFileUpload}
              className="hidden"
            />
          </label>
        </div>
      ) : (
        <div
          className="p-3.5 rounded-xl border flex flex-col md:flex-row items-start md:items-center justify-between gap-3 shadow-sm"
          style={{
            background: T.surfaceRaised,
            borderColor: T.border,
          }}
        >
          <div className="flex items-center gap-3">
            <div
              className="p-2 rounded-lg"
              style={{ background: T.status.info.bg, color: T.textAccent }}
            >
              <Database className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-semibold text-xs" style={{ color: T.textPrimary }}>
                  Programme Catalogue Active: {catalogue.program_name}
                </span>
                <span
                  className="px-2 py-0.5 rounded text-[11px] font-mono border"
                  style={{
                    background: T.surfaceSunken,
                    borderColor: T.divider,
                    color: T.textSecondary,
                  }}
                >
                  {pos.length} POs | {psos.length} PSOs | {pis.length} PIs
                </span>
              </div>
              <p className="text-[11px] mt-0.5" style={{ color: T.textMuted }}>
                All mappings are strictly grounded in this official catalogue. No invented PIs or sample matrix numbers.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowAddPIModal(true)}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition-all shadow-sm"
              style={{
                background: T.accent,
                color: T.textOnAccent,
                borderColor: T.accentBorder,
              }}
              title="Add a manual PI to the catalogue for missing POs"
            >
              <Plus className="w-3.5 h-3.5" />
              Add Faculty PI
            </button>
            <button
              type="button"
              onClick={handleSuggest}
              disabled={suggesting}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition-all shadow-sm"
              style={{
                background: T.surfaceSunken,
                color: T.textAccent,
                borderColor: T.border,
              }}
              title="Derive fresh LOs and quote-verified PI suggestions"
            >
              {suggesting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
              Re-draft Suggestions
            </button>
            <label
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium cursor-pointer transition-all shadow-sm"
              style={{
                background: T.surfaceSunken,
                color: T.textSecondary,
                borderColor: T.border,
              }}
            >
              {uploading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Upload className="w-3.5 h-3.5" />}
              Replace Catalogue
              <input
                type="file"
                accept=".docx,.pdf,.xlsx,.json"
                onChange={handleFileUpload}
                className="hidden"
              />
            </label>
          </div>
        </div>
      )}

      {/* Catalogue Missing POs Notice */}
      {catalogue && catalogue.missing_pos && catalogue.missing_pos.length > 0 && (
        <div
          className="p-3 rounded-lg border flex flex-col sm:flex-row items-start sm:items-center justify-between gap-2 text-xs"
          style={{
            background: T.surfaceSunken,
            borderColor: T.status.warning.border,
            color: T.status.warning.text,
          }}
        >
          <div className="flex items-center gap-2">
            <Info className="w-4 h-4 flex-shrink-0" />
            <span>
              The uploaded VIT syllabus catalogue contains no PIs for:{" "}
              <strong>PO{catalogue.missing_pos.join(", PO")}</strong>. Faculty may add PIs manually below (never invented).
            </span>
          </div>
          <button
            type="button"
            onClick={() => setShowAddPIModal(true)}
            className="px-2.5 py-1 rounded text-xs font-semibold border flex items-center gap-1 shadow-sm shrink-0"
            style={{
              background: T.accent,
              color: T.textOnAccent,
              borderColor: T.accentBorder,
            }}
          >
            <Plus className="w-3.5 h-3.5" />
            Add Faculty PI
          </button>
        </div>
      )}

      {/* 2. SUGGESTION ACCURACY BENCHMARK NOTE */}
      <div
        className="p-3.5 rounded-xl border flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 shadow-sm text-xs"
        style={{
          background: "rgba(59, 130, 246, 0.06)",
          borderColor: "rgba(59, 130, 246, 0.25)",
        }}
      >
        <div className="flex items-center gap-2.5">
          <Sparkles className="w-4 h-4 flex-shrink-0 text-blue-500" />
          <span className="text-[12px] font-medium" style={{ color: T.textPrimary }}>
            Suggestion accuracy measured on published VIT syllabi: <strong>PO-level 55.6% (held-out)</strong>, <strong>top-3 76.8%</strong>. Faculty review required.
          </span>
        </div>
        <span
          className="px-2 py-0.5 rounded text-[11px] font-mono border shrink-0 w-fit"
          style={{ background: T.surfaceRaised, borderColor: T.divider, color: T.textSecondary }}
        >
          142 held-out LOs / 8 VIT courses
        </span>
      </div>

      {/* 3. PRIMARY PO RULE BANNER */}
      <div
        className="p-3.5 rounded-xl border flex items-start gap-3 shadow-sm text-xs"
        style={{
          background: T.surfaceSunken,
          borderColor: T.divider,
        }}
      >
        <div
          className="p-1.5 rounded-md mt-0.5"
          style={{ background: T.status.info.bg, color: T.textAccent }}
        >
          <Info className="w-4 h-4" />
        </div>
        <div className="flex-1">
          <div className="flex items-center gap-2">
            <span className="font-semibold" style={{ color: T.textPrimary }}>
              Primary PO Rule (Single Point Attribution)
            </span>
            <span
              className="px-1.5 py-0.2 rounded text-[10px] font-mono border"
              style={{ background: T.surfaceRaised, borderColor: T.divider, color: T.textSecondary }}
            >
              1 LO = 1 PO Point
            </span>
          </div>
          <p className="mt-1 text-[11px] leading-relaxed" style={{ color: T.textSecondary }}>
            When a Learning Outcome links to Performance Indicators spanning multiple Program Outcomes, each CO-LO link is assigned to <strong>exactly one PO</strong> column.
            <br />
            • <strong>Faculty Default:</strong> The first PI marked primary by faculty (or first PI listed in tags).
            <br />
            • <strong>AI Suggestion Default:</strong> The Performance Indicator with the highest semantic match score.
          </p>
        </div>
      </div>

      {/* 3. MAPPING GAPS & ACCREDITATION EVIDENCE CHECKS PANEL */}
      <div
        className="rounded-xl border overflow-hidden shadow-sm"
        style={{ borderColor: T.divider, background: T.surfaceRaised }}
      >
        <button
          type="button"
          onClick={() => setShowGapsPanel(!showGapsPanel)}
          className="w-full p-3.5 border-b flex items-center justify-between transition-colors text-left"
          style={{ borderColor: T.divider, background: T.surfaceRaised }}
        >
          <div className="flex items-center gap-2.5">
            {showGapsPanel ? <ChevronDown className="w-4 h-4 text-slate-400" /> : <ChevronRight className="w-4 h-4 text-slate-400" />}
            <span className="font-semibold text-xs" style={{ color: T.textPrimary }}>
              Accreditation Evidence Checks & Mapping Gaps
            </span>
            {mappingGaps?.has_gaps ? (
              <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-amber-500/15 text-amber-400 border border-amber-500/30">
                {mappingGaps.total_gaps_count} Gaps Found
              </span>
            ) : (
              <span className="px-2 py-0.5 rounded text-[10px] font-mono font-semibold bg-emerald-500/15 text-emerald-400 border border-emerald-500/30">
                All Direct Gaps Resolved
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 text-[11px]">
            {bloomWarnings.length > 0 && (
              <span className="px-2 py-0.5 rounded font-mono bg-purple-500/15 text-purple-300 border border-purple-500/30">
                {bloomWarnings.length} Bloom Mismatch
              </span>
            )}
            {assessmentWarnings.length > 0 && (
              <span className="px-2 py-0.5 rounded font-mono bg-rose-500/15 text-rose-300 border border-rose-500/30">
                {assessmentWarnings.length} Evidence Gaps
              </span>
            )}
            {po612Checks.filter((c: any) => c.status === "missing").length > 0 && (
              <span className="px-2 py-0.5 rounded font-mono bg-amber-500/15 text-amber-300 border border-amber-500/30">
                {po612Checks.filter((c: any) => c.status === "missing").length} PO6-12 Justifications Needed
              </span>
            )}
          </div>
        </button>

        {showGapsPanel && (
          <div className="p-4 space-y-4 text-xs" style={{ background: T.pageBg }}>
            {/* Summary message */}
            {mappingGaps?.summary && (
              <div className="text-[11px] font-mono text-slate-400 bg-slate-800/30 p-2 rounded border border-slate-700/40">
                Summary: {mappingGaps.summary}
              </div>
            )}

            {/* Gaps Cards Grid: CO with no PO, PO with only one weak LO, LO with no PI */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {/* Card 1: CO with no PO */}
              <div className="p-3 rounded-lg border space-y-2" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[11px]" style={{ color: T.textPrimary }}>
                    COs with No PO ({mappingGaps?.cos_with_no_po?.length || 0})
                  </span>
                  <span className={`px-1.5 py-0.2 rounded text-[10px] font-mono border ${(!mappingGaps?.cos_with_no_po?.length) ? "text-emerald-400 border-emerald-500/30" : "text-amber-400 border-amber-500/30"}`}>
                    {(!mappingGaps?.cos_with_no_po?.length) ? "0 Unmapped" : "Action Needed"}
                  </span>
                </div>
                {(!mappingGaps?.cos_with_no_po || mappingGaps.cos_with_no_po.length === 0) ? (
                  <p className="text-[11px] text-slate-400">All Course Outcomes map to at least one PO.</p>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-auto">
                    {mappingGaps.cos_with_no_po.map((item: any, idx: number) => (
                      <div key={idx} className="p-2 rounded bg-amber-500/10 border border-amber-500/20 text-[11px] text-amber-300">
                        <strong>{item.co_id}:</strong> {item.statement || item.reason}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Card 2: PO with single / weak LO */}
              <div className="p-3 rounded-lg border space-y-2" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[11px]" style={{ color: T.textPrimary }}>
                    POs with Single / Weak LO ({mappingGaps?.pos_with_single_or_weak_lo?.length || 0})
                  </span>
                  <span className={`px-1.5 py-0.2 rounded text-[10px] font-mono border ${(!mappingGaps?.pos_with_single_or_weak_lo?.length) ? "text-emerald-400 border-emerald-500/30" : "text-amber-400 border-amber-500/30"}`}>
                    {(!mappingGaps?.pos_with_single_or_weak_lo?.length) ? "Well-Grounded" : "Weak Grounding"}
                  </span>
                </div>
                {(!mappingGaps?.pos_with_single_or_weak_lo || mappingGaps.pos_with_single_or_weak_lo.length === 0) ? (
                  <p className="text-[11px] text-slate-400">All active POs have robust multi-LO curriculum grounding.</p>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-auto">
                    {mappingGaps.pos_with_single_or_weak_lo.map((item: any, idx: number) => (
                      <div key={idx} className="p-2 rounded bg-amber-500/10 border border-amber-500/20 text-[11px] text-amber-300">
                        <strong>{item.po_id}:</strong> Mapped only by {item.mapped_los.join(", ")}
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Card 3: LO with no PI */}
              <div className="p-3 rounded-lg border space-y-2" style={{ background: T.surfaceSunken, borderColor: T.border }}>
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[11px]" style={{ color: T.textPrimary }}>
                    LOs with No PI ({mappingGaps?.los_with_no_pi?.length || 0})
                  </span>
                  <span className={`px-1.5 py-0.2 rounded text-[10px] font-mono border ${(!mappingGaps?.los_with_no_pi?.length) ? "text-emerald-400 border-emerald-500/30" : "text-rose-400 border-rose-500/30"}`}>
                    {(!mappingGaps?.los_with_no_pi?.length) ? "0 Untagged" : "Untagged LOs"}
                  </span>
                </div>
                {(!mappingGaps?.los_with_no_pi || mappingGaps.los_with_no_pi.length === 0) ? (
                  <p className="text-[11px] text-slate-400">All Learning Outcomes carry verified PI tags.</p>
                ) : (
                  <div className="space-y-1.5 max-h-36 overflow-auto">
                    {mappingGaps.los_with_no_pi.map((item: any, idx: number) => (
                      <div key={idx} className="p-2 rounded bg-rose-500/10 border border-rose-500/20 text-[11px] text-rose-300">
                        <strong>{item.lo_id}:</strong> {item.reason}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Bloom Alignment Warnings */}
            {bloomWarnings.length > 0 && (
              <div className="p-3 rounded-lg border space-y-1.5 bg-purple-500/10 border-purple-500/20">
                <div className="font-semibold text-[11px] text-purple-300 flex items-center gap-2">
                  <AlertTriangle className="w-3.5 h-3.5" />
                  Bloom Alignment Warnings (PI level 2+ levels above CO Bloom level):
                </div>
                <div className="space-y-1 pl-2">
                  {bloomWarnings.map((bw: any, idx: number) => (
                    <div key={idx} className="text-[11px] text-purple-200">
                      • {bw.reason}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Assessment Evidence Missing Warnings */}
            {assessmentWarnings.length > 0 && (
              <div className="p-3 rounded-lg border space-y-1.5 bg-rose-500/10 border-rose-500/20">
                <div className="font-semibold text-[11px] text-rose-300 flex items-center gap-2">
                  <AlertCircle className="w-3.5 h-3.5" />
                  Assessment Evidence Warnings (Active (CO, PO) cell missing assessment question carrying that CO):
                </div>
                <div className="space-y-1 pl-2">
                  {assessmentWarnings.map((aw: any, idx: number) => (
                    <div key={idx} className="text-[11px] text-rose-200">
                      • {aw.reason}
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* POs 6-12 Faculty Justifications Section */}
            {po612Checks.length > 0 && (
              <div className="p-3.5 rounded-lg border space-y-3 bg-slate-800/20 border-slate-700/50">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-xs" style={{ color: T.textPrimary }}>
                    POs 6-12 Faculty Justifications (Required Before Approval)
                  </span>
                  <span className="text-[10px] font-mono text-slate-400">
                    Societal & Professional Outcomes (PO6 to PO12)
                  </span>
                </div>
                <div className="space-y-2.5">
                  {po612Checks.map((chk: any) => (
                    <div
                      key={chk.po_id}
                      className="p-3 rounded-lg border space-y-1.5"
                      style={{
                        background: T.surfaceSunken,
                        borderColor: chk.has_justification ? T.border : T.status.warning.border,
                      }}
                    >
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-xs text-amber-300">
                            {chk.po_id}: {pos.find((p) => p.id === chk.po_id)?.name || `Program Outcome ${chk.po_num}`}
                          </span>
                          <span className="px-1.5 py-0.2 rounded text-[10px] font-mono border" style={{ background: T.surfaceRaised, borderColor: T.divider, color: T.textSecondary }}>
                            {chk.points} mapped points
                          </span>
                        </div>
                        <span className={`text-[10px] px-2 py-0.5 rounded font-mono border ${chk.has_justification ? "bg-emerald-500/10 text-emerald-400 border-emerald-500/30" : "bg-amber-500/10 text-amber-400 border-amber-500/30"}`}>
                          {chk.has_justification ? "Justified" : "Justification Required"}
                        </span>
                      </div>
                      <textarea
                        rows={2}
                        value={chain.po6_12_justifications?.[chk.po_id] || chain.po_justifications?.[chk.po_id] || ""}
                        onChange={(e) => handleUpdatePOJustification(chk.po_id, e.target.value)}
                        className="w-full p-2 rounded text-xs border"
                        placeholder={`State one-line faculty justification for ${chk.po_id} mapping (e.g., Covered via industry case study in Module 4)...`}
                        style={{
                          background: T.inputBg,
                          borderColor: T.border,
                          color: T.inputColor,
                        }}
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* 4. ACCREDITATION VALIDATION MESSAGES */}
      <div className="space-y-2">
        {validation.is_valid ? (
          <div
            className="p-3 rounded-lg border flex items-center gap-2 text-xs"
            style={{
              background: T.status.success.bg,
              borderColor: T.status.success.border,
              color: T.status.success.text,
            }}
          >
            <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
            <span className="font-medium">
              Accreditation Evidence Chain Validated: All COs, LOs, and PIs satisfy NBA/NAAC audit rules.
            </span>
          </div>
        ) : (
          <div
            className="p-3.5 rounded-lg border space-y-1.5 text-xs shadow-sm"
            style={{
              background: T.status.danger.bg,
              borderColor: T.status.danger.border,
              color: T.status.danger.text,
            }}
          >
            <div className="flex items-center gap-2 font-semibold">
              <AlertCircle className="w-4 h-4 flex-shrink-0" />
              <span>Blocking Accreditation Errors ({validation.errors?.length || 0}):</span>
            </div>
            <ul className="list-disc list-inside space-y-1 pl-2 opacity-95">
              {(validation.errors || []).map((err, i) => (
                <li key={i}>{err}</li>
              ))}
            </ul>
          </div>
        )}

        {validation.warnings && validation.warnings.length > 0 && (
          <div
            className="p-3 rounded-lg border space-y-1 text-xs"
            style={{
              background: T.status.warning.bg,
              borderColor: T.status.warning.border,
              color: T.status.warning.text,
            }}
          >
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="w-4 h-4 flex-shrink-0" />
              <span>Accreditation Warnings ({validation.warnings.length}):</span>
            </div>
            <ul className="list-disc list-inside space-y-0.5 pl-2 opacity-95">
              {validation.warnings.map((warn, i) => (
                <li key={i}>{warn}</li>
              ))}
            </ul>
          </div>
        )}
      </div>

      {/* 3. MODULE-WISE LO LIST & EVIDENCE CHAIN */}
      <div className="rounded-xl border overflow-hidden shadow-sm" style={{ borderColor: T.divider, background: T.surfaceRaised }}>
        <div className="p-3.5 border-b flex items-center justify-between" style={{ borderColor: T.divider }}>
          <div>
            <h3 className="font-semibold text-sm" style={{ color: T.textPrimary }}>
              Module Learning Outcomes (LOs) & Performance Indicators (PI) Linkage
            </h3>
            <p className="text-[11px] mt-0.5" style={{ color: T.textMuted }}>
              Each LO carries official PI and CO tags. Tags form the auditable evidence for AAP, Syllabus, and Handbook.
            </p>
          </div>
          <div className="flex items-center gap-1.5">
            {[1, 2, 3, 4, 5, 6].map((mNum) => {
              const count = los.filter((l) => l.module_number === mNum).length;
              return (
                <button
                  key={mNum}
                  type="button"
                  onClick={() => setActiveModule(mNum)}
                  className="px-2.5 py-1 rounded-md text-xs font-medium transition-all"
                  style={{
                    background: activeModule === mNum ? T.accent : T.surfaceSunken,
                    color: activeModule === mNum ? T.textOnAccent : T.textSecondary,
                    border: `1px solid ${activeModule === mNum ? T.accentBorder : T.border}`,
                  }}
                >
                  M{mNum} ({count})
                </button>
              );
            })}
          </div>
        </div>

        {/* Active Module Details */}
        {(() => {
          const mod = modules.find((m) => m.module_number === activeModule) || {
            module_number: activeModule,
            title: `Module ${activeModule}`,
            hours: 7.5,
            topics: "",
          };
          const modLos = los.filter((l) => l.module_number === activeModule);

          return (
            <div className="p-4 space-y-4">
              <div className="p-3 rounded-lg border" style={{ background: T.pageBg, borderColor: T.border }}>
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-xs" style={{ color: T.textPrimary }}>
                    Module {mod.module_number}: {mod.title}
                  </span>
                  <span className="text-[11px] font-mono" style={{ color: T.textMuted }}>
                    {mod.hours || 7.5} Hours
                  </span>
                </div>
                {mod.topics && (
                  <p className="text-[11px] mt-1 line-clamp-2" style={{ color: T.textSecondary }}>
                    Topics: {mod.topics}
                  </p>
                )}
              </div>

              {/* LO list for active module */}
              <div className="space-y-3">
                {modLos.map((lo) => {
                  const globalIdx = los.findIndex((l) => l.lo_id === lo.lo_id);
                  const isSuggested = lo.status === "suggested";

                  return (
                    <div
                      key={lo.lo_id}
                      className="p-3.5 rounded-lg border space-y-2.5 transition-all"
                      style={{
                        background: T.pageBg,
                        borderColor: isSuggested ? T.status.warning.border : T.border,
                      }}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-center gap-2">
                          <span
                            className="px-2 py-0.5 rounded text-[11px] font-semibold font-mono border"
                            style={{
                              background: T.surfaceSunken,
                              borderColor: T.divider,
                              color: T.textPrimary,
                            }}
                          >
                            {lo.lo_id}
                          </span>
                          {/* Two-pass Confidence Badges */}
                          {lo.confidence_label === "High confidence" ? (
                            <span className="px-2 py-0.5 rounded text-[10px] font-semibold border flex items-center gap-1 bg-emerald-500/10 text-emerald-400 border-emerald-500/30">
                              <Check className="w-2.5 h-2.5" /> High confidence
                            </span>
                          ) : lo.confidence_label === "Faculty must decide" || lo.status === "faculty_must_decide" ? (
                            <span className="px-2 py-0.5 rounded text-[10px] font-semibold border flex items-center gap-1 bg-amber-500/10 text-amber-400 border-amber-500/30">
                              <AlertTriangle className="w-2.5 h-2.5" /> Faculty must decide
                            </span>
                          ) : isSuggested ? (
                            <span
                              className="px-2 py-0.5 rounded text-[10px] font-semibold border flex items-center gap-1"
                              style={{
                                background: T.status.warning.bg,
                                color: T.status.warning.text,
                                borderColor: T.status.warning.border,
                              }}
                            >
                              <AlertTriangle className="w-2.5 h-2.5" /> Suggested
                            </span>
                          ) : (
                            <span
                              className="px-2 py-0.5 rounded text-[10px] font-semibold border flex items-center gap-1"
                              style={{
                                background: T.status.success.bg,
                                color: T.status.success.text,
                                borderColor: T.status.success.border,
                              }}
                            >
                              <Check className="w-2.5 h-2.5" /> Approved
                            </span>
                          )}

                          {/* Primary PO Badge */}
                          {(lo.primary_po || (lo.pi_tags?.[0] && parseInt(lo.pi_tags[0].split(".")[0], 10))) && (
                            <span
                              className="px-2 py-0.5 rounded text-[10px] font-mono border bg-blue-500/10 text-blue-400 border-blue-500/30"
                              title="Primary PO: This LO contributes 1 point only to this PO column"
                            >
                              Primary: PO{lo.primary_po || (lo.pi_tags?.[0] ? parseInt(lo.pi_tags[0].split(".")[0], 10) : 1)}
                            </span>
                          )}
                        </div>

                        <div className="flex items-center gap-2">
                          {isSuggested && (
                            <button
                              type="button"
                              onClick={() => handleApproveLO(globalIdx)}
                              className="flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium border"
                              style={{
                                background: T.status.success.bg,
                                color: T.status.success.text,
                                borderColor: T.status.success.border,
                              }}
                            >
                              <Check className="w-3 h-3" /> Approve Link
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleRemoveLO(globalIdx)}
                            className="p-1 rounded text-red-400 hover:text-red-500 transition-colors"
                            title="Delete this LO"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>

                      {/* LO Statement */}
                      <div>
                        <label className="text-[11px] font-medium" style={{ color: T.textSecondary }}>
                          Learning Outcome Statement:
                        </label>
                        <textarea
                          rows={2}
                          value={lo.statement}
                          onChange={(e) => handleUpdateLO(globalIdx, { statement: e.target.value })}
                          className="w-full mt-1 p-2 rounded-md border text-xs"
                          style={{
                            background: T.inputBg,
                            borderColor: T.border,
                            color: T.inputColor,
                          }}
                          placeholder="Outcome statement grounded in module topics..."
                        />
                      </div>

                      {/* Tag Selectors Grid */}
                      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                        {/* CO Selector */}
                        <div>
                          <label className="text-[11px] font-medium block mb-1" style={{ color: T.textSecondary }}>
                            Target CO(s):
                          </label>
                          <div className="flex flex-wrap gap-1">
                            {cos.map((c) => {
                              const active = (lo.co_tags || []).includes(c.co_id);
                              return (
                                <button
                                  key={c.co_id}
                                  type="button"
                                  onClick={() => {
                                    const currentTags = lo.co_tags || [];
                                    const nextTags = active
                                      ? currentTags.filter((t) => t !== c.co_id)
                                      : [...currentTags, c.co_id];
                                    handleUpdateLO(globalIdx, { co_tags: nextTags });
                                  }}
                                  className="px-2 py-0.5 rounded text-[10px] font-mono font-medium border transition-all"
                                  style={{
                                    background: active ? T.accent : T.surfaceSunken,
                                    color: active ? T.textOnAccent : T.textSecondary,
                                    borderColor: active ? T.accentBorder : T.border,
                                  }}
                                  title={c.statement}
                                >
                                  {c.co_id}
                                </button>
                              );
                            })}
                          </div>
                        </div>

                        {/* PI Selector (Catalogue Only) */}
                        <div>
                          <label className="text-[11px] font-medium block mb-1" style={{ color: T.textSecondary }}>
                            Performance Indicator(s) (Catalogue Only):
                          </label>
                          <select
                            value={lo.pi_tags?.[0] || ""}
                            onChange={(e) => {
                              const val = e.target.value;
                              if (!val) return;
                              const currentTags = lo.pi_tags || [];
                              if (!currentTags.includes(val)) {
                                handleUpdateLO(globalIdx, { pi_tags: [val] });
                              }
                            }}
                            className="w-full p-1.5 rounded border text-[11px]"
                            style={{
                              background: T.inputBg,
                              borderColor: T.border,
                              color: T.inputColor,
                            }}
                          >
                            <option value="">Select Primary PI...</option>
                            {pis.map((p, pIdx) => (
                              <option key={`${p.id}-${pIdx}`} value={p.id}>
                                {p.id}: {p.text.slice(0, 50)}...
                              </option>
                            ))}
                          </select>
                          <div className="flex flex-wrap gap-1 mt-1">
                            {(lo.pi_tags || []).map((piId) => {
                              const isPrimary = (lo.primary_pi_id === piId) || (!lo.primary_pi_id && lo.pi_tags?.[0] === piId);
                              return (
                                <span
                                  key={piId}
                                  className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono border ${isPrimary ? "font-bold ring-1 ring-blue-500/50" : ""}`}
                                  style={{
                                    background: isPrimary ? T.status.info.bg : T.surfaceSunken,
                                    borderColor: isPrimary ? T.status.info.border : T.divider,
                                    color: isPrimary ? T.textAccent : T.textPrimary,
                                  }}
                                >
                                  <button
                                    type="button"
                                    onClick={() => {
                                      const pNum = parseInt(piId.split(".")[0], 10) || 1;
                                      handleUpdateLO(globalIdx, {
                                        primary_pi_id: piId,
                                        primary_po: pNum,
                                      });
                                    }}
                                    className="hover:underline cursor-pointer"
                                    title="Click to designate as Primary PI (awards PO point)"
                                  >
                                    {piId}{isPrimary ? " ★Primary" : ""}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => {
                                      handleUpdateLO(globalIdx, {
                                        pi_tags: (lo.pi_tags || []).filter((t) => t !== piId),
                                      });
                                    }}
                                    className="text-red-400 hover:text-red-500 ml-0.5"
                                  >
                                    ×
                                  </button>
                                </span>
                              );
                            })}
                          </div>
                        </div>

                        {/* Assessment Criteria */}
                        <div>
                          <label className="text-[11px] font-medium block mb-1" style={{ color: T.textSecondary }}>
                            Assessment Criteria (Optional, or NA):
                          </label>
                          <input
                            type="text"
                            value={lo.assessment_criteria || ""}
                            onChange={(e) => handleUpdateLO(globalIdx, { assessment_criteria: e.target.value })}
                            className="w-full p-1.5 rounded border text-xs"
                            style={{
                              background: T.inputBg,
                              borderColor: T.border,
                              color: T.inputColor,
                            }}
                            placeholder="NA"
                          />
                        </div>
                      </div>

                      {/* Top-3 Suggested Candidate Shortlist (One-Click Selection) */}
                      {lo.top_candidates && lo.top_candidates.length > 0 && (
                        <div
                          className="p-2.5 rounded-lg border space-y-2"
                          style={{
                            background: T.surfaceSunken,
                            borderColor: T.divider,
                          }}
                        >
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-semibold flex items-center gap-1.5" style={{ color: T.textPrimary }}>
                              <Sparkles className="w-3.5 h-3.5 text-blue-400" />
                              Top-3 Suggested PIs (Scoring Proposal — Pick One):
                            </span>
                            <span className="text-[10px] font-mono px-1.5 py-0.5 rounded border" style={{ color: T.textMuted, borderColor: T.divider }}>
                              Held-out top-3 recall: 76.8%
                            </span>
                          </div>

                          <div className="grid grid-cols-1 md:grid-cols-3 gap-2">
                            {lo.top_candidates.map((cand) => {
                              const isSelected = (lo.primary_pi_id === cand.id) || (lo.pi_tags?.includes(cand.id));
                              return (
                                <div
                                  key={cand.id}
                                  className={`p-2 rounded-md border flex flex-col justify-between transition-all ${
                                    isSelected ? "ring-2 ring-blue-500/60 shadow-sm" : "hover:border-blue-400/40"
                                  }`}
                                  style={{
                                    background: isSelected ? "rgba(59, 130, 246, 0.08)" : T.surfaceRaised,
                                    borderColor: isSelected ? "rgba(59, 130, 246, 0.4)" : T.border,
                                  }}
                                >
                                  <div>
                                    <div className="flex items-center justify-between gap-1 mb-1">
                                      <span className="font-mono font-bold text-[11px] flex items-center gap-1" style={{ color: T.textPrimary }}>
                                        <span className="text-[9px] px-1 py-0.2 rounded bg-blue-500/20 text-blue-400 font-sans">
                                          #{cand.rank}
                                        </span>
                                        PI {cand.id} <span className="text-[10px] font-normal text-blue-400">(PO{cand.po_num})</span>
                                      </span>
                                      <span className="text-[9px] font-mono" style={{ color: T.textMuted }}>
                                        Score {cand.score}
                                      </span>
                                    </div>
                                    <p className="text-[10px] line-clamp-2 leading-relaxed" style={{ color: T.textSecondary }} title={cand.text}>
                                      {cand.text}
                                    </p>
                                    {cand.reason && (
                                      <p className="mt-1 text-[9px] italic border-t pt-1 line-clamp-2" style={{ color: T.textMuted, borderColor: T.divider }}>
                                        {cand.reason}
                                      </p>
                                    )}
                                  </div>
                                  <div className="mt-2 pt-1.5 border-t flex justify-end" style={{ borderColor: T.divider }}>
                                    {isSelected ? (
                                      <span className="text-[10px] font-semibold text-emerald-400 flex items-center gap-1">
                                        <Check className="w-3 h-3" /> Selected
                                      </span>
                                    ) : (
                                      <button
                                        type="button"
                                        onClick={() => {
                                          handleUpdateLO(globalIdx, {
                                            primary_pi_id: cand.id,
                                            primary_po: cand.po_num,
                                            pi_tags: [cand.id],
                                            status: "approved",
                                          });
                                        }}
                                        className="px-2 py-0.5 rounded text-[10px] font-medium transition-colors shadow-sm cursor-pointer"
                                        style={{
                                          background: T.accent,
                                          color: T.textOnAccent,
                                        }}
                                      >
                                        Pick as Primary
                                      </button>
                                    )}
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      )}

                      {/* Consistency Check Box (Renamed from Two-Pass Verification) */}
                      {(lo.consistency_check || lo.pass2_verification) && (
                        <div
                          className="p-2 rounded text-[11px] border"
                          style={{
                            background: (lo.consistency_check?.decision || lo.pass2_verification?.decision) === "agree" ? "rgba(16, 185, 129, 0.08)" : "rgba(245, 158, 11, 0.08)",
                            borderColor: (lo.consistency_check?.decision || lo.pass2_verification?.decision) === "agree" ? "rgba(16, 185, 129, 0.25)" : "rgba(245, 158, 11, 0.25)",
                            color: (lo.consistency_check?.decision || lo.pass2_verification?.decision) === "agree" ? "#34d399" : "#fbbf24",
                          }}
                        >
                          <span className="font-semibold">Consistency Check ({((lo.consistency_check?.decision || lo.pass2_verification?.decision) || "").toUpperCase()}): </span>
                          {lo.consistency_check?.reason || lo.pass2_verification?.reason}
                        </div>
                      )}

                      {/* Scoring Reason (Renamed from Link Reason) */}
                      {lo.suggestion_reason && (
                        <div
                          className="p-2 rounded text-[11px] border italic"
                          style={{
                            background: T.surfaceSunken,
                            borderColor: T.divider,
                            color: T.textMuted,
                          }}
                        >
                          <span className="font-semibold not-italic">Scoring Reason: </span>
                          "{lo.suggestion_reason}"
                        </div>
                      )}
                    </div>
                  );
                })}

                {modLos.length === 0 && (
                  <p className="text-center py-4 text-xs" style={{ color: T.textMuted }}>
                    No learning outcomes for Module {activeModule} yet.
                  </p>
                )}

                <button
                  type="button"
                  onClick={() => handleAddLO(activeModule)}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border text-xs font-medium transition-all shadow-sm"
                  style={{
                    background: T.surfaceSunken,
                    color: T.textAccent,
                    borderColor: T.border,
                  }}
                >
                  <Plus className="w-3.5 h-3.5" /> Add Learning Outcome to Module {activeModule}
                </button>
              </div>
            </div>
          );
        })()}
      </div>

      {/* 4. COMPUTED CO-PO & CO-PSO MATRICES */}
      <div className="rounded-xl border overflow-hidden shadow-sm" style={{ borderColor: T.divider, background: T.surfaceRaised }}>
        <div className="p-3.5 border-b flex flex-col md:flex-row items-start md:items-center justify-between gap-3" style={{ borderColor: T.divider }}>
          <div>
            <h3 className="font-semibold text-sm" style={{ color: T.textPrimary }}>
              Computed Accreditation Matrices (Deterministic Derivation)
            </h3>
            <p className="text-[11px] mt-0.5" style={{ color: T.textMuted }}>
              Default view shows VIT published "n/N" point mapping. Click any cell to inspect audit evidence.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-medium" style={{ color: T.textSecondary }}>
              View Mode:
            </span>
            <div className="flex items-center rounded-lg border p-0.5" style={{ borderColor: T.border, background: T.surfaceSunken }}>
              <button
                type="button"
                onClick={() => setMatrixOption("n_over_N")}
                className="px-2.5 py-1 rounded text-xs font-medium transition-all"
                style={{
                  background: matrixOption === "n_over_N" ? T.accent : "transparent",
                  color: matrixOption === "n_over_N" ? T.textOnAccent : T.textSecondary,
                }}
              >
                n/N (Default Syllabus & AAP)
              </button>
              <button
                type="button"
                onClick={() => setMatrixOption("levels")}
                className="px-2.5 py-1 rounded text-xs font-medium transition-all"
                style={{
                  background: matrixOption === "levels" ? T.accent : "transparent",
                  color: matrixOption === "levels" ? T.textOnAccent : T.textSecondary,
                }}
              >
                Level 1/2/3 (Secondary View)
              </button>
            </div>
          </div>
        </div>

        <div className="p-4 space-y-6">
          {/* CO-PO Matrix */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <h4 className="text-xs font-semibold" style={{ color: T.textPrimary }}>
                CO-PO Alignment Matrix (1.d)
              </h4>
              <span className="text-[10px] italic" style={{ color: T.textMuted }}>
                Rule: PO Row Total must equal mapped LO count. Total table points = N.
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-center text-xs" style={{ border: `1px solid ${T.border}` }}>
                <thead>
                  <tr style={{ background: T.surfaceSunken }}>
                    <th className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary, width: 60 }}>
                      CO
                    </th>
                    <th className="p-1 border font-semibold" style={{ borderColor: T.border, color: T.textPrimary, width: 60 }}>
                      LOs
                    </th>
                    {pos.map((p) => (
                      <th
                        key={p.id}
                        className="p-1.5 border font-semibold"
                        style={{ borderColor: T.border, color: T.textPrimary, width: 44 }}
                        title={`${p.id}: ${p.name}`}
                      >
                        {p.id}
                      </th>
                    ))}
                    <th className="p-1.5 border font-semibold" style={{ borderColor: T.border, color: T.textPrimary, width: 60 }}>
                      Row Total
                    </th>
                    <th className="p-1.5 border font-semibold" style={{ borderColor: T.border, color: T.textPrimary, width: 90 }}>
                      Validation
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {cos.map((c) => {
                    const mappedCount = los.filter((l) => (l.co_tags || l.co_ids || []).includes(c.co_id)).length;
                    let rowSum = 0;
                    pos.forEach((p) => {
                      const cellVal = String(derived.co_po_matrix?.[c.co_id]?.[p.id] ?? "-");
                      if (cellVal.includes("/")) {
                        const pts = parseInt(cellVal.split("/")[0], 10);
                        if (!isNaN(pts)) rowSum += pts;
                      }
                    });

                    const rowErrors = validation.row_errors?.[c.co_id] || [];
                    const hasRowError = rowErrors.length > 0 || (rowSum !== mappedCount && mappedCount > 0);

                    return (
                      <tr key={c.co_id} style={{ borderBottom: `1px solid ${T.border}` }}>
                        <td className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary }}>
                          {c.co_id}
                        </td>
                        <td className="p-1 border font-mono font-medium" style={{ borderColor: T.border, color: T.textSecondary }}>
                          {mappedCount}
                        </td>
                        {pos.map((p) => {
                          const val = matrixOption === "levels"
                            ? (derived.co_po_levels?.[c.co_id]?.[p.id] ?? "-")
                            : (derived.co_po_matrix?.[c.co_id]?.[p.id] ?? "-");
                          const isNonZero = val !== "-" && val !== 0 && val !== "0";
                          return (
                            <td
                              key={p.id}
                              onClick={() => isNonZero && setSelectedCell({ co_id: c.co_id, target_id: p.id, is_pso: false })}
                              className={`p-1.5 border font-mono transition-all ${
                                isNonZero ? "cursor-pointer font-bold hover:scale-105" : ""
                              }`}
                              style={{
                                borderColor: T.border,
                                background: isNonZero ? T.status.info.bg : "transparent",
                                color: isNonZero ? T.textAccent : T.textMuted,
                              }}
                              title={isNonZero ? "Click to view supporting LOs and PI evidence" : "No evidence link"}
                            >
                              {val}
                            </td>
                          );
                        })}
                        <td className="p-1.5 border font-mono font-bold" style={{ borderColor: T.border, color: T.textPrimary }}>
                          {rowSum}
                        </td>
                        <td className="p-1.5 border" style={{ borderColor: T.border }}>
                          {hasRowError ? (
                            <span
                              className="px-1.5 py-0.5 rounded text-[10px] font-semibold flex items-center justify-center gap-1"
                              style={{
                                background: T.status.danger.bg,
                                color: T.status.danger.text,
                              }}
                              title={rowErrors.join("; ") || `PO row total (${rowSum}) != mapped LOs (${mappedCount})`}
                            >
                              <AlertCircle className="w-3 h-3" /> Error
                            </span>
                          ) : (
                            <span
                              className="px-1.5 py-0.5 rounded text-[10px] font-semibold flex items-center justify-center gap-1"
                              style={{
                                background: T.status.success.bg,
                                color: T.status.success.text,
                              }}
                            >
                              <Check className="w-3 h-3" /> Pass
                            </span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* CO-PSO Matrix */}
          <div>
            <div className="flex items-center justify-between mb-2">
              <h4 className="text-xs font-semibold" style={{ color: T.textPrimary }}>
                CO-PSO Alignment Matrix (1.e)
              </h4>
              <span className="text-[10px] italic" style={{ color: T.textMuted }}>
                Rule: PSO Row Total must equal PO Row Total for each CO.
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-center text-xs" style={{ border: `1px solid ${T.border}` }}>
                <thead>
                  <tr style={{ background: T.surfaceSunken }}>
                    <th className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary, width: 60 }}>
                      CO
                    </th>
                    {psos.map((p) => (
                      <th
                        key={p.id}
                        className="p-1.5 border font-semibold"
                        style={{ borderColor: T.border, color: T.textPrimary, width: 70 }}
                        title={`${p.id}: ${p.name}`}
                      >
                        {p.id}
                      </th>
                    ))}
                    <th className="p-1.5 border font-semibold" style={{ borderColor: T.border, color: T.textPrimary, width: 70 }}>
                      PSO Total
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {cos.map((c) => {
                    let psoSum = 0;
                    psos.forEach((p) => {
                      const cellVal = String(derived.co_pso_matrix?.[c.co_id]?.[p.id] ?? "-");
                      if (cellVal.includes("/")) {
                        const pts = parseInt(cellVal.split("/")[0], 10);
                        if (!isNaN(pts)) psoSum += pts;
                      }
                    });

                    return (
                      <tr key={c.co_id} style={{ borderBottom: `1px solid ${T.border}` }}>
                        <td className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary }}>
                          {c.co_id}
                        </td>
                        {psos.map((p) => {
                          const val = matrixOption === "levels"
                            ? (derived.co_pso_levels?.[c.co_id]?.[p.id] ?? "-")
                            : (derived.co_pso_matrix?.[c.co_id]?.[p.id] ?? "-");
                          const isNonZero = val !== "-" && val !== 0 && val !== "0";
                          return (
                            <td
                              key={p.id}
                              onClick={() => isNonZero && setSelectedCell({ co_id: c.co_id, target_id: p.id, is_pso: true })}
                              className={`p-1.5 border font-mono transition-all ${
                                isNonZero ? "cursor-pointer font-bold hover:scale-105" : ""
                              }`}
                              style={{
                                borderColor: T.border,
                                background: isNonZero ? T.status.info.bg : "transparent",
                                color: isNonZero ? T.textAccent : T.textMuted,
                              }}
                              title={isNonZero ? "Click to view supporting LOs and PI evidence" : "No evidence link"}
                            >
                              {val}
                            </td>
                          );
                        })}
                        <td className="p-1.5 border font-mono font-bold" style={{ borderColor: T.border, color: T.textPrimary }}>
                          {psoSum}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Footnote Explanation */}
          <div
            className="p-3 rounded-lg border text-[11px] space-y-1"
            style={{
              background: T.surfaceSunken,
              borderColor: T.divider,
              color: T.textMuted,
            }}
          >
            <p className="font-semibold text-xs" style={{ color: T.textSecondary }}>
              Accreditation Footnote & Evidence Audit Rules:
            </p>
            {matrixOption === "levels" ? (
              <p>
                • <strong>Secondary Level 1/2/3 View:</strong> Discrete levels derived from supporting LO proportion:
                <span className="font-mono ml-1">Thresholds: share &ge; 50% &rarr; Level 3, share &ge; 25% &rarr; Level 2, share &gt; 0% &rarr; Level 1, 0% = "-". (Note: These thresholds are defaults).</span>
              </p>
            ) : (
              <p>
                • <strong>Default "n/N" Format (VIT published syllabi & AAP):</strong> Each CO-LO link is 1 point placed in one PO column (and one PSO column).
                <span className="font-mono ml-1">Cell shows n/N where n is points for that column and N is total points in PO table.</span>
              </p>
            )}
            <p>
              • <strong>Row-Sum Integrity:</strong> For every CO, PO row sum must equal mapped LO count, and PSO row sum must equal PO row sum.
            </p>
          </div>
        </div>
      </div>

      {/* Manual Faculty PI Modal */}
      {showAddPIModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-in fade-in"
          onClick={() => setShowAddPIModal(false)}
        >
          <div
            className="w-full max-w-md rounded-xl border p-5 shadow-2xl space-y-4"
            style={{
              background: T.pageBg,
              borderColor: T.border,
              color: T.textPrimary,
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between border-b pb-3" style={{ borderColor: T.divider }}>
              <div>
                <h3 className="font-bold text-sm" style={{ color: T.textPrimary }}>
                  Add Faculty Performance Indicator (PI)
                </h3>
                <p className="text-[11px] mt-0.5" style={{ color: T.textMuted }}>
                  Add an officially approved PI code for missing POs. Never invented.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowAddPIModal(false)}
                className="text-xs px-2 py-1 rounded hover:bg-black/5"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleAddFacultyPI} className="space-y-3">
              <div>
                <label className="block text-[11px] font-semibold mb-1" style={{ color: T.textSecondary }}>
                  PI Code (x.y.z format, e.g. 6.1.1 or 7.1.1):
                </label>
                <input
                  type="text"
                  value={newPICode}
                  onChange={(e) => setNewPICode(e.target.value)}
                  placeholder="e.g. 6.1.1"
                  required
                  className="w-full px-3 py-1.5 rounded-lg border text-xs font-mono"
                  style={{
                    background: T.surfaceRaised,
                    borderColor: T.border,
                    color: T.textPrimary,
                  }}
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold mb-1" style={{ color: T.textSecondary }}>
                  Bloom Taxonomy Level:
                </label>
                <select
                  value={newPIBloom}
                  onChange={(e) => setNewPIBloom(e.target.value)}
                  className="w-full px-3 py-1.5 rounded-lg border text-xs"
                  style={{
                    background: T.surfaceRaised,
                    borderColor: T.border,
                    color: T.textPrimary,
                  }}
                >
                  <option value="Remembering">Remembering</option>
                  <option value="Understanding">Understanding</option>
                  <option value="Applying">Applying</option>
                  <option value="Analyzing">Analyzing</option>
                  <option value="Evaluating">Evaluating</option>
                  <option value="Creating">Creating</option>
                </select>
              </div>

              <div>
                <label className="block text-[11px] font-semibold mb-1" style={{ color: T.textSecondary }}>
                  PI Description (as approved by Department):
                </label>
                <textarea
                  value={newPIText}
                  onChange={(e) => setNewPIText(e.target.value)}
                  placeholder="Enter exact description approved by faculty..."
                  rows={3}
                  required
                  className="w-full px-3 py-1.5 rounded-lg border text-xs"
                  style={{
                    background: T.surfaceRaised,
                    borderColor: T.border,
                    color: T.textPrimary,
                  }}
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-2 border-t" style={{ borderColor: T.divider }}>
                <button
                  type="button"
                  onClick={() => setShowAddPIModal(false)}
                  className="px-3 py-1.5 rounded-lg border text-xs font-medium"
                  style={{ borderColor: T.border, color: T.textSecondary }}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={addingPI}
                  className="px-4 py-1.5 rounded-lg text-xs font-semibold shadow-sm flex items-center gap-1.5"
                  style={{
                    background: T.accent,
                    color: T.textOnAccent,
                  }}
                >
                  {addingPI && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                  Add PI to Catalogue
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* 5. AUDIT EVIDENCE DRILL-DOWN MODAL / DRAWER */}
      {selectedCell && cellDetails && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-in fade-in"
          onClick={() => setSelectedCell(null)}
        >
          <div
            className="w-full max-w-xl rounded-xl border p-5 shadow-2xl space-y-4 max-h-[85vh] overflow-y-auto"
            style={{
              background: T.pageBg,
              borderColor: T.border,
              color: T.textPrimary,
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-start justify-between border-b pb-3" style={{ borderColor: T.divider }}>
              <div>
                <span className="text-[10px] font-mono font-semibold uppercase tracking-wider" style={{ color: T.textAccent }}>
                  Accreditation Audit Evidence
                </span>
                <h3 className="font-bold text-sm mt-0.5" style={{ color: T.textPrimary }}>
                  Alignment Trace: {cellDetails.co_id} ➔ {cellDetails.target_id}
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setSelectedCell(null)}
                className="p-1 rounded text-xs font-mono border hover:bg-slate-700/20"
                style={{ borderColor: T.border, color: T.textMuted }}
              >
                ✕
              </button>
            </div>

            {/* Target Outcome Info */}
            <div className="p-3 rounded-lg border space-y-1" style={{ background: T.surfaceSunken, borderColor: T.border }}>
              <div className="font-semibold text-xs" style={{ color: T.textPrimary }}>
                {cellDetails.target_id}: {cellDetails.targetObj?.name || cellDetails.target_id}
              </div>
              <p className="text-[11px]" style={{ color: T.textSecondary }}>
                {cellDetails.targetObj?.description || "Description from programme catalogue"}
              </p>
            </div>

            {/* CO Info */}
            <div className="p-3 rounded-lg border space-y-1" style={{ background: T.surfaceSunken, borderColor: T.border }}>
              <div className="font-semibold text-xs flex items-center justify-between" style={{ color: T.textPrimary }}>
                <span>{cellDetails.co_id}</span>
                {cellDetails.co?.blooms_level && (
                  <span className="px-1.5 py-0.5 rounded text-[10px] uppercase font-mono border" style={{ borderColor: T.divider, color: T.textMuted }}>
                    Bloom: {cellDetails.co.blooms_level}
                  </span>
                )}
              </div>
              <p className="text-[11px]" style={{ color: T.textSecondary }}>
                {cellDetails.co?.statement}
              </p>
            </div>

            {/* Evidence Supporting LOs */}
            <div>
              <div className="flex items-center justify-between mb-2">
                <span className="font-semibold text-xs" style={{ color: T.textPrimary }}>
                  Supporting Learning Outcomes ({cellDetails.supportingLOsList.length}):
                </span>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded border" style={{ background: T.status.info.bg, color: T.textAccent, borderColor: T.status.info.border }}>
                  Mapping Score: {cellDetails.evidence?.value ?? "-"} ({cellDetails.evidence?.rule || "Derived"})
                </span>
              </div>

              <div className="space-y-2">
                {cellDetails.supportingLOsList.map((supLo: any) => (
                  <div
                    key={supLo.lo_id}
                    className="p-3 rounded-lg border space-y-1.5"
                    style={{ background: T.surfaceRaised, borderColor: T.border }}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-mono font-semibold text-[11px]" style={{ color: T.textPrimary }}>
                        {supLo.lo_id} (Module {supLo.module_number})
                      </span>
                      <div className="flex items-center gap-1">
                        {(supLo.pi_tags || []).map((pi: string) => (
                          <span
                            key={pi}
                            className="px-1.5 py-0.2 rounded text-[10px] font-mono border"
                            style={{ background: T.surfaceSunken, borderColor: T.divider, color: T.textAccent }}
                          >
                            {pi}
                          </span>
                        ))}
                      </div>
                    </div>
                    <p className="text-[11px]" style={{ color: T.textSecondary }}>
                      {supLo.statement}
                    </p>

                    {/* Primary PO Attribution Note */}
                    <div className="p-2 rounded bg-slate-800/40 border border-slate-700/50 text-[10px] space-y-0.5 mt-1">
                      <div className="font-semibold text-emerald-400">
                        Primary PO Attribution: {cellDetails.target_id}
                      </div>
                      <div className="text-slate-300">
                        {supLo.primary_po_rule || (
                          supLo.primary_pi_id
                            ? `Primary PI ${supLo.primary_pi_id} maps directly to ${cellDetails.target_id}`
                            : `Assigned to ${cellDetails.target_id} via Primary PO Rule (1 LO = 1 PO point)`
                        )}
                      </div>
                    </div>

                    {supLo.suggestion_reason && (
                      <p className="text-[10px] italic border-t pt-1" style={{ borderColor: T.divider, color: T.textMuted }}>
                        Reason: "{supLo.suggestion_reason}"
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>

            <div className="flex justify-end pt-2">
              <button
                type="button"
                onClick={() => setSelectedCell(null)}
                className="px-4 py-1.5 rounded-lg border font-medium text-xs shadow-sm"
                style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textPrimary }}
              >
                Close Audit View
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 6. SAVE BAR */}
      <div className="flex items-center justify-between pt-4 border-t" style={{ borderColor: T.divider }}>
        <span className="text-xs font-medium" style={{ color: dirty ? T.status.warning.text : T.textMuted }}>
          {dirty ? "• Unsaved evidence changes (click Save to update downstream matrices)" : "All evidence mappings in sync"}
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
          Save Evidence Changes
        </button>
      </div>
    </div>
  );
}
