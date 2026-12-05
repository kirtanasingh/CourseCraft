import { useState } from "react";
import { useNavigate } from "react-router";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { Eye, EyeOff, Mail, Sun, Moon } from "lucide-react";
import { authApi, saveSession } from "../lib/api";
import { ProfessorIllustration } from "../../imports/ProfessorIllustration";

function HexLogo({ size = 32, bg }: { size?: number; bg?: string }) {
  return (
    <div
      className="flex items-center justify-center flex-shrink-0"
      style={{
        width: size,
        height: size,
        background: bg,
        clipPath: "polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%)",
      }}
    >
      <svg viewBox="0 0 24 24" style={{ width: size * 0.5, height: size * 0.5 }} fill="currentColor">
        <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
      </svg>
    </div>
  );
}

export function LoginScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const { isDark, toggleTheme } = T;
  const { refreshUser } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setIsSubmitting(true);
    try {
      const { access_token } = await authApi.login(email, password);
      saveSession(access_token);
      const profile = await refreshUser();
      const roles = profile?.roles ?? [];
      if (roles.includes("cluster_mentor") && !roles.includes("faculty")) {
        navigate("/mentor/overview");
      } else {
        navigate("/dashboard");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to sign in.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const BASE_INPUT: React.CSSProperties = {
    width: "100%",
    background: T.inputBg,
    border: `1px solid ${T.inputBorder}`,
    borderRadius: "8px",
    color: T.inputColor,
    fontSize: "14px",
    padding: "12px 14px",
    outline: "none",
    transition: "border-color 0.15s, box-shadow 0.15s",
  };

  const onFocus = (e: React.FocusEvent<HTMLInputElement>) => {
    e.target.style.borderColor = T.accent;
    e.target.style.boxShadow = `0 0 0 3px ${T.accent}33`;
  };
  const onBlur = (e: React.FocusEvent<HTMLInputElement>) => {
    e.target.style.borderColor = T.inputBorder;
    e.target.style.boxShadow = "none";
  };

  return (
    <div className="flex h-screen overflow-hidden" style={{ background: T.pageBg, color: T.textPrimary, transition: "background 200ms, color 200ms" }}>

      {/* ── LEFT ── */}
      <div
        className="relative flex flex-col items-center justify-center overflow-hidden flex-shrink-0"
        style={{ width: "50%", background: isDark ? "#0A0B1E" : "#1E2050", color: "#FFFFFF" }} /* color-ok: brand illustration hero sidebar */
      >
        {/* Ambient glow */}
        <div
          className="absolute inset-0 pointer-events-none"
          style={{ background: `radial-gradient(ellipse 640px 520px at 50% 52%, ${T.accent}33 0%, transparent 70%)` }}
        />

        {/* Logo top-left */}
        <div className="absolute top-7 left-8 flex items-center gap-2.5 z-10">
          <HexLogo size={28} bg={T.accent} />
          <span className="font-semibold text-white" style={{ fontSize: 16 }} /* color-ok: brand header text */>Course Craft</span>
        </div>

        {/* Illustration */}
        <div className="relative z-10 w-72 mb-6">
          <ProfessorIllustration />
        </div>

        {/* Quote */}
        <div className="relative z-10 text-center px-10 max-w-xs">
          <p className="font-medium text-white leading-snug mb-2" style={{ fontSize: 16, fontStyle: "italic" }} /* color-ok: brand hero quote */>
            &quot;Generate your complete AAP in minutes&quot;
          </p>
          <p style={{ color: "#818CF8", fontSize: 13 }} /* color-ok: brand hero subtitle */>Powered by 17 AI agents</p>
        </div>
      </div>

      {/* ── RIGHT ── */}
      <div
        className="flex flex-col flex-1 overflow-auto"
        style={{ background: T.pageBg, color: T.textPrimary, transition: "background 200ms" }}
      >
        {/* Top-right: Theme toggle + Sign up link */}
        <div className="flex items-center justify-end gap-4 px-8 pt-7">
          <button
            onClick={toggleTheme}
            className="flex items-center justify-center w-8 h-8 rounded-lg border transition-colors"
            style={{ borderColor: T.border, background: T.surface, color: T.textSecondary }}
            title={isDark ? "Switch to light mode" : "Switch to dark mode"}
            aria-label="Toggle theme"
          >
            {isDark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
          </button>
          <p style={{ color: T.textSecondary, fontSize: 13 }}>
            Don&apos;t have an account?{" "}
            <button
              onClick={() => navigate("/signup")}
              className="font-medium hover:underline"
              style={{ color: T.accent, fontSize: 13 }}
            >
              Sign Up →
            </button>
          </p>
        </div>

        {/* Centered form */}
        <div className="flex flex-col items-center justify-center flex-1 px-10">
          <div className="w-full max-w-sm">

            {/* Hex icon — centered */}
            <div className="flex justify-center mb-6">
              <HexLogo size={36} bg={T.accent} />
            </div>

            {/* Headings — centered */}
            <p className="text-center" style={{ color: T.textSecondary, fontSize: 14, marginTop: 24 }}>
              Welcome back
            </p>
            <h1 className="text-center font-bold" style={{ color: T.textPrimary, fontSize: 28, lineHeight: 1.2, marginBottom: 32 }}>
              Faculty Login
            </h1>

            <form onSubmit={handleLogin}>
              {/* Email */}
              <div className="relative mb-3">
                <Mail
                  className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none"
                  style={{ color: T.textMuted }}
                />
                <input
                  type="email"
                  placeholder="Email address"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  onFocus={onFocus}
                  onBlur={onBlur}
                  style={{ ...BASE_INPUT, paddingLeft: "40px" }}
                />
              </div>

              {/* Password */}
              <div className="relative mb-0">
                <input
                  type={showPw ? "text" : "password"}
                  placeholder="Password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  onFocus={onFocus}
                  onBlur={onBlur}
                  style={{ ...BASE_INPUT, paddingRight: "44px" }}
                />
                <button
                  type="button"
                  onClick={() => setShowPw((v) => !v)}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 p-0.5 transition-opacity hover:opacity-80" /* color-ok: hover opacity */
                  style={{ color: T.textMuted }}
                >
                  {showPw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>

              {/* Sign In */}
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full font-medium rounded-lg transition-colors"
                style={{
                  background: T.accent,
                  color: T.textOnAccent,
                  height: 48,
                  fontSize: 15,
                  marginTop: 20,
                  borderRadius: 8,
                  boxShadow: `0 4px 20px ${T.accent}40`,
                }}
              >
                {isSubmitting ? "Signing in…" : "Sign In"}
              </button>
              {error && <p className="mt-3 text-center" style={{ color: T.status.failed.text, fontSize: 13 }}>{error}</p>}
            </form>

            <p className="text-center mt-5" style={{ color: T.textMuted, fontSize: 12 }}>
              Faculty access only
            </p>
          </div>
        </div>

        {/* Bottom spacer */}
        <div className="pb-7" />
      </div>
    </div>
  );
}
