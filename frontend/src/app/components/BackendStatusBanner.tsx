import { useEffect, useState } from "react";
import { WifiOff, RefreshCw } from "lucide-react";
import { checkBackendHealth, subscribeBackendReachability } from "../lib/api";

export function BackendStatusBanner() {
  const [offline, setOffline] = useState<boolean>(
    typeof navigator !== "undefined" ? !navigator.onLine : false
  );
  const [backendReachable, setBackendReachable] = useState<boolean>(true);
  const [reason, setReason] = useState<string>("");
  const [checking, setChecking] = useState<boolean>(false);

  useEffect(() => {
    const onOnline = () => {
      setOffline(false);
      void checkBackendHealth();
    };
    const onOffline = () => setOffline(true);

    window.addEventListener("online", onOnline);
    window.addEventListener("offline", onOffline);
    const unsub = subscribeBackendReachability((reachable, msg) => {
      setBackendReachable(reachable);
      setReason(msg || "");
    });

    return () => {
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      unsub();
    };
  }, []);

  if (!offline && backendReachable) return null;

  const handleRetry = async () => {
    setChecking(true);
    try {
      await checkBackendHealth();
    } finally {
      setChecking(false);
    }
  };

  return (
    <div
      role="alert"
      data-testid="backend-offline-banner"
      className="fixed top-0 left-0 right-0 z-50 px-4 py-2.5 flex items-center justify-center gap-3 text-xs font-medium shadow-md"
      style={{
        background: "#7f1d1d",
        color: "#fef2f2",
        borderBottom: "1px solid #ef4444",
      }}
    >
      <WifiOff className="w-4 h-4 flex-shrink-0" />
      <span>
        {offline
          ? "Offline — your browser has no network connection."
          : `Backend not reachable — ${reason || "trying to reconnect..."}`}
      </span>
      <button
        type="button"
        onClick={handleRetry}
        disabled={checking}
        className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs font-semibold transition-opacity hover:opacity-90"
        style={{ background: "#fef2f2", color: "#7f1d1d" }}
      >
        <RefreshCw className={`w-3 h-3 ${checking ? "animate-spin" : ""}`} />
        {checking ? "Checking..." : "Retry"}
      </button>
    </div>
  );
}
