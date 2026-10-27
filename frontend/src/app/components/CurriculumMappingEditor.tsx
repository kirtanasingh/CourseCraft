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
  pi_tags: string[];
  pso_tags?: string[];
  assessment_criteria?: string;
  status: "suggested" | "approved";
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
  };
  derived?: {
    co_to_modules?: Record<string, number[]>;
    co_to_los?: Record<string, string[]>;
    module_pis?: Record<string, string[]>;
    co_po_matrix?: Record<string, Record<string, any>>;
    co_pso_matrix?: Record<string, Record<string, any>>;
    cell_evidence?: Record<string, {
      supporting_los: string[];
      supporting_pis: string[];
      ratio: number;
      value: any;
      rule: string;
    }>;
    active_pis?: CataloguePI[];
  };
  catalogue?: ProgramCatalogue | null;
  validation?: {
    is_valid: boolean;
    errors: string[];
    warnings: string[];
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
  const [matrixOption, setMatrixOption] = useState<"option_b" | "option_a">("option_b");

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

  const markDirty = (updatedChain: any) => {
    setData((prev) => ({
      ...prev,
      chain: updatedChain,
    }));
    setDirty(true);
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

    const supportingLOsList = (evidence?.supporting_los || []).map((loId) =>
      los.find((l) => l.lo_id === loId)
    ).filter(Boolean);

    return {
      co,
      targetObj,
      evidence,
      supportingLOsList,
      co_id,
      target_id,
    };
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

      {/* 2. ACCREDITATION VALIDATION MESSAGES */}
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
                          {isSuggested ? (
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
                            {pis.map((p) => (
                              <option key={p.id} value={p.id}>
                                {p.id}: {p.text.slice(0, 50)}...
                              </option>
                            ))}
                          </select>
                          <div className="flex flex-wrap gap-1 mt-1">
                            {(lo.pi_tags || []).map((piId) => (
                              <span
                                key={piId}
                                className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-mono border"
                                style={{
                                  background: T.surfaceSunken,
                                  borderColor: T.divider,
                                  color: T.textPrimary,
                                }}
                              >
                                {piId}
                                <button
                                  type="button"
                                  onClick={() => {
                                    handleUpdateLO(globalIdx, {
                                      pi_tags: (lo.pi_tags || []).filter((t) => t !== piId),
                                    });
                                  }}
                                  className="text-red-400 hover:text-red-500"
                                >
                                  ×
                                </button>
                              </span>
                            ))}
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

                      {/* Model Suggestion Reason */}
                      {lo.suggestion_reason && (
                        <div
                          className="p-2 rounded text-[11px] border italic"
                          style={{
                            background: T.surfaceSunken,
                            borderColor: T.divider,
                            color: T.textMuted,
                          }}
                        >
                          <span className="font-semibold not-italic">Link Reason: </span>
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
              Click any non-zero matrix cell to trace the exact supporting LOs, tagged PIs, and Bloom taxonomy evidence.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[11px] font-medium" style={{ color: T.textSecondary }}>
              Aggregation Rule:
            </span>
            <div className="flex items-center rounded-lg border p-0.5" style={{ borderColor: T.border, background: T.surfaceSunken }}>
              <button
                type="button"
                onClick={() => setMatrixOption("option_b")}
                className="px-2.5 py-1 rounded text-xs font-medium transition-all"
                style={{
                  background: matrixOption === "option_b" ? T.accent : "transparent",
                  color: matrixOption === "option_b" ? T.textOnAccent : T.textSecondary,
                }}
              >
                Level 1/2/3 (Option B - Default)
              </button>
              <button
                type="button"
                onClick={() => setMatrixOption("option_a")}
                className="px-2.5 py-1 rounded text-xs font-medium transition-all"
                style={{
                  background: matrixOption === "option_a" ? T.accent : "transparent",
                  color: matrixOption === "option_a" ? T.textOnAccent : T.textSecondary,
                }}
              >
                Hours-Weighted (Option A)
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
                Rows: Course Outcomes | Columns: Programme Outcomes (PO1–PO12)
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-center text-xs" style={{ border: `1px solid ${T.border}` }}>
                <thead>
                  <tr style={{ background: T.surfaceSunken }}>
                    <th className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary, width: 80 }}>
                      CO
                    </th>
                    {pos.map((p) => (
                      <th
                        key={p.id}
                        className="p-1.5 border font-semibold"
                        style={{ borderColor: T.border, color: T.textPrimary, width: 48 }}
                        title={`${p.id}: ${p.name}`}
                      >
                        {p.id}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {cos.map((c) => (
                    <tr key={c.co_id} style={{ borderBottom: `1px solid ${T.border}` }}>
                      <td className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary }}>
                        {c.co_id}
                      </td>
                      {pos.map((p) => {
                        const val = derived.co_po_matrix?.[c.co_id]?.[p.id] ?? "-";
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
                    </tr>
                  ))}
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
                Rows: Course Outcomes | Columns: Programme Specific Outcomes (PSO1–PSO{psos.length || 4})
              </span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-center text-xs" style={{ border: `1px solid ${T.border}` }}>
                <thead>
                  <tr style={{ background: T.surfaceSunken }}>
                    <th className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary, width: 80 }}>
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
                  </tr>
                </thead>
                <tbody>
                  {cos.map((c) => (
                    <tr key={c.co_id} style={{ borderBottom: `1px solid ${T.border}` }}>
                      <td className="p-2 border font-semibold text-left" style={{ borderColor: T.border, color: T.textPrimary }}>
                        {c.co_id}
                      </td>
                      {psos.map((p) => {
                        const val = derived.co_pso_matrix?.[c.co_id]?.[p.id] ?? "-";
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
                    </tr>
                  ))}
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
              Calculation Footnote & Evidence Audit Rule:
            </p>
            <p>
              • <strong>Option B (Default Accreditation Formula):</strong> Level 1 (Low), Level 2 (Medium), Level 3 (High) derived from the proportion of supporting Learning Outcomes for that (CO, PO) pair:
              <span className="font-mono ml-1">Thresholds: &gt;60% = Level 3, &gt;25% = Level 2, &gt;0% = Level 1, 0% = "-"</span>.
            </p>
            <p>
              • <strong>Option A (Hours-Weighted Formula):</strong> Sum of module hours apportioned across each module's LOs:
              <span className="font-mono ml-1">Value = Σ (module_hours / count_LOs_in_module), displayed as value / total_hours</span>.
            </p>
            <p>
              • A cell is non-zero <strong>only if</strong> at least one verified supporting LO exists. Zero fallback to template sample matrix numbers.
            </p>
          </div>
        </div>
      </div>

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
