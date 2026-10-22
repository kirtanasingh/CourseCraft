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

  // Remember the active course whenever the URL carries it, and restore it
  // to the URL if a screen navigated here without it. Skipped on /upload so
  // that starting a brand-new course never inherits the previous one.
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
      className="w-full px-8 py-4 flex-shrink-0"
      style={{
        background: T.isDark ? "#0C0D24" : "#FFFFFF",
        borderBottom: `1px solid ${T.isDark ? "#1E2050" : "#E2E8F0"}`,
      }}
    >
      <div className="flex items-center justify-between max-w-4xl mx-auto">
        {steps.map((step, index) => (
          <div key={index} className="flex items-center flex-1">
            <div
              className="flex flex-col items-center"
              onClick={() => handleStepClick(step)}
              style={{ cursor: step.status === "completed" ? "pointer" : "default" }}
              role={step.status === "completed" ? "button" : undefined}
              aria-disabled={step.status !== "completed"}
            >
              <div
                className="w-8 h-8 rounded-full flex items-center justify-center transition-all relative"
                style={{
                  background:
                    step.status === "completed"
                      ? "#4F46E5"
                      : step.status === "active"
                      ? "#818CF8"
                      : "transparent",
                  border:
                    step.status === "pending"
                      ? `2px solid ${T.isDark ? "#2D3167" : "#CBD5E1"}`
                      : "none",
                  boxShadow:
                    step.status === "active"
                      ? "0 0 0 4px rgba(129,140,248,0.2)"
                      : "none",
                }}
              >
                {step.status === "completed" ? (
                  <Check className="w-3.5 h-3.5 text-white" strokeWidth={2.5} />
                ) : step.status === "active" ? (
                  <div className="w-2 h-2 rounded-full bg-white" />
                ) : (
                  <span className="text-xs" style={{ color: T.isDark ? "#2D3167" : "#CBD5E1" }}>
                    {index + 1}
                  </span>
                )}
              </div>
              <span
                className="mt-1.5 text-xs font-medium"
                style={{
                  color:
                    step.status === "completed"
                      ? "#4F46E5"
                      : step.status === "active"
                      ? "#818CF8"
                      : T.isDark ? "#2D3167" : "#94A3B8",
                }}
              >
                {step.label}
              </span>
            </div>
            {index < steps.length - 1 && (
              <div
                className="flex-1 h-px mx-3 -mt-5"
                style={{
                  background:
                    step.status === "completed"
                      ? "#4F46E5"
                      : T.isDark ? "#1E2050" : "#E2E8F0",
                }}
              />
            )}
          </div>
        ))}
      </div>
    </div>
  );
}