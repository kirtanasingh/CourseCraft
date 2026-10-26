import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { PipelineStepper } from "../components/PipelineStepper";
import { CheckCircle2, Loader2, FileText, Table2, Archive } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { StatusBadge, SizeBadge, type StatusVariant } from "../components/ThemeComponents";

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

interface FileItem {
  icon: typeof FileText;
  name: string;
  detail: string;
  size: string;
  statusLabel: string;
  variant: StatusVariant;
}

const FILES: FileItem[] = [
  {
    icon: FileText,
    name: "AAP_SoftComputing_2026.docx",
    detail: "Full Academic Administration Plan",
    size: "1.2 MB",
    statusLabel: "Generating...",
    variant: "running",
  },
  {
    icon: Table2,
    name: "LessonPlan_SoftComputing.xlsx",
    detail: "30-lecture weekly plan with CO mapping",
    size: "340 KB",
    statusLabel: "Queued",
    variant: "queued",
  },
  {
    icon: Archive,
    name: "PPN_Complete_Bundle.zip",
    detail: "All documents in one bundle",
    size: "—",
    statusLabel: "Queued",
    variant: "queued",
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
            <h1 className="text-2xl font-semibold" style={{ color: T.text }}>Assembling Your Documents</h1>
            <p className="text-sm mt-1" style={{ color: T.textSecondary }}>Compiling all 14 approved sections into final files</p>
          </div>

          {/* Two column layout */}
          <div className="grid gap-6 md:grid-cols-5">

            {/* LEFT — Assembly steps */}
            <div className="md:col-span-3 rounded-2xl p-6" style={{ ...T.cardStyle }}>
              <h2 className="font-medium mb-5" style={{ color: T.text, fontSize: 15 }}>Assembly Progress</h2>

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
                            style={{ background: T.status.success.bg, border: `1px solid ${T.status.success.border}` }}
                          >
                            <CheckCircle2 className="w-4 h-4" style={{ color: T.status.success.text }} />
                          </div>
                        )}
                        {isActive && (
                          <div
                            className="w-7 h-7 rounded-full flex items-center justify-center"
                            style={{ background: T.status.running.bg, border: `2px solid ${T.status.running.border}` }}
                          >
                            <Loader2 className="w-3.5 h-3.5 animate-spin" style={{ color: T.status.running.text }} />
                          </div>
                        )}
                        {step.status === "pending" && (
                          <div
                            className="w-7 h-7 rounded-full flex items-center justify-center text-xs font-medium"
                            style={{ background: T.surfaceSunken, border: `1px solid ${T.border}`, color: T.textMuted }}
                          >
                            {i + 1}
                          </div>
                        )}
                      </div>

                      {/* Labels */}
                      <div className="flex-1 min-w-0">
                        <p
                          className="text-sm font-medium leading-tight"
                          style={{ color: isActive || isCompleted ? T.text : T.textMuted }}
                        >
                          {step.label}
                        </p>
                        <p className="text-xs mt-0.5" style={{ color: T.textSecondary }}>{step.sub}</p>
                      </div>

                      {/* Status badge */}
                      <StatusBadge
                        variant={isCompleted ? "success" : isActive ? "running" : "pending"}
                        label={isCompleted ? "Completed" : isActive ? "In Progress" : "Pending"}
                      />
                    </div>
                  );
                })}
              </div>

              {/* Progress bar */}
              <div className="mt-5">
                <div className="h-1.5 rounded-full overflow-hidden" style={{ background: T.divider }}>
                  <div
                    className="h-full rounded-full transition-all duration-700"
                    style={{ width: `${progress}%`, background: T.accent }}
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
            <div className="md:col-span-2 rounded-2xl p-6" style={{ ...T.cardStyle }}>
              <h2 className="font-medium mb-4" style={{ color: T.text, fontSize: 15 }}>Output Files</h2>

              <div className="flex flex-col divide-y" style={{ borderColor: T.divider }}>
                {FILES.map((f, i) => {
                  const Icon = f.icon;
                  return (
                    <div key={i} className="flex items-center gap-3 py-4" style={{ minHeight: 64 }}>
                      {/* Icon circle */}
                      <div
                        className="w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0"
                        style={{ background: T.status.info.bg, border: `1px solid ${T.status.info.border}` }}
                      >
                        <Icon className="w-5 h-5" style={{ color: T.status.info.text }} />
                      </div>

                      {/* File info */}
                      <div className="flex-1 min-w-0">
                        <p className="text-sm font-medium truncate" style={{ color: T.text }}>{f.name}</p>
                        <p className="text-xs mt-0.5 truncate" style={{ color: T.textSecondary }}>{f.detail}</p>
                      </div>

                      {/* Right: size + status */}
                      <div className="flex flex-col items-end gap-1.5 flex-shrink-0">
                        <SizeBadge size={f.size} />
                        <StatusBadge variant={f.variant} label={f.statusLabel} />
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
