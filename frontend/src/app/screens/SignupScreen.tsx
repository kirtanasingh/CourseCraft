import { useState } from "react";
import { useNavigate } from "react-router";
import { useTheme } from "../context/ThemeContext";
import { Eye, EyeOff, User, Mail, CreditCard, Lock, ArrowLeft, Sun, Moon } from "lucide-react";
import { authApi, saveSession } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import { KNOWN_DEPARTMENTS } from "../lib/userUtils";
import { ProfessorIllustration } from "../../imports/ProfessorIllustration";

const DEPARTMENTS = KNOWN_DEPARTMENTS;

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

export function SignupScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const { refreshUser } = useAuth();
  const { isDark, toggleTheme } = T;
  const [form, setForm] = useState({
    fullName: "",
    email: "",
    employeeId: "",
    department: "",
    password: "",
    confirmPassword: "",
  });
  const [showPw, setShowPw] = useState(false);
  const [showCpw, setShowCpw] = useState(false);
  const [error, setError] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);

  const set = (k: keyof typeof form) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm((f) => ({ ...f, [k]: e.target.value }));

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = form.fullName.trim();
    if (!cleanName) {
      setError("Full name is required.");
      return;
    }
    if (form.password !== form.confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setError("");
    setIsSubmitting(true);
    try {
      const { access_token } = await authApi.register({
        email: form.email.trim(),
        password: form.password,
        full_name: cleanName,
        employee_id: form.employeeId.trim() || undefined,
        department: form.department || undefined,
      });
      saveSession(access_token);
      await refreshUser();
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create the account.");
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
    padding: "12px 14px 12px 40px",
    outline: "none",
    transition: "border-color 0.15s, box-shadow 0.15s",
  };

  const onFocus = (e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) => {
    e.target.style.borderColor = T.accent;
    e.target.style.boxShadow = `0 0 0 3px ${T.accent}33`;
  };
  const onBlur = (e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) => {
    e.target.style.borderColor = T.inputBorder;
    e.target.style.boxShadow = "none";
  };

  const IconWrap = ({ icon: Icon }: { icon: React.ElementType }) => (
    <Icon
      className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none"
      style={{ color: T.textMuted }}
    />
  );

  return (
    <div className="flex h-screen overflow-hidden" style={{ background: T.pageBg, color: T.textPrimary, transition: "background 200ms, color 200ms" }}>

      {/* ── LEFT ── */}
      <div
        className="relative flex flex-col items-center justify-center overflow-hidden flex-shrink-0"
        style={{ width: "50%", background: isDark ? "#0A0B1E" : "#1E2050", color: "#FFFFFF" }} /* color-ok: brand illustration hero sidebar */
      >
        <div
          className="absolute inset-0 pointer-events-none"
          style={{ background: `radial-gradient(ellipse 640px 520px at 50% 52%, ${T.accent}33 0%, transparent 70%)` }}
        />

        {/* Back arrow */}
        <button
          onClick={() => navigate("/")}
          className="absolute top-7 left-8 flex items-center gap-1.5 z-10 transition-opacity hover:opacity-80" /* color-ok: hover opacity */
          style={{ color: "#94A3B8", fontSize: 13 }} /* color-ok: brand hero back link */
        >
          <ArrowLeft className="w-4 h-4" />
          Home
        </button>

        {/* Logo top-left — shifted right of back button */}
        <div className="absolute top-7 flex items-center gap-2.5 z-10" style={{ left: "50%", transform: "translateX(-50%)" }}>
          <HexLogo size={28} bg={T.accent} />
          <span className="font-semibold text-white" style={{ fontSize: 16 }} /* color-ok: brand hero text */>Course Craft</span>
        </div>

        {/* Illustration */}
        <div className="relative z-10 w-72 mb-6">
          <ProfessorIllustration />
        </div>

        {/* Quote */}
        <div className="relative z-10 text-center px-10 max-w-xs">
          <p className="font-medium text-white leading-snug mb-2" style={{ fontSize: 16, fontStyle: "italic" }} /* color-ok: brand hero quote */>
            &quot;Your AAP, generated in minutes — not days&quot;
          </p>
          <p style={{ color: "#818CF8", fontSize: 13 }} /* color-ok: brand hero subtitle */>Join faculty at VIT Mumbai</p>
        </div>
      </div>

      {/* ── RIGHT ── */}
      <div
        className="flex flex-col flex-1 overflow-auto"
        style={{ background: T.pageBg, color: T.textPrimary, transition: "background 200ms" }}
      >
        {/* Top-right: theme toggle + login link */}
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
            Already have an account?{" "}
            <button
              onClick={() => navigate("/login")}
              className="font-medium hover:underline"
              style={{ color: T.accent, fontSize: 13 }}
            >
              Log In →
            </button>
          </p>
        </div>

        {/* Centered form */}
        <div className="flex flex-col items-center justify-center flex-1 px-10 py-6">
          <div className="w-full max-w-sm">

            {/* Hex icon centered */}
            <div className="flex justify-center mb-1">
              <HexLogo size={36} bg={T.accent} />
            </div>

            <p className="text-center mt-5" style={{ color: T.textSecondary, fontSize: 14 }}>
              Get started today
            </p>
            <h1 className="text-center font-bold mb-7" style={{ color: T.textPrimary, fontSize: 28, lineHeight: 1.2 }}>
              Create your account
            </h1>

            <form onSubmit={handleSubmit} className="flex flex-col gap-3">
              {/* Full Name */}
              <div className="relative">
                <IconWrap icon={User} />
                <input
                  type="text"
                  placeholder="Full Name"
                  value={form.fullName}
                  onChange={set("fullName")}
                  required
                  onFocus={onFocus}
                  onBlur={onBlur}
                  style={BASE_INPUT}
                />
              </div>

              {/* Email */}
              <div className="relative">
                <IconWrap icon={Mail} />
                <input
                  type="email"
                  placeholder="Email Address"
                  value={form.email}
                  onChange={set("email")}
                  required
                  onFocus={onFocus}
                  onBlur={onBlur}
                  style={BASE_INPUT}
                />
              </div>

              {/* Employee ID */}
              <div className="relative">
                <IconWrap icon={CreditCard} />
                <input
                  type="text"
                  placeholder="Employee ID"
                  value={form.employeeId}
                  onChange={set("employeeId")}
                  required
                  onFocus={onFocus}
                  onBlur={onBlur}
                  style={BASE_INPUT}
                />
              </div>

              {/* Department */}
              <select
                value={form.department}
                onChange={set("department")}
                required
                onFocus={onFocus}
                onBlur={onBlur}
                style={{
                  ...BASE_INPUT,
                  paddingLeft: "14px",
                  appearance: "none",
                  cursor: "pointer",
                }}
              >
                <option value="" disabled style={{ backgroundColor: T.surface, color: T.textPrimary }}>Department</option>
                {DEPARTMENTS.map((d) => <option key={d} value={d} style={{ backgroundColor: T.surface, color: T.textPrimary }}>{d}</option>)}
              </select>

              {/* Password */}
              <div className="relative">
                <IconWrap icon={Lock} />
                <input
                  type={showPw ? "text" : "password"}
                  placeholder="Password"
                  value={form.password}
                  onChange={set("password")}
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

              {/* Confirm Password */}
              <div className="relative">
                <IconWrap icon={Lock} />
                <input
                  type={showCpw ? "text" : "password"}
                  placeholder="Confirm Password"
                  value={form.confirmPassword}
                  onChange={set("confirmPassword")}
                  required
                  onFocus={onFocus}
                  onBlur={onBlur}
                  style={{ ...BASE_INPUT, paddingRight: "44px" }}
                />
                <button
                  type="button"
                  onClick={() => setShowCpw((v) => !v)}
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 p-0.5 transition-opacity hover:opacity-80" /* color-ok: hover opacity */
                  style={{ color: T.textMuted }}
                >
                  {showCpw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>

              {/* Submit */}
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full font-medium rounded-lg transition-colors"
                style={{
                  background: T.accent,
                  color: T.textOnAccent,
                  height: 48,
                  fontSize: 15,
                  marginTop: 8,
                  borderRadius: 8,
                  boxShadow: `0 4px 20px ${T.accent}40`,
                }}
              >
                {isSubmitting ? "Creating account…" : "Create Account"}
              </button>
              {error && <p className="text-center" style={{ color: T.status.failed.text, fontSize: 13 }}>{error}</p>}
            </form>

            <p className="text-center mt-4" style={{ color: T.textMuted, fontSize: 12 }}>
              By signing up you agree to our Terms of Service
            </p>
          </div>
        </div>

        <div className="pb-7" />
      </div>
    </div>
  );
}
