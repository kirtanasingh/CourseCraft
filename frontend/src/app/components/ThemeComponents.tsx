import React from "react";
import { CheckCircle2, Clock, AlertTriangle, AlertCircle, Info, Loader2, Minus } from "lucide-react";
import { useTheme } from "../context/ThemeContext";

export type StatusVariant =
  | "success"
  | "running"
  | "pending"
  | "queued"
  | "failed"
  | "warning"
  | "info"
  | "neutral";

export interface StatusBadgeProps {
  variant: StatusVariant;
  label?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string; style?: React.CSSProperties }>;
  showIcon?: boolean;
  className?: string;
  style?: React.CSSProperties;
  size?: "sm" | "md";
  id?: string;
}

const DEFAULT_ICONS: Record<StatusVariant, React.ComponentType<{ className?: string; style?: React.CSSProperties }>> = {
  success: CheckCircle2,
  running: Loader2,
  pending: Clock,
  queued: Clock,
  failed: AlertCircle,
  warning: AlertTriangle,
  info: Info,
  neutral: Minus,
};

const DEFAULT_LABELS: Record<StatusVariant, string> = {
  success: "Completed",
  running: "Running",
  pending: "Pending",
  queued: "Queued",
  failed: "Failed",
  warning: "Warning",
  info: "Info",
  neutral: "Neutral",
};

export function StatusBadge({
  variant,
  label,
  icon,
  showIcon = true,
  className = "",
  style,
  size = "sm",
  id,
}: StatusBadgeProps) {
  const T = useTheme();
  const pair = T.status[variant] || T.status.neutral;
  const IconComponent = icon ?? DEFAULT_ICONS[variant];
  const displayLabel = label ?? DEFAULT_LABELS[variant];

  const padding = size === "sm" ? "2px 8px" : "4px 12px";
  const fontSize = size === "sm" ? 11 : 12;
  const iconSize = size === "sm" ? "w-3 h-3" : "w-3.5 h-3.5";

  return (
    <span
      id={id}
      className={`inline-flex items-center gap-1.5 rounded-full font-medium flex-shrink-0 transition-colors ${variant === "success" ? "cc-chip-animate" : ""} ${className}`}
      style={{
        background: pair.bg,
        color: pair.text,
        border: `1px solid ${pair.border}`,
        padding,
        fontSize,
        lineHeight: 1.4,
        ...style,
      }}
    >
      {showIcon && IconComponent && (
        <IconComponent
          className={`${iconSize} flex-shrink-0 ${variant === "running" ? "animate-spin" : ""}`}
          style={{ color: pair.text }}
        />
      )}
      <span>{displayLabel}</span>
    </span>
  );
}

export interface SizeBadgeProps {
  size: string;
  className?: string;
  style?: React.CSSProperties;
}

export function SizeBadge({ size, className = "", style }: SizeBadgeProps) {
  const T = useTheme();
  return (
    <span
      className={`inline-flex items-center text-xs px-2 py-0.5 rounded font-mono flex-shrink-0 ${className}`}
      style={{
        background: T.surfaceSunken,
        color: T.textSecondary,
        border: `1px solid ${T.border}`,
        ...style,
      }}
    >
      {size}
    </span>
  );
}

export interface StepChipProps {
  children: React.ReactNode;
  active?: boolean;
  className?: string;
  style?: React.CSSProperties;
}

export function StepChip({ children, active, className = "", style }: StepChipProps) {
  const T = useTheme();
  return (
    <span
      className={`inline-flex items-center text-xs font-semibold px-2 py-0.5 rounded transition-colors ${className}`}
      style={{
        background: active ? T.status.info.bg : T.surfaceSunken,
        color: active ? T.textAccent : T.textSecondary,
        border: `1px solid ${active ? T.accentBorder : T.border}`,
        ...style,
      }}
    >
      {children}
    </span>
  );
}

export interface CardProps extends React.HTMLAttributes<HTMLDivElement> {
  children: React.ReactNode;
  raised?: boolean;
  sunken?: boolean;
  hoverLift?: boolean;
}

export function Card({
  children,
  raised,
  sunken,
  hoverLift = false,
  className = "",
  style,
  ...props
}: CardProps) {
  const T = useTheme();
  const bg = sunken ? T.surfaceSunken : raised ? T.surfaceRaised : T.surface;
  return (
    <div
      className={`rounded-2xl transition-colors ${hoverLift ? "cc-card-hover" : ""} ${className}`}
      style={{
        background: bg,
        color: T.text,
        border: `1px solid ${T.border}`,
        boxShadow: raised ? T.cardShadow : "none",
        ...style,
      }}
      {...props}
    >
      {children}
    </div>
  );
}
