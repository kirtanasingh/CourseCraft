import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { MOTION_DURATION, usePrefersReducedMotion } from "../../lib/motion";

const SESSION_KEY = "coursecraft_landing_boot_seen";

interface BootIntroOverlayProps {
  onComplete?: () => void;
}

export function BootIntroOverlay({ onComplete }: BootIntroOverlayProps) {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();

  const [visible, setVisible] = useState<boolean>(() => {
    if (typeof window === "undefined") return false;
    try {
      const params = new URLSearchParams(window.location.search);
      if (params.get("skip_intro") === "1") return false;
      if (params.get("replay_intro") === "1") return true;
      return sessionStorage.getItem(SESSION_KEY) !== "1";
    } catch {
      return false;
    }
  });
  const [fading, setFading] = useState(false);
  const [pct, setPct] = useState(0);

  const dismiss = () => {
    try {
      sessionStorage.setItem(SESSION_KEY, "1");
    } catch {
      // Ignore storage failures
    }
    setFading(true);
    window.setTimeout(() => {
      setVisible(false);
      onComplete?.();
    }, reducedMotion ? 80 : MOTION_DURATION.slow);
  };

  useEffect(() => {
    if (!visible) return;
    if (reducedMotion) {
      dismiss();
      return;
    }

    try {
      sessionStorage.setItem(SESSION_KEY, "1");
    } catch {
      // Ignore
    }

    let raf = 0;
    const start = performance.now();
    const duration = 980;
    const tick = (now: number) => {
      const progress = Math.min((now - start) / duration, 1);
      setPct(Math.round(progress * 100));
      if (progress < 1) {
        raf = requestAnimationFrame(tick);
      }
    };
    raf = requestAnimationFrame(tick);

    const timer = window.setTimeout(dismiss, 1180);
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") dismiss();
    };
    window.addEventListener("keydown", onKey);

    return () => {
      cancelAnimationFrame(raf);
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [visible, reducedMotion]);

  if (!visible || typeof document === "undefined") return null;

  return createPortal(
    <div
      role="status"
      aria-live="polite"
      aria-label="CourseCraft initialization intro"
      className="flex items-center justify-center p-4"
      style={{
        position: "fixed",
        inset: 0,
        zIndex: 60,
        background: `color-mix(in srgb, ${T.pageBg} 92%, transparent)`,
        backdropFilter: "blur(8px)",
        opacity: fading ? 0 : 1,
        transition: `opacity ${MOTION_DURATION.slow}ms cubic-bezier(0.22, 1, 0.36, 1)`,
        pointerEvents: fading ? "none" : "auto",
      }}
    >
      <div
        className="w-full max-w-md rounded-2xl border p-6 sm:p-8 space-y-4 font-mono"
        style={{
          background: T.surface,
          borderColor: T.border,
          boxShadow: "var(--shadow-lg)",
        }}
      >
        <div className="flex items-center justify-between gap-2 text-xs" style={{ color: T.textMuted }}>
          <span>COURSECRAFT ENGINE</span>
          <button
            type="button"
            onClick={dismiss}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border text-xs font-sans font-medium cursor-pointer"
            style={{
              background: T.surfaceSunken,
              borderColor: T.border,
              color: T.textSecondary,
            }}
          >
            <span>Skip intro</span>
            <X className="w-3 h-3" aria-hidden="true" />
          </button>
        </div>

        <div className="space-y-1.5 text-xs sm:text-sm" style={{ color: T.textSecondary }}>
          <div>&gt; reading syllabus &amp; scheme PDF...</div>
          {pct >= 30 && <div>&gt; mapping outcomes (CO → LO → PO)...</div>}
          {pct >= 65 && <div>&gt; assembling 5 institutional documents...</div>}
        </div>

        <div className="flex items-center gap-3 pt-1">
          <div
            className="flex-1 h-2.5 rounded-full overflow-hidden border"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
          >
            <div
              className="h-full rounded-full"
              style={{
                width: `${pct}%`,
                background: T.accent,
                transition: "width 80ms linear",
              }}
            />
          </div>
          <span className="text-xs font-semibold tabular-nums w-10 text-right" style={{ color: T.text }}>
            {pct}%
          </span>
        </div>

        <div className="text-xs" style={{ color: pct >= 95 ? T.status.success.text : T.textMuted }}>
          {pct >= 95 ? "[ ready ]" : "[ initializing ]"}
        </div>
      </div>
    </div>,
    document.body
  );
}
