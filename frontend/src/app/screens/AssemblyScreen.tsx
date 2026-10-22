import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { PipelineStepper } from "../components/PipelineStepper";
import { CheckCircle2, Loader2, FileText, Table2, Archive } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

type StepStatus = "completed" | "active" | "pending";

interface Step {
  label: string;
  sub: string;
  status: StepStatus;
}

const INITIAL_STEPS: Step[] = [
  { label: "Merging all 14 approved sections",          sub: "Combining faculty-approved content",              status: "completed" },
  { label: "Generating CO-PO mapping tables",           sub: "Building correlation matrices",                  status: "completed" },
  { label: "Building lesson plan Excel workbook",       sub: "Structuring 30-lecture weekly schedule",         status: "active"    },
  { label: "Creating NBA annexure document",            sub: "Formatting accreditation annexures A–F",         status: "pending"   },
  { label: "Compiling full AAP DOCX with formatting",  sub: "Applying institution styles and headers",        status: "pending"   },
  { label: "Creating final ZIP bundle",                 sub: "Packaging all files for download",               status: "pending"   },
];

// CARD style is now dynamic via useTheme()

const FILES = [
  {
    icon: FileText,
    iconBg: "#4F46E5",
    name: "AAP_SoftComputing_2026.docx",
    detail: "Full Academic Administration Plan",
    size: "1.2 MB",
    statusLabel: "Generating...",
    statusColor: "#818CF8",
    statusBg: "rgba(79,70,229,0.15)",
  },
  {
    icon: Table2,
    iconBg: "#10B981",
    name: "LessonPlan_SoftComputing.xlsx",
    detail: "30-lecture weekly plan with CO mapping",
    size: "340 KB",
    statusLabel: "Queued",
    statusColor: "#475569",
    statusBg: "#0D1117",
  },
  {
    icon: Archive,
    iconBg: "#64748B",
    name: "PPN_Complete_Bundle.zip",
    detail: "All documents in one bundle",
    size: "—",
    statusLabel: "Queued",
    statusColor: "#475569",
    statusBg: "#0D1117",
  },
];

