import React, { useEffect, useRef, useState } from "react";
import { staggerStyle, usePrefersReducedMotion } from "../../lib/motion";
import { cn } from "./utils";

export interface MotionBoxProps extends React.HTMLAttributes<HTMLDivElement> {
  variant?: "fade" | "slide-up" | "scale";
  delayMs?: number;
}

export function MotionBox({
  variant = "fade",
  delayMs = 0,
  className,
  style,
  children,
  ...props
}: MotionBoxProps) {
  const variantClass =
    variant === "slide-up"
      ? "cc-slide-up"
      : variant === "scale"
        ? "cc-scale-in"
        : "cc-fade-in";

  return (
    <div
      className={cn(variantClass, className)}
      style={{
        animationDelay: delayMs ? `${delayMs}ms` : undefined,
        ...style,
      }}
      {...props}
    >
      {children}
    </div>
  );
}

export interface StaggerItemProps extends React.HTMLAttributes<HTMLDivElement> {
  index: number;
  stepMs?: number;
  maxDelayMs?: number;
}

export function StaggerItem({
  index,
  stepMs = 35,
  maxDelayMs = 240,
  className,
  style,
  children,
  ...props
}: StaggerItemProps) {
  return (
    <div
      className={cn("cc-stagger-item", className)}
      style={{
        ...staggerStyle(index, stepMs, maxDelayMs),
        ...style,
      }}
      {...props}
    >
      {children}
    </div>
  );
}

export interface RevealOnScrollProps extends React.HTMLAttributes<HTMLDivElement> {
  delayMs?: number;
  threshold?: number;
}

/**
 * Reveals children once when scrolled into view (instant render under prefers-reduced-motion).
 */
export function RevealOnScroll({
  delayMs = 0,
  threshold = 0.08,
  className,
  style,
  children,
  ...props
}: RevealOnScrollProps) {
  const reduced = usePrefersReducedMotion();
  const ref = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(reduced);

  useEffect(() => {
    if (reduced) {
      setVisible(true);
      return;
    }
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold, rootMargin: "0px 0px -24px 0px" },
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, [reduced, threshold]);

  return (
    <div
      ref={ref}
      className={cn(visible ? "cc-slide-up" : "opacity-0 translate-y-2", className)}
      style={{
        animationDelay: visible && delayMs ? `${delayMs}ms` : undefined,
        ...style,
      }}
      {...props}
    >
      {children}
    </div>
  );
}
