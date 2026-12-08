import { useEffect } from "react";
import { Check } from "lucide-react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { useTheme } from "../context/ThemeContext";

const ACTIVE_COURSE_KEY = "coursecraft_active_course";

function readSavedCourse(): string | null {
  try {
    return localStorage.getItem(ACTIVE_COURSE_KEY);
  } catch {
    return null;
  }
}

interface Step {
  label: string;
  status: "completed" | "active" | "pending";
  path: string;
}

interface PipelineStepperProps {
  currentStep: number;
}

export function PipelineStepper({ currentStep }: PipelineStepperProps) {
  const T = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const urlCourseId = searchParams.get("course");
  const isUploadPage = location.pathname === "/upload";
  const courseId = urlCourseId ?? (isUploadPage ? null : readSavedCourse());

  useEffect(() => {
    if (urlCourseId) {
      try {
        localStorage.setItem(ACTIVE_COURSE_KEY, urlCourseId);
      } catch {
        /* storage unavailable - nothing to remember */
      }
      return;
    }
    if (isUploadPage) return;
    const saved = readSavedCourse();
    if (saved) {
      const params = new URLSearchParams(location.search);
      params.set("course", saved);
      navigate(`${location.pathname}?${params.toString()}`, { replace: true });
    }
  }, [urlCourseId, isUploadPage, location.pathname, location.search, navigate]);

  const stepDefs: { label: string; path: string }[] = [
    { label: "Upload",     path: "/upload" },
    { label: "Processing", path: "/processing" },
    { label: "Agents",     path: "/agents" },
    { label: "Evaluation", path: "/evaluator" },
    { label: "Review",     path: "/review" },
    { label: "Assembly",   path: "/assembly" },
    { label: "Output",     path: "/output" },
  ];

  const steps: Step[] = stepDefs.map((s, index) => ({
    ...s,
    status: currentStep > index ? "completed" : currentStep === index ? "active" : "pending",
  }));

  const handleStepClick = (step: Step) => {
    if (step.status !== "completed") return;
    const query = courseId ? `?course=${courseId}` : "";
    navigate(`${step.path}${query}`);
  };

  return (
    <div
      className="w-full px-4 sm:px-6 lg:px-8 py-3.5 flex-shrink-0 overflow-x-auto transition-colors"
      style={{
        background: T.surfaceRaised,
        borderBottom: `1px solid ${T.border}`,
      }}
    >
      <div className="flex items-center justify-between max-w-[1200px] mx-auto min-w-[520px]">
        {steps.map((step, index) => {
          const isCompleted = step.status === "completed";
          const isActive = step.status === "active";
          return (
            <div key={index} className="flex items-center flex-1">
              <div
                className="flex flex-col items-center select-none"
                onClick={() => handleStepClick(step)}
                style={{ cursor: isCompleted ? "pointer" : "default" }}
                role={isCompleted ? "button" : undefined}
                aria-disabled={!isCompleted}
              >
                <div
                  className="w-8 h-8 rounded-full flex items-center justify-center transition-all relative"
                  style={{
                    background: isCompleted ? T.accent : isActive ? T.status.info.bg : T.surfaceSunken,
                    border: isActive
                      ? `2px solid ${T.accent}`
                      : isCompleted
                      ? `1px solid ${T.accent}`
                      : `1px solid ${T.border}`,
                    boxShadow: isActive ? `0 0 0 4px ${T.status.info.bg}` : "none",
                  }}
                >
                  {isCompleted ? (
                    <Check className="w-3.5 h-3.5" style={{ color: T.textOnAccent }} strokeWidth={2.5} />
                  ) : isActive ? (
                    <div className="w-2 h-2 rounded-full" style={{ background: T.accent }} />
                  ) : (
                    <span className="text-xs font-medium" style={{ color: T.textMuted }}>
                      {index + 1}
                    </span>
                  )}
                </div>
                <span
                  className="mt-1.5 text-xs font-medium transition-colors"
                  style={{
                    color: isActive ? T.text : isCompleted ? T.textAccent : T.textMuted,
                  }}
                >
                  {step.label}
                </span>
              </div>
              {index < steps.length - 1 && (
                <div
                  className="flex-1 h-px mx-3 -mt-5 transition-colors"
                  style={{
                    background: isCompleted ? T.accent : T.border,
                  }}
                />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}