export function AssemblyScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const [steps, setSteps] = useState<Step[]>(INITIAL_STEPS);
  const [progress, setProgress] = useState(33);

  useEffect(() => {
    let stepIdx = 2; // start from the active one
    const tick = setInterval(() => {
      setSteps((prev) => {
        const next = [...prev];
        if (stepIdx < next.length) {
          next[stepIdx] = { ...next[stepIdx], status: "completed" };
          if (stepIdx + 1 < next.length) {
            next[stepIdx + 1] = { ...next[stepIdx + 1], status: "active" };
          }
          stepIdx++;
        } else {
          clearInterval(tick);
          setTimeout(() => navigate("/output"), 1000);
        }
        return next;
      });
      setProgress((p) => Math.min(100, p + Math.round(67 / (INITIAL_STEPS.length - 2))));
    }, 1800);
    return () => clearInterval(tick);
  }, [navigate]);

  const completed = steps.filter((s) => s.status === "completed").length;

  return (
    <div className="h-full flex flex-col" style={{ background: T.pageBg, transition: "background 200ms" }}>
      <PipelineStepper currentStep={5} />

      <div className="flex-1 p-8 overflow-auto">
        <div className="max-w-6xl mx-auto">

          {/* Header */}
          <div className="mb-7">
            <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>Assembling Your Documents</h1>
            <p className="text-sm mt-1" style={{ color: T.textSecondary }}>Compiling all 14 approved sections into final files</p>
          </div>

          {/* Two column layout */}
          <div className="grid gap-6" style={{ gridTemplateColumns: "60% 40%" }}>

            {/* LEFT — Assembly steps */}
            <div className="rounded-2xl p-6" style={{ ...T.cardStyle }}>
              <h2 className="font-medium mb-5" style={{ color: T.textPrimary, fontSize: 15 }}>Assembly Progress</h2>

              <div className="flex flex-col divide-y" style={{ borderColor: T.divider }}>
                {steps.map((step, i) => {
                  const isCompleted = step.status === "completed";
                  const isActive    = step.status === "active";
                  return (
                    <div
                      key={i}
                      className="flex items-center gap-4 py-4"
                      style={{ minHeight: 56 }}
                    >
                      {/* Step circle */}
                      <div className="flex-shrink-0">
                        {isCompleted && (
                          <div
                            className="w-7 h-7 rounded-full flex items-center justify-center"
                            style={{ background: "#4F46E5" }}
                          >
                            <CheckCircle2 className="w-4 h-4 text-white" />
                          </div>
                        )}
                        {isActive && (
                          <div
                            className="w-7 h-7 rounded-full flex items-center justify-center"
                            style={{ background: "rgba(79,70,229,0.15)", border: "2px solid #4F46E5" }}
                          >
                            <Loader2 className="w-3.5 h-3.5 animate-spin" style={{ color: "#818CF8" }} />
                          </div>
                        )}
                        {step.status === "pending" && (
                          <div
                            className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-medium"
                            style={{ border: `2px solid ${T.divider}`, color: T.textMuted }}
                          >
                            {i + 1}
                          </div>
                        )}
                      </div>

                      {/* Labels */}
                      <div className="flex-1 min-w-0">
                        <p
                          className="text-sm font-medium leading-tight"
                          style={{ color: isActive || isCompleted ? T.textPrimary : T.textMuted }}
                        >
                          {step.label}
                        </p>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>{step.sub}</p>
                      </div>

                      {/* Status badge */}
                      <span
                        className="text-xs px-2.5 py-1 rounded-full font-medium flex-shrink-0"
                        style={
                          isCompleted
                            ? { background: "#052E16", color: "#34D399" }
                            : isActive
                            ? { background: "rgba(79,70,229,0.15)", color: "#818CF8" }
                            : { background: "#0D1117", color: "#475569" }
                        }
                      >
                        {isCompleted ? "Completed" : isActive ? "In Progress" : "Pending"}
                      </span>
                    </div>
                  );
                })}
              </div>

              {/* Progress bar */}
              <div className="mt-5">
                <div className="h-1 rounded-full overflow-hidden" style={{ background: T.divider }}>
                  <div
                    className="h-full rounded-full transition-all duration-700"
                    style={{ width: `${progress}%`, background: "#4F46E5" }}
                  />
                </div>
                <div className="flex justify-end mt-1.5">
                  <span style={{ color: T.textMuted, fontSize: 12 }}>
                    {completed < INITIAL_STEPS.length ? "Estimated 45 seconds remaining" : "Complete"}
                  </span>
                </div>
              </div>
            </div>

            {/* RIGHT — Output files */}
            <div className="rounded-2xl p-6" style={{ ...T.cardStyle }}>
              <h2 className="font-medium mb-4" style={{ color: T.textPrimary, fontSize: 15 }}>Output Files</h2>

              <div className="flex flex-col divide-y" style={{ borderColor: T.divider }}>
                {FILES.map((f, i) => {
                  const Icon = f.icon;
                  return (
                    <div key={i} className="flex items-center gap-3 py-4" style={{ minHeight: 64 }}>
                      {/* Icon circle */}
                      <div
                        className="w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0"
                        style={{ background: f.iconBg }}
                      >
                        <Icon className="w-5 h-5 text-white" />
                      </div>

                      {/* File info */}
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium truncate" style={{ color: T.textPrimary }}>{f.name}</p>
                        <p className="text-xs mt-0.5 truncate" style={{ color: T.textSecondary }}>{f.detail}</p>
                      </div>

                      {/* Right: size + status */}
                      <div className="flex flex-col items-end gap-1 flex-shrink-0">
                        <span
                          className="text-xs px-2 py-0.5 rounded"
                          style={{ background: "#0D1117", color: "#475569", border: "1px solid #1E2050" }}
                        >
                          {f.size}
                        </span>
                        <span
                          className="text-xs px-2 py-0.5 rounded-full font-medium"
                          style={{ background: f.statusBg, color: f.statusColor }}
                        >
                          {f.statusLabel}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
