import React, { useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  Copy,
  Download,
  FileCheck,
  FileText,
  FolderOpen,
  Loader2,
  Trash2,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { Skeleton } from "./ui/skeleton";

export interface SavedPaperRow {
  id: string;
  title: string;
  exam_type: string;
  total_marks: number;
  questions_count: number;
  version: number;
  status: string;
  updated_at?: string | null;
}

interface SavedPapersTableProps {
  papers: SavedPaperRow[];
  loading?: boolean;
  activePaperId: string | null;
  bundleExportTarget: string | null;
  auditExportTarget: string | null;
  onOpen: (paperId: string) => void;
  onDownloadPaper: (paperId: string) => void;
  onDownloadAudit: (paperId: string) => void;
  onDownloadPaperAndAudit: (paperId: string) => void;
  onDuplicate: (paperId: string) => void;
  onDelete: (paperId: string) => Promise<void> | void;
}

function formatUpdatedDate(raw?: string | null): string {
  if (!raw) return "--";
  const dt = new Date(raw);
  if (Number.isNaN(dt.getTime())) return "--";
  return dt.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}

export function SavedPapersTable({
  papers,
  loading = false,
  activePaperId,
  bundleExportTarget,
  auditExportTarget,
  onOpen,
  onDownloadPaper,
  onDownloadAudit,
  onDownloadPaperAndAudit,
  onDuplicate,
  onDelete,
}: SavedPapersTableProps) {
  const T = useTheme();
  const CARD = T.cardStyle;
  const [openMenuId, setOpenMenuId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const handleOutside = (ev: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(ev.target as Node)) {
        setOpenMenuId(null);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, []);

  if (loading && (!papers || papers.length === 0)) {
    return (
      <div
        className="p-4 sm:p-5 rounded-2xl border space-y-3"
        style={{ ...CARD, borderColor: T.border }}
        aria-busy="true"
        aria-label="Loading saved question papers"
      >
        <div className="flex items-center justify-between gap-2">
          <Skeleton className="h-4 w-48" />
          <Skeleton className="h-3 w-56" />
        </div>
        <div className="rounded-xl border p-3 space-y-2.5" style={{ borderColor: T.border }}>
          {[0, 1, 2].map((i) => (
            <div key={i} className="flex items-center gap-3">
              <Skeleton className="h-4 flex-1" />
              <Skeleton className="h-4 w-16" />
              <Skeleton className="h-4 w-12" />
              <Skeleton className="h-5 w-14 rounded-full" />
              <Skeleton className="h-7 w-24 rounded-lg" />
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (!papers || papers.length === 0) return null;

  const handleConfirmDelete = async (id: string) => {
    setDeletingId(id);
    try {
      await onDelete(id);
    } finally {
      setDeletingId(null);
      setConfirmDeleteId(null);
    }
  };

  return (
    <div
      ref={containerRef}
      className="p-4 sm:p-5 rounded-2xl border space-y-3"
      style={{ ...CARD, borderColor: T.border }}
      data-testid="saved-papers-table-card"
    >
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <FileText className="w-4 h-4 text-indigo-500 shrink-0" />
          <span className="text-xs font-bold uppercase tracking-wider" style={{ color: T.textMuted }}>
            Saved Papers for Course ({papers.length})
          </span>
        </div>
        <span className="text-xs" style={{ color: T.textSecondary }}>
          Audit &amp; Paper + Audit always reflect the latest saved questions and marks
        </span>
      </div>

      <div className="overflow-x-auto rounded-xl border" style={{ borderColor: T.border }}>
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr style={{ background: T.surfaceSunken, borderBottom: `1px solid ${T.border}`, color: T.textMuted }}>
              <th className="py-2.5 px-3 font-semibold min-w-[210px]">Paper name</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Exam</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Marks</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Questions</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Version</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Status</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap">Updated</th>
              <th className="py-2.5 px-3 font-semibold whitespace-nowrap text-right">Actions</th>
            </tr>
          </thead>
          <tbody>
            {papers.map((sp) => {
              const isCurrent = activePaperId === sp.id;
              const isBusyBundle = bundleExportTarget === sp.id;
              const isBusyAudit = auditExportTarget === sp.id;
              const isMenuOpen = openMenuId === sp.id;
              const isConfirmingDel = confirmDeleteId === sp.id;
              const isDeleting = deletingId === sp.id;

              return (
                <tr
                  key={sp.id}
                  style={{
                    background: isCurrent ? (T.isDark ? "rgba(99,102,241,0.08)" : "rgba(79,70,229,0.04)") : "transparent",
                    borderBottom: `1px solid ${T.border}`,
                  }}
                >
                  <td className="py-2.5 px-3 font-medium align-middle" style={{ color: T.text }}>
                    <div className="line-clamp-2 break-words" title={sp.title}>
                      {sp.title}
                    </div>
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle" style={{ color: T.textSecondary }}>
                    {sp.exam_type}
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle font-mono" style={{ color: T.text }}>
                    {sp.total_marks}
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle font-mono" style={{ color: T.text }}>
                    {sp.questions_count ?? 0}
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle">
                    <span
                      className="px-2 py-0.5 rounded font-semibold"
                      style={{ background: T.surfaceRaised, color: T.textAccent, border: `1px solid ${T.border}` }}
                    >
                      v{sp.version || 1}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle">
                    <span
                      className="px-2 py-0.5 rounded font-medium"
                      style={{ background: T.status.info.bg, color: T.status.info.text }}
                    >
                      {sp.status || "Draft"}
                    </span>
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle" style={{ color: T.textSecondary }}>
                    {formatUpdatedDate(sp.updated_at)}
                  </td>
                  <td className="py-2.5 px-3 whitespace-nowrap align-middle text-right">
                    {isConfirmingDel ? (
                      <div className="inline-flex items-center gap-1.5">
                        <span className="text-[11px] font-medium" style={{ color: T.status.danger.text }}>
                          Delete?
                        </span>
                        <button
                          type="button"
                          onClick={() => void handleConfirmDelete(sp.id)}
                          disabled={isDeleting}
                          className="px-2 py-1 rounded text-[11px] font-semibold cursor-pointer"
                          style={{ background: T.status.danger.bg, color: T.status.danger.text, border: `1px solid ${T.status.danger.border}` }}
                        >
                          {isDeleting ? "Deleting..." : "Confirm"}
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="px-2 py-1 rounded text-[11px] font-medium border cursor-pointer"
                          style={{ background: T.surfaceRaised, borderColor: T.border, color: T.text }}
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <div className="inline-flex items-center justify-end gap-1.5 relative">
                        <button
                          type="button"
                          onClick={() => onOpen(sp.id)}
                          className="px-2.5 py-1.5 rounded-lg text-xs font-medium border inline-flex items-center gap-1 cursor-pointer"
                          style={{ background: T.surfaceRaised, borderColor: T.border, color: T.text }}
                          title="Open paper in Studio"
                        >
                          <FolderOpen className="w-3.5 h-3.5" /> Open
                        </button>

                        <div className="relative inline-block">
                          <button
                            type="button"
                            disabled={!sp.questions_count || isBusyBundle || isBusyAudit}
                            onClick={() => setOpenMenuId(isMenuOpen ? null : sp.id)}
                            className="px-2.5 py-1.5 rounded-lg text-xs font-semibold inline-flex items-center gap-1 shadow-sm cursor-pointer"
                            style={{
                              background: sp.questions_count ? T.accent : T.surfaceRaised,
                              color: sp.questions_count ? T.textOnAccent : T.textMuted,
                              opacity: sp.questions_count ? 1 : 0.5,
                            }}
                          >
                            {isBusyBundle || isBusyAudit ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <Download className="w-3.5 h-3.5" />
                            )}
                            Download
                            <ChevronDown className="w-3 h-3" />
                          </button>

                          {isMenuOpen && (
                            <div
                              className="cc-scale-in absolute right-0 mt-1 w-48 rounded-xl border shadow-lg py-1 z-30 text-left"
                              style={{ background: T.surfaceRaised, borderColor: T.border }}
                            >
                              <button
                                type="button"
                                onClick={() => {
                                  setOpenMenuId(null);
                                  onDownloadPaper(sp.id);
                                }}
                                className="w-full px-3 py-2 text-xs font-medium flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                style={{ color: T.text }}
                              >
                                <Download className="w-3.5 h-3.5" /> Download Paper (.docx)
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setOpenMenuId(null);
                                  onDownloadAudit(sp.id);
                                }}
                                className="w-full px-3 py-2 text-xs font-medium flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                style={{ color: T.text }}
                              >
                                <FileCheck className="w-3.5 h-3.5" /> Download Audit (.docx)
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setOpenMenuId(null);
                                  onDownloadPaperAndAudit(sp.id);
                                }}
                                className="w-full px-3 py-2 text-xs font-semibold flex items-center gap-2 hover:opacity-80 cursor-pointer"
                                style={{ color: T.textAccent }}
                              >
                                <Download className="w-3.5 h-3.5" /> Download Paper + Audit
                              </button>
                            </div>
                          )}
                        </div>

                        <button
                          type="button"
                          onClick={() => onDuplicate(sp.id)}
                          className="p-1.5 rounded-lg border cursor-pointer"
                          style={{ background: T.surfaceRaised, borderColor: T.border, color: T.text }}
                          title="Duplicate paper as next version"
                        >
                          <Copy className="w-3.5 h-3.5" />
                        </button>

                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(sp.id)}
                          className="p-1.5 rounded-lg border cursor-pointer"
                          style={{ background: T.surfaceRaised, borderColor: T.border, color: T.status.danger.text }}
                          title="Delete saved paper"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
