import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useLocation } from "react-router";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  ChevronDown,
  Eye,
  LogOut,
  Settings,
  ShieldCheck,
  XCircle,
  X,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";

const PAGE_TITLES: Record<string, string> = {
  "/dashboard":  "Dashboard",
  "/upload":     "Generate AAP",
  "/processing": "Processing",
  "/agents":     "Agent Pipeline",
  "/evaluator":  "NBA Evaluator",
  "/review":     "Review AAP",
  "/assembly":   "Assembly",
  "/output":     "Output",
  "/analytics":       "Analytics",
  "/question-paper":  "Question Paper Studio",
  "/settings":        "Settings",
};

type NotificationItem = {
  id: number;
  title: string;
  description: string;
  timestamp: string;
  unread: boolean;
  icon: typeof CheckCircle2;
  iconBg: string;
  iconColor: string;
};

const INITIAL_NOTIFICATIONS: NotificationItem[] = [
  {
    id: 1,
    title: "AAP Generation Complete",
    description: "Soft Computing AAP has been generated successfully. Review your sections.",
    timestamp: "2m ago",
    unread: true,
    icon: CheckCircle2,
    iconBg: "rgba(79,70,229,0.2)",
    iconColor: "#818CF8",
  },
  {
    id: 2,
    title: "NBA Compliance Warning",
    description: "Issues found in CO3 and CO6 Bloom's taxonomy verb usage.",
    timestamp: "18m ago",
    unread: false,
    icon: AlertTriangle,
    iconBg: "rgba(245,158,11,0.15)",
    iconColor: "#F59E0B",
  },
  {
    id: 3,
    title: "Agent Failed",
    description: "Assignment Generator agent failed. Click to retry from agents screen.",
    timestamp: "1h ago",
    unread: true,
    icon: XCircle,
    iconBg: "rgba(239,68,68,0.15)",
    iconColor: "#EF4444",
  },
  {
    id: 4,
    title: "AAP Ready to Download",
    description: "All 14 sections approved. Your AAP is ready to export.",
    timestamp: "3h ago",
    unread: false,
    icon: ShieldCheck,
    iconBg: "rgba(16,185,129,0.15)",
    iconColor: "#10B981",
  },
];

