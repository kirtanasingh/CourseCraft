import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export interface StatusPair {
  bg: string;
  text: string;
  border: string;
}

export interface StatusTokens {
  warning: StatusPair;
  success: StatusPair;
  danger: StatusPair;
  failed: StatusPair;
  info: StatusPair;
  running: StatusPair;
  pending: StatusPair;
  queued: StatusPair;
  neutral: StatusPair;
}

export interface ThemeTokens {
  theme: "dark" | "light";
  isDark: boolean;
  toggleTheme: () => void;
  setTheme: (theme: "dark" | "light") => void;

  // Self reference for backward compatibility with destructuring { tokens: T }
  tokens: ThemeTokens;

  // Semantic surfaces
  surface: string;
  surfaceRaised: string;
  surfaceSunken: string;
  border: string;

  // Semantic text
  text: string;           // primary text (>= 16:1 contrast against surface)
  textSecondary: string;  // secondary text (>= 9:1 contrast against surface)
  textMuted: string;      // muted text (>= 4.5:1 WCAG AA contrast against surface)
  textOnAccent: string;   // text on accent background (pure white)

  // Semantic accent
  accent: string;
  accentHover: string;
  accentBorder: string;
  accentForeground: string;
  textAccent: string;

  // Status pairs (each with bg, text, border)
  status: StatusTokens;

  // Backward compatibility tokens
  pageBg: string;
  sidebarBg: string;
  sidebarBorder: string;
  headerBg: string;
  headerBorder: string;
  cardBg: string;
  cardBorder: string;
  cardShadow: string;
  cardStyle: React.CSSProperties;
  subCardBg: string;
  textPrimary: string;
  inputBg: string;
  inputBorder: string;
  inputColor: string;
  navActiveBg: string;
  navActiveBorder: string;
  navActiveText: string;
  navActiveIcon: string;
  navDefaultText: string;
  navHoverText: string;
  navHoverBg: string;
  divider: string;
  tooltipBg: string;
  tooltipBorder: string;
}

const ThemeContext = createContext<ThemeTokens | null>(null);

const STORAGE_KEY = "ppn_theme";

function withLegacyTokens(tokens: Omit<ThemeTokens, "tokens">): ThemeTokens {
  const legacy = {
    pageBg: tokens.surfaceSunken,
    sidebarBg: tokens.surface,
    sidebarBorder: tokens.border,
    headerBg: tokens.surface,
    headerBorder: tokens.border,
    cardBg: tokens.surface,
    cardBorder: tokens.border,
    cardShadow: "none",
    cardStyle: {
      background: tokens.surface,
      color: tokens.text,
      border: `1px solid ${tokens.border}`,
      borderRadius: 14,
    },
    subCardBg: tokens.surfaceSunken,
    textPrimary: tokens.text,
    inputBg: tokens.surface,
    inputBorder: tokens.border,
    inputColor: tokens.text,
    navActiveBg: `${tokens.accent}14`,
    navActiveBorder: tokens.accent,
    navActiveText: tokens.text,
    navActiveIcon: tokens.textAccent,
    navDefaultText: tokens.textMuted,
    navHoverText: tokens.text,
    navHoverBg: tokens.surfaceSunken,
    divider: tokens.border,
    tooltipBg: tokens.surfaceRaised,
    tooltipBorder: tokens.border,
  };

  const normalized = { ...tokens, ...legacy, ...tokens } as ThemeTokens;
  normalized.tokens = normalized;
  return normalized;
}

