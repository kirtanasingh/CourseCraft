import { useState } from "react";
import { useNavigate } from "react-router";
import { Eye, EyeOff, User, Mail, CreditCard, Lock, ArrowLeft } from "lucide-react";
import { authApi, saveSession } from "../lib/api";

const DEPARTMENTS = ["INFT", "CMPN", "EXCS", "EXTC", "BIOM"];

function HexLogo({ size = 32, bg = "#4F46E5" }: { size?: number; bg?: string }) {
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
      <svg viewBox="0 0 24 24" style={{ width: size * 0.5, height: size * 0.5 }} fill="white">
        <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
      </svg>
    </div>
  );
}

function ProfessorIllustration() {
  return (
    <svg viewBox="0 0 340 380" xmlns="http://www.w3.org/2000/svg" className="w-full max-w-xs">
      <ellipse cx="170" cy="345" rx="130" ry="16" fill="rgba(79,70,229,0.15)" />
      <rect x="40" y="270" width="260" height="12" rx="4" fill="#1e2050" />
      <rect x="62" y="282" width="10" height="55" rx="3" fill="#16184a" />
      <rect x="268" y="282" width="10" height="55" rx="3" fill="#16184a" />
      <rect x="132" y="182" width="108" height="78" rx="6" fill="#0f1035" stroke="#2d3180" strokeWidth="1.5" />
      <rect x="138" y="188" width="96" height="66" rx="4" fill="#060818" />
      <rect x="138" y="188" width="96" height="66" rx="4" fill="rgba(79,70,229,0.07)" />
      {[0, 1, 2, 3, 4].map((i) => (
        <rect key={i} x="144" y={196 + i * 11} width={i % 3 === 0 ? 58 : i % 3 === 1 ? 40 : 50} height="5" rx="2"
          fill={i === 1 ? "#4F46E5" : i === 3 ? "#10B981" : "#1e2050"} opacity="0.9" />
      ))}
      <rect x="179" y="260" width="12" height="10" rx="2" fill="#1e2050" />
      <rect x="165" y="270" width="40" height="4" rx="2" fill="#1e2050" />
      <rect x="54" y="236" width="76" height="46" rx="5" fill="#0f1035" stroke="#1e2050" strokeWidth="1.5" />
      <rect x="58" y="240" width="68" height="38" rx="3" fill="#060818" />
      <rect x="58" y="240" width="68" height="38" rx="3" fill="rgba(79,70,229,0.1)" />
      {[0, 1, 2].map((i) => (
        <rect key={i} x="63" y={246 + i * 9} width={i === 1 ? 38 : 52} height="5" rx="2" fill="#4F46E5" opacity={0.5 + i * 0.1} />
      ))}
      <rect x="50" y="282" width="84" height="5" rx="2" fill="#1a1c4e" />
      <rect x="246" y="250" width="44" height="10" rx="2" fill="#4F46E5" />
      <rect x="250" y="240" width="40" height="10" rx="2" fill="#7C3AED" />
      <rect x="248" y="230" width="42" height="10" rx="2" fill="#6366F1" />
      <rect x="248" y="257" width="22" height="14" rx="3" fill="#1e2050" stroke="#2d3180" strokeWidth="1" />
      <path d="M270 262 Q278 261 278 268 Q278 274 270 273" fill="none" stroke="#2d3180" strokeWidth="1.5" />
      <path d="M254 255 Q255 250 253 246" fill="none" stroke="#94A3B8" strokeWidth="1" opacity="0.5" />
      <rect x="42" y="255" width="20" height="16" rx="2" fill="#1e2050" />
      <path d="M52 255 Q44 240 47 228 Q52 218 57 228 Q60 240 52 255" fill="#15803d" />
      <path d="M52 249 Q38 236 40 222" fill="none" stroke="#15803d" strokeWidth="3" strokeLinecap="round" />
      <path d="M52 245 Q66 234 63 221" fill="none" stroke="#15803d" strokeWidth="3" strokeLinecap="round" />
      <rect x="128" y="308" width="84" height="8" rx="4" fill="#16184a" />
      <rect x="144" y="316" width="52" height="46" rx="3" fill="#16184a" />
      <rect x="128" y="316" width="84" height="8" rx="2" fill="#1a1c4e" />
      <rect x="145" y="338" width="17" height="26" rx="4" fill="#1a237e" />
      <rect x="178" y="338" width="17" height="26" rx="4" fill="#1a237e" />
      <ellipse cx="153" cy="364" rx="14" ry="5" fill="#0f1035" />
      <ellipse cx="186" cy="364" rx="14" ry="5" fill="#0f1035" />
      <rect x="138" y="270" width="64" height="70" rx="10" fill="#1e3a8a" />
      <path d="M170 276 L159 292 L170 287 L181 292 Z" fill="#f1f5f9" />
      <path d="M170 287 L165 318 L170 316 L175 318 Z" fill="#4F46E5" />
      <rect x="108" y="276" width="32" height="14" rx="7" fill="#1e3a8a" />
      <rect x="200" y="276" width="32" height="14" rx="7" fill="#1e3a8a" />
      <ellipse cx="112" cy="284" rx="10" ry="8" fill="#c8a882" />
      <ellipse cx="228" cy="282" rx="10" ry="8" fill="#c8a882" />
      <rect x="159" y="258" width="22" height="16" rx="6" fill="#c8a882" />
      <ellipse cx="170" cy="238" rx="30" ry="32" fill="#c8a882" />
      <ellipse cx="170" cy="210" rx="30" ry="13" fill="#1a1a2e" />
      <ellipse cx="142" cy="224" rx="9" ry="17" fill="#1a1a2e" />
      <ellipse cx="198" cy="224" rx="9" ry="17" fill="#1a1a2e" />
      <rect x="149" y="236" width="18" height="11" rx="5" fill="none" stroke="#94A3B8" strokeWidth="1.5" />
      <rect x="173" y="236" width="18" height="11" rx="5" fill="none" stroke="#94A3B8" strokeWidth="1.5" />
      <line x1="167" y1="241" x2="173" y2="241" stroke="#94A3B8" strokeWidth="1.5" />
      <line x1="149" y1="241" x2="143" y2="239" stroke="#94A3B8" strokeWidth="1.5" />
      <line x1="191" y1="241" x2="197" y2="239" stroke="#94A3B8" strokeWidth="1.5" />
      <ellipse cx="158" cy="241" rx="4" ry="3.5" fill="#1a1a2e" />
      <ellipse cx="182" cy="241" rx="4" ry="3.5" fill="#1a1a2e" />
      <ellipse cx="159.5" cy="239.5" rx="1.5" ry="1.5" fill="#fff" opacity="0.8" />
      <ellipse cx="183.5" cy="239.5" rx="1.5" ry="1.5" fill="#fff" opacity="0.8" />
      <path d="M163 253 Q170 259 177 253" fill="none" stroke="#a07850" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function SignupScreen() {
  const navigate = useNavigate();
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
    if (form.password !== form.confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setError("");
    setIsSubmitting(true);
    try {
      const { access_token } = await authApi.register({
        email: form.email,
        password: form.password,
        full_name: form.fullName,
        employee_id: form.employeeId,
        department: form.department,
      });
      saveSession(access_token);
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create the account.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const BASE_INPUT: React.CSSProperties = {
    width: "100%",
    background: "#FFFFFF",
    border: "1px solid #E2E8F0",
    borderRadius: "8px",
    color: "#0F1035",
    fontSize: "14px",
    padding: "12px 14px 12px 40px",
    outline: "none",
    transition: "border-color 0.15s, box-shadow 0.15s",
  };

  const onFocus = (e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) => {
    e.target.style.borderColor = "#4F46E5";
    e.target.style.boxShadow = "0 0 0 3px rgba(79,70,229,0.15)";
  };
  const onBlur = (e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) => {
    e.target.style.borderColor = "#E2E8F0";
    e.target.style.boxShadow = "none";
  };

  const IconWrap = ({ icon: Icon }: { icon: React.ElementType }) => (
    <Icon
      className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none"
      style={{ color: "#94A3B8" }}
    />
  );

  return (
    <div className="flex h-screen overflow-hidden">

      {/* ── LEFT ── */}
      <div
        className="relative flex flex-col items-center justify-center overflow-hidden flex-shrink-0"
        style={{ width: "55%", background: "#0F1035" }}
      >
        <div
          className="absolute inset-0 pointer-events-none"
          style={{ background: "radial-gradient(ellipse 640px 520px at 50% 52%, rgba(79,70,229,0.2) 0%, transparent 70%)" }}
        />

        {/* Back arrow */}
        <button
          onClick={() => navigate("/")}
          className="absolute top-7 left-8 flex items-center gap-1.5 z-10 transition-opacity hover:opacity-70"
          style={{ color: "#94A3B8", fontSize: 13 }}
        >
          <ArrowLeft className="w-4 h-4" />
          Home
        </button>

        {/* Logo top-left — shifted right of back button */}
        <div className="absolute top-7 flex items-center gap-2.5 z-10" style={{ left: "50%", transform: "translateX(-50%)" }}>
          <HexLogo size={28} bg="#4F46E5" />
          <span className="font-semibold text-white" style={{ fontSize: 16 }}>Course Craft</span>
        </div>

        {/* Illustration */}
        <div className="relative z-10 w-72 mb-6">
          <ProfessorIllustration />
        </div>

        {/* Quote */}
        <div className="relative z-10 text-center px-10 max-w-xs">
          <p className="font-medium text-white leading-snug mb-2" style={{ fontSize: 16, fontStyle: "italic" }}>
            "Your AAP, generated in minutes — not days"
          </p>
          <p style={{ color: "#818CF8", fontSize: 13 }}>Join faculty at VIT Mumbai</p>
        </div>
      </div>

      {/* ── RIGHT ── */}
      <div
        className="flex flex-col flex-1 overflow-auto"
        style={{ background: "#F8FAFC" }}
      >
        {/* Top-right: login link */}
        <div className="flex justify-end px-8 pt-7">
          <p style={{ color: "#94A3B8", fontSize: 13 }}>
            Already have an account?{" "}
            <button
              onClick={() => navigate("/login")}
              className="font-medium hover:underline"
              style={{ color: "#4F46E5", fontSize: 13 }}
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
              <HexLogo size={36} bg="#4F46E5" />
            </div>

            <p className="text-center mt-5" style={{ color: "#94A3B8", fontSize: 14 }}>
              Get started today
            </p>
            <h1 className="text-center font-bold mb-7" style={{ color: "#0F1035", fontSize: 28, lineHeight: 1.2 }}>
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
                <option value="" disabled>Department</option>
                {DEPARTMENTS.map((d) => <option key={d} value={d}>{d}</option>)}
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
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 p-0.5 hover:opacity-70 transition-opacity"
                  style={{ color: "#94A3B8" }}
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
                  className="absolute right-3.5 top-1/2 -translate-y-1/2 p-0.5 hover:opacity-70 transition-opacity"
                  style={{ color: "#94A3B8" }}
                >
                  {showCpw ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                </button>
              </div>

              {/* Submit */}
              <button
                type="submit"
                disabled={isSubmitting}
                className="w-full text-white font-medium rounded-lg transition-colors"
                style={{
                  background: "#4F46E5",
                  height: 48,
                  fontSize: 15,
                  marginTop: 8,
                  borderRadius: 8,
                  boxShadow: "0 4px 20px rgba(79,70,229,0.28)",
                }}
                onMouseEnter={(e) => { (e.currentTarget as HTMLButtonElement).style.background = "#6366F1"; }}
                onMouseLeave={(e) => { (e.currentTarget as HTMLButtonElement).style.background = "#4F46E5"; }}
              >
                {isSubmitting ? "Creating account…" : "Create Account"}
              </button>
              {error && <p className="text-center" style={{ color: "#DC2626", fontSize: 13 }}>{error}</p>}
            </form>

            <p className="text-center mt-4" style={{ color: "#94A3B8", fontSize: 12 }}>
              By signing up you agree to our Terms of Service
            </p>
          </div>
        </div>

        <div className="pb-7" />
      </div>
    </div>
  );
}
