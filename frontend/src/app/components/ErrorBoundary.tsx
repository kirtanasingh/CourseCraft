import React from "react";
import { useRouteError } from "react-router";

interface ErrorBoundaryProps {
  children: React.ReactNode;
  title?: string;
}

interface ErrorBoundaryState {
  error: Error | null;
}

/**
 * Catches render errors in its subtree and shows a readable message
 * with a Reload button instead of the raw React error page.
 */
export class ErrorBoundary extends React.Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo) {
    console.error("ErrorBoundary caught:", error, info.componentStack);
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div
        role="alert"
        id="error-boundary-message"
        style={{
          maxWidth: 560,
          margin: "64px auto",
          padding: 24,
          borderRadius: 12,
          border: "1px solid var(--status-danger-border, #FCA5A5)", // color-ok: fallback only
          background: "var(--status-danger-bg, #FEE2E2)", // color-ok: fallback only
          color: "var(--status-danger-text, #991B1B)", // color-ok: fallback only
          fontFamily: "inherit",
        }}
      >
        <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>
          {this.props.title ?? "Something went wrong"}
        </h2>
        <p style={{ margin: "8px 0 16px", fontSize: 14 }}>
          This screen hit an unexpected error. Reloading usually fixes it.
        </p>
        <pre
          style={{
            whiteSpace: "pre-wrap",
            fontSize: 12,
            margin: "0 0 16px",
            color: "var(--status-danger-text, #991B1B)", // color-ok: fallback only
          }}
        >
          {this.state.error.message}
        </pre>
        <button
          id="error-boundary-reload"
          type="button"
          onClick={() => window.location.reload()}
          style={{
            padding: "8px 16px",
            borderRadius: 8,
            border: "none",
            background: "var(--status-danger-text, #991B1B)", // color-ok: fallback only
            color: "var(--text-on-accent, #FFFFFF)", // color-ok: fallback only
            cursor: "pointer",
            fontWeight: 500,
          }}
        >
          Reload
        </button>
      </div>
    );
  }
}

export function RouteErrorBoundary({ title }: { title?: string }) {
  const error = useRouteError();

  const message = error instanceof Error
    ? error.message
    : typeof error === "object" && error !== null
      ? ("statusText" in error ? String(error.statusText) : "message" in error ? String(error.message) : "An unexpected error occurred in this screen.")
      : "An unexpected error occurred in this screen.";

  return (
    <div
      role="alert"
      id="route-error-boundary-message"
      style={{
        maxWidth: 560,
        margin: "64px auto",
        padding: 24,
        borderRadius: 12,
        border: "1px solid var(--status-danger-border, #FCA5A5)", // color-ok: fallback only
        background: "var(--status-danger-bg, #FEE2E2)", // color-ok: fallback only
        color: "var(--status-danger-text, #991B1B)", // color-ok: fallback only
        fontFamily: "inherit",
      }}
    >
      <h2 style={{ margin: 0, fontSize: 18, fontWeight: 600 }}>
        {title ?? "Something went wrong"}
      </h2>
      <p style={{ margin: "8px 0 16px", fontSize: 14 }}>
        This screen hit an unexpected error. Reloading usually fixes it.
      </p>
      <pre
        style={{
          whiteSpace: "pre-wrap",
          fontSize: 12,
          margin: "0 0 16px",
          color: "var(--status-danger-text, #991B1B)", // color-ok: fallback only
        }}
      >
        {message}
      </pre>
      <button
        id="route-error-boundary-reload"
        type="button"
        onClick={() => window.location.reload()}
        style={{
          padding: "8px 16px",
          borderRadius: 8,
          border: "none",
          background: "var(--status-danger-text, #991B1B)", // color-ok: fallback only
          color: "var(--text-on-accent, #FFFFFF)", // color-ok: fallback only
          cursor: "pointer",
          fontWeight: 500,
        }}
      >
        Reload
      </button>
    </div>
  );
}
