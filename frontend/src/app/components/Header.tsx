import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useLocation } from "react-router";
import {
  AlertTriangle,
  Bell,
  CheckCircle2,
  ChevronDown,
  LogOut,
  Menu,
  Moon,
  Settings,
  ShieldCheck,
  Sun,
  UserCheck,
  XCircle,
  X,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { getStoredToken, notificationsApi } from "../lib/api";
import { getDisplayName, getUserInitials } from "../lib/userUtils";
import { ProfilePromptModal } from "./ProfilePromptModal";

const PAGE_TITLES: Record<string, string> = {
  "/dashboard":        "Dashboard",
  "/upload":           "Generate AAP",
  "/processing":       "Processing",
  "/agents":           "Agent Pipeline",
  "/evaluator":        "NBA Evaluator",
  "/review":           "Review AAP",
  "/assembly":         "Assembly",
  "/output":           "Output",
  "/analytics":         "Analytics",
  "/detailed-syllabus": "Detailed Syllabus Studio",
  "/question-paper":    "Question Paper Studio",
  "/assignments":       "Assignment Generator",
  "/send-for-review":   "Send for Review",
  "/clusters/manage":  "Manage Clusters & Mentors",
  "/mentor-dashboard": "Cluster Mentor Review",
  "/mentor/overview":  "Mentor Overview",
  "/mentor/queue":     "Review Queue",
  "/mentor/clusters":  "Manage Clusters & Mentors",
  "/mentor/insights":  "Mentor Insights",
  "/mentor/history":   "Review History",
  "/mentor/review":    "Review Workspace",
  "/settings":         "Settings",
};

type NotificationVariant = "info" | "warning" | "failed" | "success";

type NotificationItem = {
  id: string;
  title: string;
  description: string;
  timestamp: string;
  unread: boolean;
  icon: typeof CheckCircle2;
  variant: NotificationVariant;
  link?: string | null;
};

const ICON_BY_VARIANT: Record<NotificationVariant, typeof CheckCircle2> = {
  info: CheckCircle2,
  warning: AlertTriangle,
  failed: XCircle,
  success: ShieldCheck,
};

export function Header({ onOpenMobileMenu }: { onOpenMobileMenu?: () => void }) {
  const navigate  = useNavigate();
  const location  = useLocation();
  const T         = useTheme();
  const isDashboard = location.pathname === "/dashboard" || location.pathname === "/";
  const { user, isDualRole, activeRole, setActiveRole, logout } = useAuth();
  const [showDrop, setShowDrop] = useState(false);
  const [showNotifications, setShowNotifications] = useState(false);
  const bellButtonRef = useRef<HTMLButtonElement>(null);
  const notificationsRef = useRef<HTMLDivElement>(null);
  const dropRef = useRef<HTMLDivElement>(null);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);

  useEffect(() => {
    if (!user || !getStoredToken()) {
      setNotifications([]);
      return;
    }
    let cancelled = false;
    const loadNotifs = async () => {
      try {
        const list = await notificationsApi.list();
        if (cancelled) return;
        setNotifications(
          list.map((n) => {
            const variant = (n.variant in ICON_BY_VARIANT ? n.variant : "info") as NotificationVariant;
            return {
              id: n.id,
              title: n.title,
              description: n.description,
              timestamp: new Date(n.created_at).toLocaleString(),
              unread: !n.read,
              icon: ICON_BY_VARIANT[variant],
              variant,
              link: n.link,
            };
          })
        );
      } catch {
        // Silent background polling failure avoids toast spam
      }
    };
    void loadNotifs();
    const timer = window.setInterval(() => void loadNotifs(), 30000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [user]);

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
      if (showDrop && dropRef.current && !dropRef.current.contains(target)) {
        setShowDrop(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    document.addEventListener("touchstart", handlePointerDown);
    return () => {
      document.removeEventListener("mousedown", handlePointerDown);
      document.removeEventListener("touchstart", handlePointerDown);
    };
  }, [showNotifications, showDrop]);

  const markAllRead = () => {
    setNotifications((items) => items.map((notification) => ({ ...notification, unread: false })));
    void notificationsApi.markAllRead().catch(() => undefined);
  };

  const toggleNotification = (id: string, link?: string | null) => {
    setNotifications((items) =>
      items.map((notification) =>
        notification.id === id ? { ...notification, unread: false } : notification,
      ),
    );
    void notificationsApi.toggleRead(id).catch(() => undefined);
    if (link) {
      setShowNotifications(false);
      navigate(link);
    }
  };

  const [showProfileModal, setShowProfileModal] = useState(false);

  const title = PAGE_TITLES[location.pathname] ?? "Course Craft";

  return (
    <>
      <header
      className="h-16 flex items-center justify-between gap-3 flex-shrink-0 transition-colors px-4 sm:px-6 lg:px-8"
      style={{
        background:     T.headerBg,
        borderBottom:   `1px solid ${T.headerBorder}`,
      }}
    >
      {/* Left: Mobile menu toggle + Page title */}
      <div className="flex items-center gap-2.5 min-w-0">
        {onOpenMobileMenu && (
          <button
            type="button"
            onClick={onOpenMobileMenu}
            aria-label="Open navigation menu"
            className="md:hidden cc-pressable cc-focus-ring min-w-[44px] min-h-[44px] flex items-center justify-center rounded-lg border flex-shrink-0"
            style={{
              background: T.surfaceSunken,
              borderColor: T.border,
              color: T.textSecondary,
            }}
          >
            <Menu className="w-4 h-4" />
          </button>
        )}
        <p className="text-sm sm:text-base font-semibold truncate" style={{ color: T.text }}>{title}</p>
      </div>

      {/* Right: search + theme toggle + bell + avatar */}
      <div className="flex items-center gap-2 sm:gap-3 flex-shrink-0">
        {/* Search */}
        {isDashboard && (
          <div className="relative hidden md:block">
            <input
              placeholder="Search courses..."
              className="text-sm rounded-xl outline-none transition-all w-56 lg:w-72"
              style={{
                height:       36,
                padding:      "0 14px",
                background:   T.inputBg,
                border:       `1px solid ${T.inputBorder}`,
                color:        T.inputColor,
              }}
              onFocus={(e) => {
                e.target.style.borderColor = T.accent;
                e.target.style.boxShadow = `0 0 0 3px ${T.status.info.bg}`;
              }}
              onBlur={(e)  => {
                e.target.style.borderColor = T.inputBorder;
                e.target.style.boxShadow = "none";
              }}
            />
          </div>
        )}

        {/* Dual-Role Switcher (Faculty | Mentor) */}
        {isDualRole && (
          <div
            className="flex items-center p-0.5 rounded-lg border"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
            role="group"
            aria-label="Role switcher"
          >
            <button
              type="button"
              onClick={() => {
                setActiveRole("faculty");
                navigate("/dashboard");
              }}
              className="px-2.5 py-1 rounded-md text-xs font-medium transition-colors"
              style={{
                background: activeRole === "faculty" ? T.accent : "transparent",
                color: activeRole === "faculty" ? T.textOnAccent : T.textSecondary,
              }}
            >
              Faculty
            </button>
            <button
              type="button"
              onClick={() => {
                setActiveRole("mentor");
                navigate("/mentor/overview");
              }}
              className="px-2.5 py-1 rounded-md text-xs font-medium transition-colors"
              style={{
                background: activeRole === "mentor" ? T.accent : "transparent",
                color: activeRole === "mentor" ? T.textOnAccent : T.textSecondary,
              }}
            >
              Mentor
            </button>
          </div>
        )}

        {/* Quick Header Theme Toggle */}
        <button
          onClick={T.toggleTheme}
          aria-label={`Toggle theme (currently ${T.isDark ? "Dark" : "Light"})`}
          className="p-2 rounded-lg transition-colors border"
          style={{
            background: T.surfaceSunken,
            borderColor: T.border,
            color: T.textSecondary,
          }}
          title={T.isDark ? "Switch to Light Mode" : "Switch to Dark Mode"}
        >
          {T.isDark ? (
            <Moon className="w-4 h-4" style={{ color: T.textAccent }} />
          ) : (
            <Sun className="w-4 h-4" style={{ color: T.status.warning.text }} />
          )}
        </button>

        {/* Bell */}
        <button
          ref={bellButtonRef}
          onClick={() => setShowNotifications((value) => !value)}
          className="relative p-2 rounded-lg transition-colors border"
          style={{
            background: T.surfaceSunken,
            borderColor: T.border,
            color: T.textSecondary,
          }}
          aria-label="Notifications"
        >
          <Bell className="w-4 h-4" />
          {unreadCount > 0 && (
            unreadCount === 1 ? (
              <span
                className="absolute top-1 right-1 w-2 h-2 rounded-full"
                style={{ background: T.status.danger.border }}
              />
            ) : (
              <span
                className="absolute -top-1 -right-1 min-w-[18px] h-[18px] px-1 rounded-full flex items-center justify-center text-[10px] font-bold"
                style={{ background: T.status.danger.border, color: T.textOnAccent }}
              >
                {unreadCount}
              </span>
            )
          )}
        </button>

        {showNotifications && (
          <div
            ref={notificationsRef}
            className="fixed z-50 overflow-hidden cc-scale-in max-w-[calc(100vw-2rem)] w-[380px] right-4 sm:right-8"
            style={{
              top: 72,
              background: T.surfaceRaised,
              border: `1px solid ${T.border}`,
              borderRadius: 14,
              boxShadow: T.cardShadow,
            }}
          >
            <div
              className="flex items-center gap-3 px-5 py-4"
              style={{ borderBottom: `1px solid ${T.border}` }}
            >
              <p className="text-[15px] font-medium" style={{ color: T.text }}>
                Notifications
              </p>
              <button
                type="button"
                onClick={markAllRead}
                className="ml-auto text-[13px] font-medium transition-colors"
                style={{ color: T.textAccent }}
              >
                Mark all read
              </button>
              <button
                type="button"
                onClick={() => setShowNotifications(false)}
                className="flex items-center justify-center w-7 h-7 rounded-full transition-colors"
                style={{ color: T.textMuted }}
                aria-label="Close notifications"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {notifications.length > 0 ? (
              <div className="max-h-[380px] overflow-y-auto">
                {notifications.map((notification) => {
                  const Icon = notification.icon;
                  const tokenPair = T.status[notification.variant];
                  return (
                    <button
                      key={notification.id}
                      type="button"
                      onClick={() => toggleNotification(notification.id, notification.link)}
                      className="w-full flex items-center gap-3 px-5 py-[14px] text-left transition-colors"
                      style={{
                        minHeight: 76,
                        borderBottom: `1px solid ${T.border}`,
                        background: notification.unread ? T.status.info.bg : "transparent",
                        borderLeft: notification.unread ? `3px solid ${T.accent}` : "3px solid transparent",
                      }}
                    >
                      <div
                        className="flex-shrink-0 w-[38px] h-[38px] rounded-full flex items-center justify-center"
                        style={{ background: tokenPair.bg, border: `1px solid ${tokenPair.border}` }}
                      >
                        <Icon className="w-4 h-4" style={{ color: tokenPair.text }} />
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-[13px] font-medium" style={{ color: T.text }}>
                          {notification.title}
                        </p>
                        <p
                          className="mt-0.5 text-[12px]"
                          style={{
                            color: T.textSecondary,
                            display: "-webkit-box",
                            WebkitBoxOrient: "vertical",
                            WebkitLineClamp: 2,
                            overflow: "hidden",
                          }}
                        >
                          {notification.description}
                        </p>
                        <p className="mt-1 text-[11px]" style={{ color: T.textMuted }}>
                          {notification.timestamp}
                        </p>
                      </div>
                      <div className="flex-shrink-0 w-3 flex justify-end">
                        {notification.unread && (
                          <span className="w-2 h-2 rounded-full" style={{ background: T.accent }} />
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
                  style={{ background: T.surfaceSunken }}
                >
                  <Bell className="h-6 w-6" style={{ color: T.textMuted }} />
                </div>
                <p className="text-sm font-medium" style={{ color: T.text }}>
                  You are all caught up
                </p>
                <p className="mt-1 text-xs" style={{ color: T.textSecondary }}>
                  No new notifications
                </p>
              </div>
            )}

            <button
              type="button"
              onClick={() => setShowNotifications(false)}
              className="w-full py-3 text-center text-[13px] font-medium transition-colors"
              style={{ color: T.textAccent, borderTop: `1px solid ${T.border}` }}
            >
              Close
            </button>
          </div>
        )}

        {/* Divider */}
        <div className="w-px h-6" style={{ background: T.divider }} />

        {/* Avatar + dropdown */}
        <div className="relative" ref={dropRef}>
          <button
            onClick={() => setShowDrop((v) => !v)}
            className="flex items-center gap-2 px-2 py-1.5 rounded-lg transition-colors border"
            style={{
              background: T.surfaceSunken,
              borderColor: T.border,
            }}
          >
            <div
              className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0"
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              {getUserInitials(user)}
            </div>
            <span className="hidden sm:inline text-sm font-medium" style={{ color: T.text }}>{getDisplayName(user)}</span>
            {user?.department?.trim() && (
              <span
                className="hidden xl:inline text-[11px] px-2 py-0.5 rounded-md font-medium truncate max-w-[170px]"
                style={{ background: T.surface, color: T.textSecondary, border: `1px solid ${T.border}` }}
                title={user.department}
              >
                {user.department}
              </span>
            )}
            <ChevronDown className="w-3.5 h-3.5" style={{ color: T.textMuted }} />
          </button>

          {showDrop && (
            <div
              className="absolute right-0 mt-1 w-48 rounded-xl overflow-hidden z-50 cc-scale-in"
              style={{
                background:  T.surfaceRaised,
                border:      `1px solid ${T.border}`,
                boxShadow:   T.cardShadow,
              }}
            >
              <button
                onClick={() => { setShowProfileModal(true); setShowDrop(false); }}
                className="w-full px-4 py-2.5 text-left text-xs flex items-center gap-2.5 transition-colors"
                style={{ color: T.textSecondary }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = T.surfaceSunken;
                  e.currentTarget.style.color = T.text;
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = "transparent";
                  e.currentTarget.style.color = T.textSecondary;
                }}
              >
                <UserCheck className="w-3.5 h-3.5" /> Edit Profile
              </button>
              <button
                onClick={() => { navigate("/settings"); setShowDrop(false); }}
                className="w-full px-4 py-2.5 text-left text-xs flex items-center gap-2.5 transition-colors border-t"
                style={{ color: T.textSecondary, borderColor: T.border }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = T.surfaceSunken;
                  e.currentTarget.style.color = T.text;
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = "transparent";
                  e.currentTarget.style.color = T.textSecondary;
                }}
              >
                <Settings className="w-3.5 h-3.5" /> Settings
              </button>
              <button
                onClick={() => { T.toggleTheme(); setShowDrop(false); }}
                className="w-full px-4 py-2.5 text-left text-xs flex items-center justify-between transition-colors border-t"
                style={{ color: T.textSecondary, borderColor: T.border }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = T.surfaceSunken;
                  e.currentTarget.style.color = T.text;
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = "transparent";
                  e.currentTarget.style.color = T.textSecondary;
                }}
              >
                <span className="flex items-center gap-2.5">
                  {T.isDark ? <Moon className="w-3.5 h-3.5" /> : <Sun className="w-3.5 h-3.5" />}
                  Theme
                </span>
                <span className="text-[11px] font-semibold uppercase" style={{ color: T.textAccent }}>
                  {T.isDark ? "Dark" : "Light"}
                </span>
              </button>
              <button
                onClick={handleLogout}
                className="w-full px-4 py-2.5 text-left text-xs flex items-center gap-2.5 transition-colors border-t"
                style={{ color: T.status.danger.text, borderColor: T.border }}
                onMouseEnter={(e) => {
                  e.currentTarget.style.background = T.status.danger.bg;
                }}
                onMouseLeave={(e) => {
                  e.currentTarget.style.background = "transparent";
                }}
              >
                <LogOut className="w-3.5 h-3.5" /> Logout
              </button>
            </div>
          )}
        </div>
      </div>
    </header>
      <ProfilePromptModal openOverride={showProfileModal} onCloseOverride={() => setShowProfileModal(false)} />
    </>
  );
}
