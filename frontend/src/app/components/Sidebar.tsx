import { Link, useLocation, useNavigate } from "react-router";
import {
  LayoutDashboard,
  Plus,
  BarChart3,
  FileQuestion,
  BookOpenCheck,
  Settings,
  LogOut,
  Sun,
  Moon,
  Send,
  ShieldCheck,
  ClipboardList,
  Layers,
  TrendingUp,
  History,
  FileSpreadsheet,
  X,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { getDisplayName, getUserInitials } from "../lib/userUtils";

const NAV_FACULTY = [
  { path: "/dashboard",         label: "Dashboard",         icon: LayoutDashboard },
  { path: "/upload",            label: "New Course",        icon: Plus            },
  { path: "/detailed-syllabus", label: "Detailed Syllabus",    icon: BookOpenCheck   },
  { path: "/question-paper",    label: "Question Paper",       icon: FileQuestion    },
  { path: "/assignments",       label: "Assignment Generator", icon: FileSpreadsheet },
  { path: "/send-for-review",   label: "Send for Review",      icon: Send            },
  { path: "/analytics",         label: "Analytics",         icon: BarChart3       },
];

const NAV_MENTOR = [
  { path: "/mentor/overview",   label: "Overview",          icon: ShieldCheck     },
  { path: "/mentor/queue",      label: "Review Queue",      icon: ClipboardList   },
  { path: "/mentor/clusters",   label: "Manage Clusters",   icon: Layers          },
  { path: "/mentor/insights",   label: "Insights",          icon: TrendingUp      },
  { path: "/mentor/history",    label: "History",           icon: History         },
];

const NAV_ACCOUNT = [
  { path: "/settings", label: "Settings", icon: Settings },
];

export function Sidebar({
  mobileOpen = false,
  onCloseMobile,
}: {
  mobileOpen?: boolean;
  onCloseMobile?: () => void;
}) {
  const location = useLocation();
  const navigate  = useNavigate();
  const T         = useTheme();
  const { user, activeRole, logout } = useAuth();

  const handleLogout = () => {
    logout();
    navigate("/");
  };

  const navItems = activeRole === "mentor" ? NAV_MENTOR : NAV_FACULTY;

  const NavLink = ({ path, label, icon: Icon }: { path: string; label: string; icon: typeof LayoutDashboard }) => {
    const isActive =
      location.pathname === path ||
      (path === "/mentor/queue" && location.pathname.startsWith("/mentor/review"));
    return (
      <Link
        to={path}
        onClick={onCloseMobile}
        className="cc-pressable flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors"
        style={{
          color:      isActive ? T.navActiveText : T.navDefaultText,
          background: isActive ? T.navActiveBg   : "transparent",
          borderLeft: isActive ? `3px solid ${T.navActiveBorder}` : "3px solid transparent",
          transition: "all 200ms",
        }}
        onMouseEnter={(e) => {
          if (!isActive) {
            e.currentTarget.style.color      = T.navHoverText;
            e.currentTarget.style.background = T.navHoverBg;
          }
        }}
        onMouseLeave={(e) => {
          if (!isActive) {
            e.currentTarget.style.color      = T.navDefaultText;
            e.currentTarget.style.background = "transparent";
          }
        }}
      >
        <Icon className="w-4 h-4 flex-shrink-0" style={{ color: isActive ? T.navActiveIcon : "inherit" }} />
        <span className="font-medium">{label}</span>
      </Link>
    );
  };

  const sidebarContent = (
    <div
      className="w-60 h-full flex flex-col flex-shrink-0 transition-colors"
      style={{
        background:   T.sidebarBg,
        borderRight:  `1px solid ${T.sidebarBorder}`,
      }}
    >
      {/* Logo */}
      <div
        className="px-5 py-5 flex items-center gap-3"
        style={{ borderBottom: `1px solid ${T.sidebarBorder}` }}
      >
        <div
          className="flex items-center justify-center flex-shrink-0"
          style={{
            width: 32, height: 32,
            background: T.accent,
            clipPath: "polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%)",
          }}
        >
          <svg viewBox="0 0 24 24" style={{ width: 14, height: 14 }} fill={T.textOnAccent}>
            <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
          </svg>
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-bold leading-tight truncate" style={{ color: T.textPrimary }}>Course Craft</p>
          <p className="text-xs truncate" style={{ color: T.textMuted }}>
            {activeRole === "mentor" ? "Cluster Mentor" : "Faculty Studio"}
          </p>
        </div>
        {onCloseMobile && (
          <button
            type="button"
            onClick={onCloseMobile}
            aria-label="Close navigation menu"
            className="lg:hidden p-1.5 rounded-lg border"
            style={{ borderColor: T.border, color: T.textSecondary, background: T.surfaceSunken }}
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      {/* MAIN nav */}
      <nav className="px-3 pt-4 pb-2">
        <p className="text-xs font-semibold px-3 mb-2 tracking-widest uppercase" style={{ color: T.textMuted, letterSpacing: "0.08em" }}>
          {activeRole === "mentor" ? "Mentor Portal" : "Main"}
        </p>
        <div className="space-y-0.5">
          {navItems.map((item) => <NavLink key={item.path} {...item} />)}
        </div>
      </nav>

      {/* Divider */}
      <div className="mx-3 my-1" style={{ height: 1, background: T.divider }} />

      {/* ACCOUNT nav */}
      <nav className="px-3 pt-2 pb-2">
        <p className="text-xs font-semibold px-3 mb-2 tracking-widest uppercase" style={{ color: T.textMuted, letterSpacing: "0.08em" }}>
          Account
        </p>
        <div className="space-y-0.5">
          {NAV_ACCOUNT.map((item) => <NavLink key={item.path} {...item} />)}
          <button
            onClick={handleLogout}
            className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-all"
            style={{ color: T.navDefaultText, background: "transparent", borderLeft: "3px solid transparent" }}
            onMouseEnter={(e) => {
              e.currentTarget.style.color = T.status.danger.text;
              e.currentTarget.style.background = T.status.danger.bg;
            }}
            onMouseLeave={(e) => {
              e.currentTarget.style.color = T.navDefaultText;
              e.currentTarget.style.background = "transparent";
            }}
          >
            <LogOut className="w-4 h-4 flex-shrink-0" />
            <span className="font-medium">Logout</span>
          </button>
        </div>
      </nav>

      <div className="flex-1" />

      {/* Theme toggle */}
      <div className="px-4 pb-3">
        <button
          onClick={T.toggleTheme}
          aria-label={`Switch to ${T.isDark ? "Light" : "Dark"} mode`}
          className="w-full flex items-center justify-between px-3 py-2.5 rounded-lg text-sm transition-all border"
          style={{
            background: T.surfaceSunken,
            borderColor: T.border,
            color: T.textSecondary,
          }}
        >
          <div className="flex items-center gap-2.5">
            {T.isDark ? (
              <Moon className="w-4 h-4 flex-shrink-0" style={{ color: T.textAccent }} />
            ) : (
              <Sun className="w-4 h-4 flex-shrink-0" style={{ color: T.status.warning.text }} />
            )}
            <span className="text-xs font-medium" style={{ color: T.text }}>
              {T.isDark ? "Dark" : "Light"} Mode
            </span>
          </div>
          <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded uppercase" style={{ background: T.surface, color: T.textMuted, border: `1px solid ${T.border}` }}>
            {T.isDark ? "ON" : "OFF"}
          </span>
        </button>
      </div>

      {/* User card */}
      <div
        className="px-4 pb-4 pt-3"
        style={{ borderTop: `1px solid ${T.divider}` }}
      >
        <div className="flex items-center gap-3">
          <div
            className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0"
            style={{ background: T.accent, color: T.textOnAccent }}
          >
            {getUserInitials(user)}
          </div>
          <div className="min-w-0">
            <p className="text-xs font-semibold truncate" style={{ color: T.textPrimary }}>{getDisplayName(user)}</p>
            <p className="text-xs truncate" style={{ color: T.textMuted }}>{user?.department?.trim() || "Department not set"}</p>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <>
      <aside className="hidden lg:flex h-full flex-shrink-0" aria-label="Main sidebar navigation">
        {sidebarContent}
      </aside>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-black/50 cc-fade-in"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 h-full cc-scale-in" aria-label="Mobile sidebar navigation">
            {sidebarContent}
          </aside>
        </div>
      )}
    </>
  );
}
