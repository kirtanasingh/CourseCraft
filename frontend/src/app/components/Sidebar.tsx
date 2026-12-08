import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type TouchEvent as ReactTouchEvent,
} from "react";
import { createPortal } from "react-dom";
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
  ChevronLeft,
  X,
} from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { getDisplayName, getUserInitials } from "../lib/userUtils";
import { LAYOUT_TOKENS, MOTION_DURATION, MOTION_EASE, usePrefersReducedMotion } from "../lib/motion";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "./ui/tooltip";

/** Set to false to disable hover-peek overlay expansion when sidebar is collapsed. */
export const ENABLE_SIDEBAR_HOVER_PEEK = true;

const SIDEBAR_STORAGE_KEY = "cc_sidebar_collapsed";
const HOVER_PEEK_OPEN_DELAY_MS = 220;
const HOVER_PEEK_CLOSE_DELAY_MS = 120;

function readInitialSidebarCollapsed(): boolean {
  try {
    const raw = window.localStorage.getItem(SIDEBAR_STORAGE_KEY);
    if (raw === "true") return true;
    if (raw === "false") return false;
  } catch {
    // Storage unavailable (private/sandboxed context)
  }
  if (typeof window !== "undefined") {
    return window.innerWidth >= 768 && window.innerWidth < 1024;
  }
  return false;
}

function saveSidebarCollapsed(collapsed: boolean): void {
  try {
    window.localStorage.setItem(SIDEBAR_STORAGE_KEY, collapsed ? "true" : "false");
  } catch {
    // Ignore storage write failure cleanly
  }
}

const NAV_FACULTY = [
  { path: "/dashboard",         label: "Dashboard",            icon: LayoutDashboard },
  { path: "/upload",            label: "New Course",           icon: Plus            },
  { path: "/detailed-syllabus", label: "Detailed Syllabus",    icon: BookOpenCheck   },
  { path: "/question-paper",    label: "Question Paper",       icon: FileQuestion    },
  { path: "/assignments",       label: "Assignment Generator", icon: FileSpreadsheet },
  { path: "/send-for-review",   label: "Send for Review",      icon: Send            },
  { path: "/analytics",         label: "Analytics",            icon: BarChart3       },
];

