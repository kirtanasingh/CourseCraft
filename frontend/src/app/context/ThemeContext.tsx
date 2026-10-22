import { createContext, useContext, useState, type ReactNode } from "react";

export interface ThemeTokens {
  isDark: boolean;
  toggleTheme: () => void;
  // surfaces
  pageBg: string;
  sidebarBg: string;
  sidebarBorder: string;
  headerBg: string;
  headerBorder: string;
  cardBg: string;
  cardBorder: string;
  cardShadow: string;
  cardStyle: React.CSSProperties;
  subCardBg: string;       // nested/inset card bg
  // text
  textPrimary: string;
  textSecondary: string;
  textMuted: string;
  // inputs
  inputBg: string;
  inputBorder: string;
  inputColor: string;
  // nav
  navActiveBg: string;
  navActiveBorder: string;
  navActiveText: string;
  navActiveIcon: string;
  navDefaultText: string;
  navHoverText: string;
  navHoverBg: string;
  // misc
  divider: string;
  tooltipBg: string;
  tooltipBorder: string;
}

const ThemeContext = createContext<ThemeTokens | null>(null);

function buildTokens(isDark: boolean, toggle: () => void): ThemeTokens {
  return {
    isDark,
    toggleTheme: toggle,
    pageBg:         isDark ? "#080920" : "#F1F5F9",
    sidebarBg:      isDark ? "#0C0D24" : "#FFFFFF",
    sidebarBorder:  isDark ? "#1E2050" : "#E2E8F0",
    headerBg:       isDark ? "#0C0D24" : "#FFFFFF",
    headerBorder:   isDark ? "#1E2050" : "#E2E8F0",
    cardBg:         isDark ? "#10122A" : "#FFFFFF",
    cardBorder:     isDark ? "#1E2050" : "#E2E8F0",
    cardShadow:     isDark
      ? "0 4px 32px rgba(8,9,32,0.6)"
      : "0 1px 3px rgba(0,0,0,0.08), 0 4px 16px rgba(0,0,0,0.04)",
    cardStyle: {
      background:   isDark ? "#10122A" : "#FFFFFF",
      border:       `1px solid ${isDark ? "#1E2050" : "#E2E8F0"}`,
      borderRadius: 14,
      boxShadow:    isDark
        ? "0 4px 32px rgba(8,9,32,0.6)"
        : "0 1px 3px rgba(0,0,0,0.08), 0 4px 16px rgba(0,0,0,0.04)",
    },
    subCardBg:      isDark ? "#0C0D24" : "#F8FAFC",
    textPrimary:    isDark ? "#F8FAFC" : "#0F172A",
    textSecondary:  isDark ? "#94A3B8" : "#475569",
    textMuted:      isDark ? "#475569" : "#94A3B8",
    inputBg:        isDark ? "#0D0F28" : "#FFFFFF",
    inputBorder:    isDark ? "#2D3167" : "#E2E8F0",
    inputColor:     isDark ? "#F8FAFC" : "#0F172A",
    navActiveBg:    isDark ? "rgba(79,70,229,0.12)" : "rgba(79,70,229,0.08)",
    navActiveBorder: "#4F46E5",
    navActiveText:  isDark ? "#F8FAFC" : "#4F46E5",
    navActiveIcon:  isDark ? "#818CF8" : "#4F46E5",
    navDefaultText: isDark ? "#475569" : "#64748B",
    navHoverText:   isDark ? "#94A3B8" : "#0F172A",
    navHoverBg:     isDark ? "rgba(79,70,229,0.06)" : "#F8FAFC",
    divider:        isDark ? "#1E2050" : "#E2E8F0",
    tooltipBg:      isDark ? "#0C0D24" : "#FFFFFF",
    tooltipBorder:  isDark ? "#1E2050" : "#E2E8F0",
  };
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [isDark, setIsDark] = useState(true);
  const tokens = buildTokens(isDark, () => setIsDark((v) => !v));
  return (
    <ThemeContext.Provider value={tokens}>
      {children}
    </ThemeContext.Provider>
  );
}

export function useTheme(): ThemeTokens {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used within ThemeProvider");
  return ctx;
}
