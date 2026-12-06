import React from "react";
import { CheckCircle2, Circle } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { cn } from "./utils";

export interface EmptyStateChecklistItem {
  label: string;
  description?: string;
  done?: boolean;
  actionLabel?: string;
  onAction?: () => void;
}

export interface EmptyStateProps {
  icon?: React.ComponentType<{ className?: string; style?: React.CSSProperties }>;
  title: string;
  description: string;
  checklist?: EmptyStateChecklistItem[];
  primaryAction?: React.ReactNode;
  secondaryAction?: React.ReactNode;
  className?: string;
}

export function EmptyState({
  icon: Icon,
  title,
  description,
  checklist,
  primaryAction,
  secondaryAction,
  className,
}: EmptyStateProps) {
  const T = useTheme();

  return (
    <div
      className={cn(
        "cc-fade-in rounded-2xl border p-6 sm:p-8 text-center flex flex-col items-center justify-center gap-4",
        className,
      )}
      style={{
        background: T.surface,
        borderColor: T.border,
        color: T.text,
      }}
    >
      {Icon && (
        <div
          className="w-12 h-12 rounded-2xl flex items-center justify-center"
          style={{
            background: "var(--cc-brand-soft)",
            border: "1px solid var(--cc-brand-border)",
          }}
        >
          <Icon className="w-6 h-6" style={{ color: T.textAccent }} aria-hidden="true" />
        </div>
      )}

      <div className="max-w-lg space-y-1.5">
        <h3 className="text-base sm:text-lg font-semibold" style={{ color: T.text }}>
          {title}
        </h3>
        <p className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
          {description}
        </p>
      </div>

      {checklist && checklist.length > 0 && (
        <ul
          className="w-full max-w-xl text-left rounded-xl border divide-y mt-1"
          style={{
            background: T.surfaceSunken,
            borderColor: T.border,
          }}
        >
          {checklist.map((item, idx) => (
            <li
              key={idx}
              className="flex items-start justify-between gap-3 px-4 py-3"
              style={{ borderColor: T.border }}
            >
              <div className="flex items-start gap-2.5 min-w-0">
                {item.done ? (
                  <CheckCircle2
                    className="w-4 h-4 mt-0.5 flex-shrink-0"
                    style={{ color: T.status.success.text }}
                    aria-hidden="true"
                  />
                ) : (
                  <Circle
                    className="w-4 h-4 mt-0.5 flex-shrink-0"
                    style={{ color: T.textMuted }}
                    aria-hidden="true"
                  />
                )}
                <div className="min-w-0">
                  <div className="text-sm font-medium" style={{ color: T.text }}>
                    {item.label}
                  </div>
                  {item.description && (
                    <div className="text-xs mt-0.5" style={{ color: T.textMuted }}>
                      {item.description}
                    </div>
                  )}
                </div>
              </div>
              {item.actionLabel && item.onAction && (
                <button
                  type="button"
                  onClick={item.onAction}
                  className="cc-pressable flex-shrink-0 text-xs font-medium px-2.5 py-1 rounded-lg border cursor-pointer"
                  style={{
                    background: T.surface,
                    borderColor: T.border,
                    color: T.textAccent,
                  }}
                >
                  {item.actionLabel}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}

      {(primaryAction || secondaryAction) && (
        <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
          {primaryAction}
          {secondaryAction}
        </div>
      )}
    </div>
  );
}