const NAV_MENTOR = [
  { path: "/mentor/overview",   label: "Overview",             icon: ShieldCheck     },
  { path: "/mentor/queue",      label: "Review Queue",         icon: ClipboardList   },
  { path: "/mentor/clusters",   label: "Manage Clusters",      icon: Layers          },
  { path: "/mentor/insights",   label: "Insights",             icon: TrendingUp      },
  { path: "/mentor/history",    label: "History",              icon: History         },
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
  const navigate = useNavigate();
  const T = useTheme();
  const { user, activeRole, logout } = useAuth();
  const reducedMotion = usePrefersReducedMotion();

  const [collapsed, setCollapsed] = useState<boolean>(readInitialSidebarCollapsed);
  const [hoverPeekOpen, setHoverPeekOpen] = useState(false);
  const hoverOpenTimerRef = useRef<number | null>(null);
  const hoverCloseTimerRef = useRef<number | null>(null);

  // Mobile drawer mount/exit lifecycle so backdrop + panel animate out cleanly
  const [mobileMounted, setMobileMounted] = useState(mobileOpen);
  const [mobileClosing, setMobileClosing] = useState(false);
  const mobileDrawerRef = useRef<HTMLDivElement | null>(null);
  const touchStartXRef = useRef<number | null>(null);
  const lastFocusedBeforeDrawerRef = useRef<HTMLElement | null>(null);

  const toggleCollapsed = useCallback(() => {
    setCollapsed((prev) => {
      const next = !prev;
      saveSidebarCollapsed(next);
      return next;
    });
    setHoverPeekOpen(false);
  }, []);

  // Keyboard shortcut: Ctrl+B / Cmd+B
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === "b") {
        const target = e.target as HTMLElement | null;
        if (target && target.isContentEditable) return;
        e.preventDefault();
        toggleCollapsed();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggleCollapsed]);

  // Mobile drawer open/close transition + body scroll lock + Escape + focus restoration
  useEffect(() => {
    if (mobileOpen) {
      lastFocusedBeforeDrawerRef.current = document.activeElement as HTMLElement | null;
      setMobileMounted(true);
      setMobileClosing(false);
      return;
    }
    if (!mobileMounted) return;
    setMobileClosing(true);
    const delay = reducedMotion ? 10 : MOTION_DURATION.normal;
    const t = window.setTimeout(() => {
      setMobileMounted(false);
      setMobileClosing(false);
      lastFocusedBeforeDrawerRef.current?.focus?.();
    }, delay);
    return () => window.clearTimeout(t);
  }, [mobileOpen, mobileMounted, reducedMotion]);

  // Strict scroll lock on body ONLY while mobile drawer is open (always cleaned up)
  useEffect(() => {
    if (!mobileMounted) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [mobileMounted]);

  // Focus trap + Escape key inside open mobile drawer
  useEffect(() => {
    if (!mobileMounted || mobileClosing) return;
    const drawerEl = mobileDrawerRef.current;
    if (drawerEl) {
      const focusables = drawerEl.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      focusables[0]?.focus();
    }

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onCloseMobile?.();
        return;
      }
      if (e.key === "Tab" && drawerEl) {
        const focusables = Array.from(
          drawerEl.querySelectorAll<HTMLElement>(
            'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])'
          )
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [mobileMounted, mobileClosing, onCloseMobile]);

  useEffect(() => {
    return () => {
      if (hoverOpenTimerRef.current) window.clearTimeout(hoverOpenTimerRef.current);
      if (hoverCloseTimerRef.current) window.clearTimeout(hoverCloseTimerRef.current);
    };
  }, []);

  const handleLogout = () => {
    logout();
    navigate("/");
  };

  const navItems = activeRole === "mentor" ? NAV_MENTOR : NAV_FACULTY;
  const isRouteActive = useCallback(
    (path: string) =>
      location.pathname === path ||
      (path === "/mentor/queue" && location.pathname.startsWith("/mentor/review")),
    [location.pathname]
  );

  // Hover-peek handlers on collapsed desktop rail
  const handleRailMouseEnter = () => {
    if (!ENABLE_SIDEBAR_HOVER_PEEK || !collapsed) return;
    if (hoverCloseTimerRef.current) {
      window.clearTimeout(hoverCloseTimerRef.current);
      hoverCloseTimerRef.current = null;
    }
    if (!hoverPeekOpen && !hoverOpenTimerRef.current) {
      hoverOpenTimerRef.current = window.setTimeout(() => {
        hoverOpenTimerRef.current = null;
        setHoverPeekOpen(true);
      }, HOVER_PEEK_OPEN_DELAY_MS);
    }
  };

  const handleRailMouseLeave = () => {
    if (hoverOpenTimerRef.current) {
      window.clearTimeout(hoverOpenTimerRef.current);
      hoverOpenTimerRef.current = null;
    }
    if (hoverPeekOpen) {
      hoverCloseTimerRef.current = window.setTimeout(() => {
        hoverCloseTimerRef.current = null;
        setHoverPeekOpen(false);
      }, HOVER_PEEK_CLOSE_DELAY_MS);
    }
  };

  const renderSidebarPanel = ({
    isCollapsedView,
    showLabels,
    isMobileDrawer = false,
    onNavClick,
    includeDesktopToggle = false,
  }: {
    isCollapsedView: boolean;
    showLabels: boolean;
    isMobileDrawer?: boolean;
    onNavClick?: () => void;
    includeDesktopToggle?: boolean;
  }) => {
    const labelTransition = reducedMotion
      ? undefined
      : `opacity ${MOTION_DURATION.normal}ms ${MOTION_EASE.out}, transform ${MOTION_DURATION.normal}ms ${MOTION_EASE.out}`;

    const NavGroup = ({
      title,
      items,
      extraContent,
    }: {
      title: string;
      items: typeof NAV_FACULTY;
      extraContent?: React.ReactNode;
    }) => {
      const groupRef = useRef<HTMLDivElement | null>(null);
      const linkRefs = useRef<Record<string, HTMLAnchorElement | null>>({});
      const [indicator, setIndicator] = useState<{ top: number; height: number; visible: boolean }>({
        top: 0,
        height: 40,
        visible: false,
      });

      useLayoutEffect(() => {
        const activeItem = items.find((item) => isRouteActive(item.path));
        const activeEl = activeItem ? linkRefs.current[activeItem.path] : null;
        if (activeEl && groupRef.current) {
          setIndicator({
            top: activeEl.offsetTop,
            height: activeEl.offsetHeight,
            visible: true,
          });
        } else {
          setIndicator((prev) => ({ ...prev, visible: false }));
        }
      }, [items, showLabels, isCollapsedView, location.pathname]);

      return (
        <nav className="px-2.5 pt-3 pb-2" aria-label={title}>
          <div className="h-5 px-3 mb-1.5 flex items-center overflow-hidden">
            <p
              className="text-xs font-semibold tracking-widest uppercase whitespace-nowrap"
              style={{
                color: T.textMuted,
                letterSpacing: "0.08em",
                opacity: showLabels ? 1 : 0,
                transform: showLabels ? "translateX(0)" : "translateX(-6px)",
                transition: labelTransition,
              }}
            >
              {title}
            </p>
          </div>
          <div ref={groupRef} className="relative space-y-0.5">
            {indicator.visible && (
              <div
                aria-hidden="true"
                className="pointer-events-none absolute left-0 right-0 rounded-lg"
                style={{
                  height: indicator.height,
                  transform: `translate3d(0, ${indicator.top}px, 0)`,
                  background: T.navActiveBg,
                  borderLeft: `3px solid ${T.navActiveBorder}`,
                  transition: reducedMotion
                    ? "none"
                    : `transform ${MOTION_DURATION.sidebar}ms ${MOTION_EASE.out}, height ${MOTION_DURATION.fast}ms ${MOTION_EASE.out}`,
                }}
              />
            )}
            {items.map((item) => {
              const Icon = item.icon;
              const isActive = isRouteActive(item.path);
              const linkNode = (
                <Link
                  key={item.path}
                  ref={(el) => {
                    linkRefs.current[item.path] = el;
                  }}
                  to={item.path}
                  onClick={onNavClick}
                  aria-current={isActive ? "page" : undefined}
                  aria-label={isCollapsedView ? item.label : undefined}
                  className="cc-pressable cc-focus-ring relative z-10 flex items-center py-2.5 rounded-lg text-sm overflow-hidden whitespace-nowrap"
                  style={{
                    paddingLeft: 14,
                    paddingRight: 12,
                    color: isActive ? T.navActiveText : T.navDefaultText,
                    background: isActive ? T.navActiveBg : "transparent",
                    borderLeft: isActive ? `3px solid ${T.navActiveBorder}` : "3px solid transparent",
                    transition: `color ${MOTION_DURATION.fast}ms ${MOTION_EASE.out}, background-color ${MOTION_DURATION.fast}ms ${MOTION_EASE.out}`,
                  }}
                  onMouseEnter={(e) => {
                    if (!isActive) {
                      e.currentTarget.style.color = T.navHoverText;
                      e.currentTarget.style.background = T.navHoverBg;
                    }
                  }}
                  onMouseLeave={(e) => {
                    if (!isActive) {
                      e.currentTarget.style.color = T.navDefaultText;
                      e.currentTarget.style.background = "transparent";
                    }
                  }}
                >
                  <span className="w-5 h-5 flex items-center justify-center flex-shrink-0">
                    <Icon
                      className="w-4 h-4 flex-shrink-0"
                      style={{ color: isActive ? T.navActiveIcon : "inherit" }}
                    />
                  </span>
                  <span
                    className="font-medium ml-3 whitespace-nowrap"
                    style={{
                      opacity: showLabels ? 1 : 0,
                      transform: showLabels ? "translateX(0)" : "translateX(-6px)",
                      transition: labelTransition,
                    }}
                  >
                    {item.label}
                  </span>
                </Link>
              );

              if (isCollapsedView) {
                return (
                  <Tooltip key={item.path}>
                    <TooltipTrigger asChild>{linkNode}</TooltipTrigger>
                    <TooltipContent
                      side="right"
                      sideOffset={10}
                      style={{
                        background: T.tooltipBg,
                        color: T.textPrimary,
                        border: `1px solid ${T.tooltipBorder}`,
                      }}
                    >
                      {item.label}
                    </TooltipContent>
                  </Tooltip>
                );
              }
              return linkNode;
            })}
            {extraContent}
          </div>
        </nav>
      );
    };

    const logoutBtn = (
      <button
        type="button"
        onClick={handleLogout}
        aria-label={isCollapsedView ? "Logout" : undefined}
        className="cc-pressable cc-focus-ring w-full flex items-center py-2.5 rounded-lg text-sm overflow-hidden whitespace-nowrap"
        style={{
          paddingLeft: 14,
          paddingRight: 12,
          color: T.navDefaultText,
          background: "transparent",
          borderLeft: "3px solid transparent",
          transition: `color ${MOTION_DURATION.fast}ms ${MOTION_EASE.out}, background-color ${MOTION_DURATION.fast}ms ${MOTION_EASE.out}`,
        }}
        onMouseEnter={(e) => {
          e.currentTarget.style.color = T.status.danger.text;
          e.currentTarget.style.background = T.status.danger.bg;
        }}
        onMouseLeave={(e) => {
          e.currentTarget.style.color = T.navDefaultText;
          e.currentTarget.style.background = "transparent";
        }}
      >
        <span className="w-5 h-5 flex items-center justify-center flex-shrink-0">
          <LogOut className="w-4 h-4 flex-shrink-0" />
        </span>
        <span
          className="font-medium ml-3 whitespace-nowrap"
          style={{
            opacity: showLabels ? 1 : 0,
            transform: showLabels ? "translateX(0)" : "translateX(-6px)",
            transition: labelTransition,
          }}
        >
          Logout
        </span>
      </button>
    );

    const themeButton = (
      <button
        type="button"
        onClick={T.toggleTheme}
        aria-label={`Switch to ${T.isDark ? "Light" : "Dark"} mode`}
        className="cc-pressable cc-focus-ring w-full flex items-center justify-between py-2.5 rounded-lg text-sm border overflow-hidden whitespace-nowrap"
        style={{
          paddingLeft: 15,
          paddingRight: 12,
          background: T.surfaceSunken,
          borderColor: T.border,
          color: T.textSecondary,
        }}
      >
        <div className="flex items-center min-w-0">
          <span className="w-5 h-5 flex items-center justify-center flex-shrink-0">
            {T.isDark ? (
              <Moon className="w-4 h-4 flex-shrink-0" style={{ color: T.textAccent }} />
            ) : (
              <Sun className="w-4 h-4 flex-shrink-0" style={{ color: T.status.warning.text }} />
            )}
          </span>
          <span
            className="text-xs font-medium ml-3 whitespace-nowrap"
            style={{
              color: T.text,
              opacity: showLabels ? 1 : 0,
              transform: showLabels ? "translateX(0)" : "translateX(-6px)",
              transition: labelTransition,
            }}
          >
            {T.isDark ? "Dark" : "Light"} Mode
          </span>
        </div>
        {showLabels && (
          <span
            className="text-[10px] font-semibold px-1.5 py-0.5 rounded uppercase flex-shrink-0"
            style={{
              background: T.surface,
              color: T.textMuted,
              border: `1px solid ${T.border}`,
              opacity: showLabels ? 1 : 0,
              transition: labelTransition,
            }}
          >
            {T.isDark ? "ON" : "OFF"}
          </span>
        )}
      </button>
    );

    return (
      <TooltipProvider delayDuration={180}>
        <div
          className="relative h-full w-full flex flex-col flex-shrink-0"
          style={{
            background: T.sidebarBg,
            borderRight: `1px solid ${T.sidebarBorder}`,
            paddingBottom: isMobileDrawer ? "env(safe-area-inset-bottom, 0px)" : undefined,
          }}
        >
          {/* Floating Desktop Collapse Toggle on rail border — keeps icons completely stationary */}
          {includeDesktopToggle && (
            <button
              type="button"
              data-testid="sidebar-collapse-toggle"
              onClick={toggleCollapsed}
              aria-expanded={!collapsed}
              aria-label={collapsed ? "Expand navigation sidebar (Ctrl+B)" : "Collapse navigation sidebar (Ctrl+B)"}
              title={collapsed ? "Expand sidebar (Ctrl+B)" : "Collapse sidebar (Ctrl+B)"}
              className="cc-pressable cc-focus-ring hidden md:flex items-center justify-center w-6 h-6 rounded-full border absolute -right-3 top-5 z-30"
              style={{
                background: T.surfaceRaised,
                borderColor: T.border,
                color: T.textSecondary,
                boxShadow: "var(--shadow-sm)",
              }}
            >
              <ChevronLeft
                className="w-3.5 h-3.5"
                style={{
                  transform: collapsed ? "rotate(180deg)" : "rotate(0deg)",
                  transition: reducedMotion
                    ? "none"
                    : `transform ${MOTION_DURATION.sidebar}ms ${MOTION_EASE.out}`,
                }}
              />
            </button>
          )}

          {/* Brand Header Strip (64px height aligns flush with top Header) */}
          <div
            className="h-16 px-5 flex items-center gap-3 flex-shrink-0 overflow-hidden"
            style={{ borderBottom: `1px solid ${T.sidebarBorder}` }}
          >
            <div
              className="flex items-center justify-center flex-shrink-0"
              style={{
                width: 32,
                height: 32,
                background: T.accent,
                clipPath: "polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%)",
              }}
            >
              <svg viewBox="0 0 24 24" style={{ width: 14, height: 14 }} fill={T.textOnAccent}>
                <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
              </svg>
            </div>
            <div
              className="min-w-0 flex-1 whitespace-nowrap"
              style={{
                opacity: showLabels ? 1 : 0,
                transform: showLabels ? "translateX(0)" : "translateX(-6px)",
                transition: labelTransition,
              }}
            >
              <p className="text-xs font-bold leading-tight truncate" style={{ color: T.textPrimary }}>
                Course Craft
              </p>
              <p className="text-xs truncate" style={{ color: T.textMuted }}>
                {activeRole === "mentor" ? "Cluster Mentor" : "Faculty Studio"}
              </p>
            </div>
            {isMobileDrawer && onCloseMobile && (
              <button
                type="button"
                onClick={onCloseMobile}
                aria-label="Close navigation menu"
                className="cc-focus-ring md:hidden p-2 rounded-lg border min-w-[44px] min-h-[44px] flex items-center justify-center"
                style={{ borderColor: T.border, color: T.textSecondary, background: T.surfaceSunken }}
              >
                <X className="w-4 h-4" />
              </button>
            )}
          </div>

          <div className="flex-1 min-h-0 overflow-y-auto overflow-x-hidden flex flex-col">
            <NavGroup title={activeRole === "mentor" ? "Mentor Portal" : "Main"} items={navItems} />

            {/* Divider */}
            <div className="mx-3 my-1 flex-shrink-0" style={{ height: 1, background: T.divider }} />

            <NavGroup
              title="Account"
              items={NAV_ACCOUNT}
              extraContent={
                isCollapsedView ? (
                  <Tooltip>
                    <TooltipTrigger asChild>{logoutBtn}</TooltipTrigger>
                    <TooltipContent
                      side="right"
                      sideOffset={10}
                      style={{
                        background: T.tooltipBg,
                        color: T.textPrimary,
                        border: `1px solid ${T.tooltipBorder}`,
                      }}
                    >
                      Logout
                    </TooltipContent>
                  </Tooltip>
                ) : (
                  logoutBtn
                )
              }
            />

            <div className="flex-1" />

            {/* Theme toggle */}
            <div className="px-2.5 pb-3">
              {isCollapsedView ? (
                <Tooltip>
                  <TooltipTrigger asChild>{themeButton}</TooltipTrigger>
                  <TooltipContent
                    side="right"
                    sideOffset={10}
                    style={{
                      background: T.tooltipBg,
                      color: T.textPrimary,
                      border: `1px solid ${T.tooltipBorder}`,
                    }}
                  >
                    {T.isDark ? "Switch to Light Mode" : "Switch to Dark Mode"}
                  </TooltipContent>
                </Tooltip>
              ) : (
                themeButton
              )}
            </div>

            {/* User card */}
            <div className="px-5 pb-4 pt-3 overflow-hidden" style={{ borderTop: `1px solid ${T.divider}` }}>
              <div className="flex items-center">
                <div
                  className="w-8 h-8 rounded-full flex items-center justify-center text-xs font-bold flex-shrink-0"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  {getUserInitials(user)}
                </div>
                <div
                  className="min-w-0 ml-3 whitespace-nowrap"
                  style={{
                    opacity: showLabels ? 1 : 0,
                    transform: showLabels ? "translateX(0)" : "translateX(-6px)",
                    transition: labelTransition,
                  }}
                >
                  <p className="text-xs font-semibold truncate" style={{ color: T.textPrimary }}>
                    {getDisplayName(user)}
                  </p>
                  <p className="text-xs truncate" style={{ color: T.textMuted }}>
                    {user?.department?.trim() || "Department not set"}
                  </p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </TooltipProvider>
    );
  };

  const handleTouchStart = (e: ReactTouchEvent) => {
    touchStartXRef.current = e.touches[0]?.clientX ?? null;
  };
  const handleTouchEnd = (e: ReactTouchEvent) => {
    if (touchStartXRef.current === null) return;
    const endX = e.changedTouches[0]?.clientX ?? touchStartXRef.current;
    if (touchStartXRef.current - endX > 56) {
      onCloseMobile?.();
    }
    touchStartXRef.current = null;
  };

  const desktopWidth = collapsed ? LAYOUT_TOKENS.sidebarCollapsedPx : LAYOUT_TOKENS.sidebarExpandedPx;

  return (
    <>
      {/* Desktop & Tablet (>= 768px) smoothly collapsing sidebar */}
      <aside
        aria-label="Main sidebar navigation"
        className="hidden md:flex h-full flex-shrink-0 cc-sidebar-shell relative z-20"
        style={{
          width: desktopWidth,
          transition: reducedMotion
            ? "none"
            : `width ${MOTION_DURATION.sidebar}ms ${MOTION_EASE.out}`,
        }}
        onMouseEnter={handleRailMouseEnter}
        onMouseLeave={handleRailMouseLeave}
      >
        {renderSidebarPanel({
          isCollapsedView: collapsed && !hoverPeekOpen,
          showLabels: !collapsed,
          onNavClick: undefined,
          includeDesktopToggle: true,
        })}

        {/* Optional hover-peek floating overlay without pushing content width */}
        {ENABLE_SIDEBAR_HOVER_PEEK && collapsed && hoverPeekOpen && (
          <div
            className="fixed left-0 top-0 bottom-0 z-40 cc-fade-in"
            style={{
              width: LAYOUT_TOKENS.sidebarExpandedPx,
              boxShadow: "var(--shadow-lg)",
            }}
          >
            {renderSidebarPanel({
              isCollapsedView: false,
              showLabels: true,
              onNavClick: () => setHoverPeekOpen(false),
              includeDesktopToggle: true,
            })}
          </div>
        )}
      </aside>

      {/* Mobile (< 768px) off-canvas drawer portaled to document.body */}
      {mobileMounted &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            className="fixed inset-0 z-50 md:hidden flex"
            role="dialog"
            aria-modal="true"
            aria-label="Mobile sidebar navigation"
          >
            <div
              className={`fixed inset-0 bg-black/50 ${mobileClosing ? "cc-fade-out" : "cc-fade-in"}`}
              onClick={onCloseMobile}
              aria-hidden="true"
            />
            <div
              ref={mobileDrawerRef}
              onTouchStart={handleTouchStart}
              onTouchEnd={handleTouchEnd}
              className={`relative z-10 h-full ${mobileClosing ? "cc-drawer-exit" : "cc-drawer-enter"}`}
              style={{ width: LAYOUT_TOKENS.sidebarExpandedPx }}
            >
              {renderSidebarPanel({
                isCollapsedView: false,
                showLabels: true,
                isMobileDrawer: true,
                onNavClick: onCloseMobile,
              })}
            </div>
          </div>,
          document.body
        )}
    </>
  );
}
