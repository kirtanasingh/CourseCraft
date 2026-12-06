import { useEffect, useRef, useState } from "react";
import { usePrefersReducedMotion } from "../../lib/motion";

export interface AnimatedNumberProps {
  value: number;
  durationMs?: number;
  decimals?: number;
  prefix?: string;
  suffix?: string;
  format?: (val: number) => string;
  className?: string;
}

/**
 * Counts smoothly from 0 (or previous value) to `value` within `durationMs` (<= 300ms default),
 * snapping immediately when `prefers-reduced-motion` is enabled.
 */
export function AnimatedNumber({
  value,
  durationMs = 280,
  decimals = 0,
  prefix = "",
  suffix = "",
  format,
  className = "",
}: AnimatedNumberProps) {
  const reduced = usePrefersReducedMotion();
  const safeTarget = Number.isFinite(value) ? value : 0;
  const [display, setDisplay] = useState<number>(reduced ? safeTarget : 0);
  const prevRef = useRef<number>(reduced ? safeTarget : 0);

  useEffect(() => {
    if (reduced || durationMs <= 0) {
      prevRef.current = safeTarget;
      setDisplay(safeTarget);
      return;
    }

    const from = prevRef.current;
    const to = safeTarget;
    if (from === to) return;

    let frameId = 0;
    const start = performance.now();

    const step = (now: number) => {
      const elapsed = now - start;
      const progress = Math.min(1, elapsed / durationMs);
      // Ease out cubic
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = from + (to - from) * eased;
      setDisplay(current);

      if (progress < 1) {
        frameId = requestAnimationFrame(step);
      } else {
        prevRef.current = to;
        setDisplay(to);
      }
    };

    frameId = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frameId);
  }, [safeTarget, durationMs, reduced]);

  const rounded =
    decimals > 0
      ? Number(display.toFixed(decimals))
      : Math.round(display);

  const rendered = format
    ? format(rounded)
    : decimals > 0
      ? rounded.toFixed(decimals)
      : String(rounded);

  return (
    <span className={`tabular-nums ${className}`}>
      {prefix}
      {rendered}
      {suffix}
    </span>
  );
}
