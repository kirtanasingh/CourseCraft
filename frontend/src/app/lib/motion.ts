import { useEffect, useState, type CSSProperties } from "react";

export const MOTION_DURATION = {
  fast: 150,
  normal: 200,
  slow: 300,
} as const;

export const MOTION_EASE = {
  out: "cubic-bezier(0.16, 1, 0.3, 1)",
  standard: "cubic-bezier(0.2, 0, 0, 1)",
} as const;

/**
 * Returns true when the OS/browser prefers reduced motion.
 */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() => {
    if (typeof window === "undefined" || !window.matchMedia) return false;
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = () => setReduced(mq.matches);
    onChange();
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  return reduced;
}

/**
 * Computes inline CSS variables for staggered entrance without overflowing 240ms total delay.
 */
export function staggerStyle(index: number, stepMs = 35, maxDelayMs = 240): CSSProperties {
  const clamped = Math.min(Math.max(0, index) * stepMs, maxDelayMs);
  return {
    ["--cc-stagger-delay" as string]: `${clamped}ms`,
  };
}