export function Header() {
  const navigate  = useNavigate();
  const location  = useLocation();
  const T         = useTheme();
  const isDashboard = location.pathname === "/dashboard" || location.pathname === "/";
  const { user, logout } = useAuth();
  const [showDrop, setShowDrop] = useState(false);
  const [showNotifications, setShowNotifications] = useState(false);
  const bellButtonRef = useRef<HTMLButtonElement>(null);
  const notificationsRef = useRef<HTMLDivElement>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>(INITIAL_NOTIFICATIONS);

  const unreadCount = useMemo(
    () => notifications.filter((notification) => notification.unread).length,
    [notifications],
  );

  const handleLogout = () => {
    logout();
    navigate("/");
  };

  useEffect(() => {
    const handlePointerDown = (event: MouseEvent | TouchEvent) => {
      const target = event.target as Node;
      if (
        showNotifications &&
        notificationsRef.current &&
        bellButtonRef.current &&
        !notificationsRef.current.contains(target) &&
        !bellButtonRef.current.contains(target)
      ) {
        setShowNotifications(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("touchstart", handlePointerDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("touchstart", handlePointerDown);
    };
  }, [showNotifications]);

  const markAllRead = () => {
    setNotifications((items) => items.map((notification) => ({ ...notification, unread: false })));
  };

  const toggleNotification = (id: number) => {
    setNotifications((items) =>
      items.map((notification) =>
        notification.id === id ? { ...notification, unread: !notification.unread } : notification,
      ),
    );
  };

  const title = PAGE_TITLES[location.pathname] ?? "Course Craft";

  return (
    <header
      className="h-16 flex items-center justify-between flex-shrink-0"
      style={{
        background:     T.isDark ? T.headerBg : "#FFFFFF",
        borderBottom:   `1px solid ${T.isDark ? T.headerBorder : "#E2E8F0"}`,
        padding:        "0 32px",
        transition:     "background 200ms, border-color 200ms",
      }}
    >
      {/* Page title */}
      <p className="text-base font-semibold" style={{ color: T.isDark ? "#F8FAFC" : "#0F172A" }}>{title}</p>

      {/* Right: search + bell + avatar */}
      <div className="flex items-center gap-3">
        {/* Search */}
        {isDashboard && (
          <div className="relative">
            <input
              placeholder="Search courses..."
              className="text-sm rounded-xl outline-none transition-all"
              style={{
                width:        320,
                height:       36,
                padding:      "0 14px",
                background:   T.isDark ? T.inputBg : "#F8FAFC",
                border:       `1px solid ${T.isDark ? T.inputBorder : "#E2E8F0"}`,
                color:        T.isDark ? T.inputColor : "#0F172A",
              }}
              onFocus={(e) => { e.target.style.borderColor = "#4F46E5"; e.target.style.boxShadow = "0 0 0 3px rgba(79,70,229,0.12)"; }}
              onBlur={(e)  => {
                e.target.style.borderColor = T.isDark ? T.inputBorder : "#E2E8F0";
                e.target.style.boxShadow = "none";
              }}
            />
          </div>
        )}

        {/* Bell */}
        <button
          ref={bellButtonRef}
          onClick={() => setShowNotifications((value) => !value)}
          className="relative p-2 rounded-lg transition-colors"
          style={{ color: T.isDark ? (unreadCount > 0 ? "#F8FAFC" : "#475569") : "#475569" }}
          onMouseEnter={(e) => {
            e.currentTarget.style.background = "rgba(79,70,229,0.08)";
            e.currentTarget.style.color = T.isDark ? (unreadCount > 0 ? "#F8FAFC" : "#475569") : "#475569";
          }}
          onMouseLeave={(e) => {
            e.currentTarget.style.background = "transparent";
            e.currentTarget.style.color = T.isDark ? (unreadCount > 0 ? "#F8FAFC" : "#475569") : "#475569";
          }}
        >
          <Bell className="w-4 h-4" />
          {unreadCount > 0 && (
            unreadCount === 1 ? (
              <span
                className="absolute top-1 right-1 w-2 h-2 rounded-full"
                style={{ background: "#EF4444" }}
              />
            ) : (
              <span
                className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full flex items-center justify-center text-[10px] font-semibold text-white"
                style={{ background: "#EF4444" }}
              >
                {unreadCount}
              </span>
            )
          )}
        </button>

        {showNotifications && (
          <div
            ref={notificationsRef}
            className="fixed z-50 overflow-hidden"
            style={{
              top: 72,
              right: 32,
              width: 380,
              background: T.isDark ? "#10122A" : "#FFFFFF",
              border: `1px solid ${T.isDark ? "#1E2050" : "#E2E8F0"}`,
              borderRadius: 14,
              boxShadow: T.isDark ? "0 8px 32px rgba(8,9,32,0.8)" : "0 12px 32px rgba(15,23,42,0.12)",
            }}
          >
            <div
              className="flex items-center gap-3 px-5 py-4"
              style={{ borderBottom: `1px solid ${T.isDark ? "#1E2050" : "#E2E8F0"}` }}
            >
              <p className="text-[15px] font-medium" style={{ color: T.isDark ? "#F8FAFC" : "#0F172A" }}>
                Notifications
              </p>
              <button
                type="button"
                onClick={markAllRead}
                className="ml-auto text-[13px] font-medium transition-colors"
                style={{ color: "#4F46E5" }}
                onMouseEnter={(e) => { e.currentTarget.style.color = "#818CF8"; }}
                onMouseLeave={(e) => { e.currentTarget.style.color = "#4F46E5"; }}
              >
                Mark all read
              </button>
              <button
                type="button"
                onClick={() => setShowNotifications(false)}
                className="flex items-center justify-center w-7 h-7 rounded-full transition-colors"
                style={{ color: T.isDark ? "#475569" : "#94A3B8" }}
                onMouseEnter={(e) => { e.currentTarget.style.color = T.isDark ? "#F8FAFC" : "#0F172A"; e.currentTarget.style.background = "rgba(148,163,184,0.08)"; }}
                onMouseLeave={(e) => { e.currentTarget.style.color = T.isDark ? "#475569" : "#94A3B8"; e.currentTarget.style.background = "transparent"; }}
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {notifications.length > 0 ? (
              <div className="max-h-[380px] overflow-y-auto">
                {notifications.map((notification) => {
                  const Icon = notification.icon;
                  return (
                    <button
                      key={notification.id}
                      type="button"
                      onClick={() => toggleNotification(notification.id)}
                      className="w-full flex items-center gap-3 px-5 py-[14px] text-left transition-colors"
                      style={{
                        minHeight: 76,
                        borderBottom: `1px solid ${T.isDark ? "#1E2050" : "#E2E8F0"}`,
                        background: notification.unread
                          ? (T.isDark ? "rgba(79,70,229,0.03)" : "rgba(79,70,229,0.04)")
                          : "transparent",
                        borderLeft: notification.unread ? "2px solid #4F46E5" : "2px solid transparent",
                      }}
                      onMouseEnter={(e) => { e.currentTarget.style.background = T.isDark ? "rgba(79,70,229,0.06)" : "rgba(79,70,229,0.08)"; }}
                      onMouseLeave={(e) => {
                        e.currentTarget.style.background = notification.unread
                          ? (T.isDark ? "rgba(79,70,229,0.03)" : "rgba(79,70,229,0.04)")
                          : "transparent";
                      }}
                    >
                      <div
                        className="flex-shrink-0 w-[38px] h-[38px] rounded-full flex items-center justify-center"
                        style={{ background: notification.iconBg }}
                      >
                        <Icon className="w-4 h-4" style={{ color: notification.iconColor }} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13px] font-medium" style={{ color: T.isDark ? "#F8FAFC" : "#0F172A" }}>
                          {notification.title}
                        </p>
                        <p
                          className="mt-0.5 text-[12px]"
                          style={{
                            color: T.isDark ? "#94A3B8" : "#475569",
                            display: "-webkit-box",
                            WebkitBoxOrient: "vertical",
                            WebkitLineClamp: 2,
                            overflow: "hidden",
                          }}
                        >
                          {notification.description}
                        </p>
                        <p className="mt-1 text-[11px]" style={{ color: T.isDark ? "#475569" : "#94A3B8" }}>
                          {notification.timestamp}
                        </p>
                      </div>
                      <div className="flex-shrink-0 w-3 flex justify-end">
                        {notification.unread && (
                          <span className="w-2 h-2 rounded-full" style={{ background: "#4F46E5" }} />
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="px-5 py-10 text-center">
                <div
                  className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full"
                  style={{ background: "rgba(71,85,105,0.18)" }}
                >
                  <Bell className="h-6 w-6" style={{ color: "#64748B" }} />
                </div>
                <p className="text-sm" style={{ color: "#475569" }}>
                  You are all caught up
                </p>
                <p className="mt-1 text-xs" style={{ color: "#475569" }}>
                  No new notifications
                </p>
              </div>
            )}

            <button
              type="button"
              onClick={() => setShowNotifications(false)}
              className="w-full py-3 text-center text-[13px] font-medium transition-colors"
              style={{ color: "#4F46E5", borderTop: `1px solid ${T.isDark ? "#1E2050" : "#E2E8F0"}` }}
              onMouseEnter={(e) => { e.currentTarget.style.background = T.isDark ? "rgba(79,70,229,0.06)" : "rgba(79,70,229,0.08)"; }}
              onMouseLeave={(e) => { e.currentTarget.style.background = "transparent"; }}
            >
              View all notifications
            </button>
          </div>
        )}

        {/* Divider */}
        <div className="w-px h-6" style={{ background: T.divider }} />

        {/* Avatar + dropdown */}
        <div className="relative">
          <button
            onClick={() => setShowDrop((v) => !v)}
            className="flex items-center gap-2 px-2 py-1.5 rounded-lg transition-colors"
            onMouseEnter={(e) => e.currentTarget.style.background = "rgba(79,70,229,0.08)"}
            onMouseLeave={(e) => e.currentTarget.style.background = "transparent"}
          >
            <div
              className="w-8 h-8 rounded-full flex items-center justify-center text-white text-xs font-bold flex-shrink-0"
              style={{ background: "#4F46E5" }}
            >
              {(user?.full_name || "Faculty").split(" ").filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("") || "FM"}
            </div>
            <span className="text-sm font-medium" style={{ color: T.textPrimary }}>{user?.full_name ?? "Faculty Member"}</span>
            <ChevronDown className="w-3.5 h-3.5" style={{ color: T.textMuted }} />
          </button>

          {showDrop && (
            <div
              className="absolute right-0 mt-1 w-44 rounded-xl overflow-hidden z-50"
              style={{
                background:  T.cardBg,
                border:      `1px solid ${T.cardBorder}`,
                boxShadow:   "0 8px 32px rgba(0,0,0,0.2)",
              }}
            >
              <button
                onClick={() => { navigate("/settings"); setShowDrop(false); }}
                className="w-full px-4 py-2.5 text-left text-xs flex items-center gap-2.5 transition-colors"
                style={{ color: T.textSecondary }}
                onMouseEnter={(e) => { e.currentTarget.style.background = "rgba(79,70,229,0.08)"; e.currentTarget.style.color = T.textPrimary; }}
                onMouseLeave={(e) => { e.currentTarget.style.background = "transparent"; e.currentTarget.style.color = T.textSecondary; }}
              >
                <Settings className="w-3.5 h-3.5" /> Settings
              </button>
              <button
                onClick={handleLogout}
                className="w-full px-4 py-2.5 text-left text-xs flex items-center gap-2.5 transition-colors"
                style={{ color: "#EF4444", borderTop: `1px solid ${T.divider}` }}
                onMouseEnter={(e) => e.currentTarget.style.background = "rgba(239,68,68,0.06)"}
                onMouseLeave={(e) => e.currentTarget.style.background = "transparent"}
              >
                <LogOut className="w-3.5 h-3.5" /> Logout
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