function buildTokens(
  isDark: boolean,
  toggle: () => void,
  setThemeFn: (theme: "dark" | "light") => void
): ThemeTokens {
  const surface = isDark ? "#10122A" : "#FFFFFF";
  const surfaceRaised = isDark ? "#161938" : "#FFFFFF";
  const surfaceSunken = isDark ? "#0C0D24" : "#F1F5F9";
  const border = isDark ? "#1E2050" : "#E2E8F0";

  const text = isDark ? "#F8FAFC" : "#0F172A";
  const textSecondary = isDark ? "#CBD5E1" : "#334155";
  const textMuted = isDark ? "#94A3B8" : "#475569";
  const textOnAccent = "#FFFFFF";

  const accent = "#4F46E5";
  const accentHover = isDark ? "#6366F1" : "#4338CA";
  const accentBorder = isDark ? "#818CF8" : "#6366F1";
  const accentForeground = "#FFFFFF";
  const textAccent = isDark ? "#818CF8" : "#4338CA";

  const status: StatusTokens = {
    warning: {
      bg: isDark ? "rgba(245, 158, 11, 0.16)" : "#FEF3C7",
      text: isDark ? "#FDE68A" : "#92400E",
      border: isDark ? "rgba(245, 158, 11, 0.45)" : "#FCD34D",
    },
    success: {
      bg: isDark ? "rgba(16, 185, 129, 0.16)" : "#DCFCE7",
      text: isDark ? "#A7F3D0" : "#166534",
      border: isDark ? "rgba(16, 185, 129, 0.45)" : "#86EFAC",
    },
    danger: {
      bg: isDark ? "rgba(239, 68, 68, 0.16)" : "#FEE2E2",
      text: isDark ? "#FECACA" : "#991B1B",
      border: isDark ? "rgba(239, 68, 68, 0.45)" : "#FCA5A5",
    },
    failed: {
      bg: isDark ? "rgba(239, 68, 68, 0.16)" : "#FEE2E2",
      text: isDark ? "#FECACA" : "#991B1B",
      border: isDark ? "rgba(239, 68, 68, 0.45)" : "#FCA5A5",
    },
    info: {
      bg: isDark ? "rgba(99, 102, 241, 0.16)" : "#E0E7FF",
      text: isDark ? "#C7D2FE" : "#3730A3",
      border: isDark ? "rgba(99, 102, 241, 0.45)" : "#A5B4FC",
    },
    running: {
      bg: isDark ? "rgba(14, 165, 233, 0.16)" : "#E0F2FE",
      text: isDark ? "#7DD3FC" : "#0369A1",
      border: isDark ? "rgba(14, 165, 233, 0.45)" : "#BAE6FD",
    },
    pending: {
      bg: isDark ? "rgba(234, 179, 8, 0.16)" : "#FEF9C3",
      text: isDark ? "#FDE047" : "#854D0E",
      border: isDark ? "rgba(234, 179, 8, 0.45)" : "#FDE047",
    },
    queued: {
      bg: isDark ? "rgba(148, 163, 184, 0.16)" : "#F1F5F9",
      text: isDark ? "#E2E8F0" : "#334155",
      border: isDark ? "rgba(148, 163, 184, 0.35)" : "#CBD5E1",
    },
    neutral: {
      bg: isDark ? "rgba(148, 163, 184, 0.16)" : "#F1F5F9",
      text: isDark ? "#E2E8F0" : "#334155",
      border: isDark ? "rgba(148, 163, 184, 0.35)" : "#CBD5E1",
    },
  };

  const tokensObj: Omit<ThemeTokens, "tokens"> = {
    theme: isDark ? "dark" : "light",
    isDark,
    toggleTheme: toggle,
    setTheme: setThemeFn,

    surface,
    surfaceRaised,
    surfaceSunken,
    border,

    text,
    textSecondary,
    textMuted,
    textOnAccent,

    accent,
    accentHover,
    accentBorder,
    accentForeground,
    textAccent,

    status,

    pageBg: isDark ? "#080920" : "#F8FAFC",
    sidebarBg: isDark ? "#0C0D24" : "#FFFFFF",
    sidebarBorder: border,
    headerBg: isDark ? "#0C0D24" : "#FFFFFF",
    headerBorder: border,
    cardBg: surface,
    cardBorder: border,
    cardShadow: isDark
      ? "0 4px 32px rgba(8,9,32,0.6)"
      : "0 1px 3px rgba(0,0,0,0.08), 0 4px 16px rgba(0,0,0,0.04)",
    cardStyle: {
      background: surface,
      color: text,
      border: `1px solid ${border}`,
      borderRadius: 14,
      boxShadow: isDark
        ? "0 4px 32px rgba(8,9,32,0.6)"
        : "0 1px 3px rgba(0,0,0,0.08), 0 4px 16px rgba(0,0,0,0.04)",
    },
    subCardBg: surfaceSunken,
    textPrimary: text,
    inputBg: isDark ? "#0D0F28" : "#FFFFFF",
    inputBorder: isDark ? "#2D3167" : "#CBD5E1",
    inputColor: text,
    navActiveBg: isDark ? "rgba(79,70,229,0.12)" : "rgba(79,70,229,0.08)",
    navActiveBorder: "#4F46E5",
    navActiveText: isDark ? "#F8FAFC" : "#4F46E5",
    navActiveIcon: isDark ? "#818CF8" : "#4F46E5",
    navDefaultText: isDark ? "#94A3B8" : "#475569",
    navHoverText: isDark ? "#F8FAFC" : "#0F172A",
    navHoverBg: isDark ? "rgba(79,70,229,0.06)" : "#F1F5F9",
    divider: border,
    tooltipBg: surfaceRaised,
    tooltipBorder: border,
  };
  return withLegacyTokens(tokensObj);
}

function applyThemeToDocument(isDark: boolean) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  const themeName = isDark ? "dark" : "light";
  root.setAttribute("data-theme", themeName);
  root.style.colorScheme = themeName;
  if (isDark) {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [isDark, setIsDark] = useState<boolean>(() => {
    if (typeof window !== "undefined") {
      const saved = localStorage.getItem(STORAGE_KEY);
      if (saved === "light") return false;
      if (saved === "dark") return true;
    }
    return true;
  });

  useEffect(() => {
    applyThemeToDocument(isDark);
    try {
      localStorage.setItem(STORAGE_KEY, isDark ? "dark" : "light");
    } catch {
      // ignore
    }
  }, [isDark]);

  const toggle = () => setIsDark((prev) => !prev);
  const setThemeExplicit = (t: "dark" | "light") => setIsDark(t === "dark");

  const tokens = buildTokens(isDark, toggle, setThemeExplicit);

  return (
    <ThemeContext.Provider value={tokens}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeTokens {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    return buildTokens(true, () => {}, () => {});
  }
  return withLegacyTokens(ctx);
}

export { StatusBadge, SizeBadge, StepChip, Card } from "../components/ThemeComponents";
export type { StatusVariant, StatusBadgeProps, SizeBadgeProps, StepChipProps, CardProps } from "../components/ThemeComponents";
