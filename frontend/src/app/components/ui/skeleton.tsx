import React from "react";
import { cn } from "./utils";

function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      aria-hidden="true"
      className={cn("cc-skeleton rounded-md", className)}
      {...props}
    />
  );
}

function SkeletonText({
  lines = 3,
  className,
}: {
  lines?: number;
  className?: string;
}) {
  return (
    <div className={cn("space-y-2", className)} aria-hidden="true">
      {Array.from({ length: lines }).map((_, idx) => (
        <Skeleton
          key={idx}
          className={cn("h-3.5", idx === lines - 1 ? "w-3/5" : "w-full")}
        />
      ))}
    </div>
  );
}

function SkeletonPageHeader({
  withAction = true,
  className,
}: {
  withAction?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn("flex flex-wrap items-center justify-between gap-4", className)}
      aria-hidden="true"
    >
      <div className="space-y-2">
        <Skeleton className="h-7 w-56 rounded-lg" />
        <Skeleton className="h-4 w-80 max-w-full rounded-md" />
      </div>
      {withAction && (
        <div className="flex items-center gap-2">
          <Skeleton className="h-9 w-28 rounded-lg" />
          <Skeleton className="h-9 w-32 rounded-lg" />
        </div>
      )}
    </div>
  );
}

function SkeletonStatGrid({
  count = 4,
  className,
}: {
  count?: number;
  className?: string;
}) {
  return (
    <div
      className={cn("grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4", className)}
      aria-hidden="true"
    >
      {Array.from({ length: count }).map((_, idx) => (
        <div
          key={idx}
          className="rounded-2xl border p-4 space-y-3"
          style={{ borderColor: "var(--border)", background: "var(--surface)" }}
        >
          <div className="flex items-center justify-between">
            <Skeleton className="h-3.5 w-24" />
            <Skeleton className="h-8 w-8 rounded-lg" />
          </div>
          <Skeleton className="h-7 w-16" />
        </div>
      ))}
    </div>
  );
}

function SkeletonCard({
  lines = 3,
  withFooter = false,
  className,
}: {
  lines?: number;
  withFooter?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn("rounded-2xl border p-5 space-y-4", className)}
      style={{ borderColor: "var(--border)", background: "var(--surface)" }}
      aria-hidden="true"
    >
      <div className="flex items-center justify-between gap-3">
        <div className="space-y-2 flex-1">
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-5 w-3/4" />
        </div>
        <Skeleton className="h-6 w-20 rounded-full" />
      </div>
      <SkeletonText lines={lines} />
      {withFooter && (
        <div className="pt-2 flex items-center justify-between gap-3">
          <Skeleton className="h-6 w-32 rounded-full" />
          <Skeleton className="h-8 w-24 rounded-lg" />
        </div>
      )}
    </div>
  );
}

function SkeletonTableRow({
  columns = 5,
  className,
}: {
  columns?: number;
  className?: string;
}) {
  return (
    <div
      className={cn("flex items-center gap-4 py-3 px-4 border-b", className)}
      style={{ borderColor: "var(--border)" }}
      aria-hidden="true"
    >
      {Array.from({ length: columns }).map((_, idx) => (
        <Skeleton
          key={idx}
          className={cn("h-4", idx === 0 ? "w-28" : idx === 1 ? "flex-1" : "w-20")}
        />
      ))}
    </div>
  );
}

export {
  Skeleton,
  SkeletonText,
  SkeletonPageHeader,
  SkeletonStatGrid,
  SkeletonCard,
  SkeletonTableRow,
};
