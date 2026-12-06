import { useEffect, useState, useRef } from "react";
import { useNavigate } from "react-router";
import {
  Lock, Eye, EyeOff, ChevronDown, Clock, Globe, Moon, Sun, Check, AlertCircle, CheckCircle2, AlertTriangle,
} from "lucide-react";
import { toast } from "sonner";
import { Toaster } from "../components/ui/sonner";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { authApi, generateApi, type SearchProviderStatus } from "../lib/api";
import {
  formatTimeRange,
  getDisplayName,
  getUserInitials,
  hasRealFullName,
  KNOWN_DEPARTMENTS,
  OFFICE_DAYS,
  parseTimeRange,
  TIME_SLOTS_30M,
  timeSlotToMinutes,
} from "../lib/userUtils";

// ─── Types ────────────────────────────────────────────────────────────────────
type Tab = "profile" | "preferences";

const DEPARTMENTS = KNOWN_DEPARTMENTS;
const PROGRAMS    = [
  "B.Tech in Information Technology",
  "B.Tech in Computer Engineering",
  "B.Tech in Electronics and Computer Science",
  "B.Tech in Electronics and Telecommunication",
  "B.Tech in Biomedical Engineering",
];
const DIVISIONS   = ["Division 1", "Division 2", "Division A", "Division B"];

// ─── Small helpers ────────────────────────────────────────────────────────────
function FieldLabel({ children, color }: { children: React.ReactNode; color: string }) {
  return (
    <label style={{ display: "block", fontSize: 11, fontWeight: 600, textTransform: "uppercase" as const, letterSpacing: "0.07em", color, marginBottom: 6 }}>
      {children}
    </label>
  );
}

// ─── Main component ───────────────────────────────────────────────────────────
export function SettingsScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const { user, refreshUser, logout } = useAuth();
  const fileRef  = useRef<HTMLInputElement>(null);
  const [avatar, setAvatar]   = useState<string | null>(null);
  const [tab, setTab]         = useState<Tab>("profile");
  const [pwOpen, setPwOpen]   = useState(false);
  const [showOld, setShowOld] = useState(false);
  const [showNew, setShowNew] = useState(false);
  const [showCnf, setShowCnf] = useState(false);
  const [pwErrors, setPwErrors] = useState<{ oldPw?: string; newPw?: string; confirmPw?: string; general?: string }>({});
  const [pwSubmitting, setPwSubmitting] = useState(false);
  const [showSuccessModal, setShowSuccessModal] = useState(false);
  const [searchProvider, setSearchProvider] = useState<SearchProviderStatus | null>(null);

  useEffect(() => {
    generateApi.searchStatus().then(setSearchProvider).catch(() => {});
  }, []);

  const [form, setForm] = useState({
    fullName:      getDisplayName(user),
    employeeId:    user?.employee_id ?? "INFT-FAC-2018-031",
    department:    user?.department ?? "Information Technology",
    program:       user?.program ?? "B.Tech in Information Technology",
    division:      user?.division ?? "Division A",
    university:    user?.university_name ?? "Vidyalankar Institute of Technology",
    email:         user?.email ?? "faculty@vit.edu",
    officeDay:     "Friday",
    officeFrom:    "04:00 PM",
    officeTo:      "05:00 PM",
    clusterMentor: "Prof. R. Mehta",
    oldPw: "", newPw: "", confirmPw: "",
  });

  useEffect(() => {
    if (!user) {
      return;
    }
    const parsedOh = parseTimeRange(user.office_hours || "");
    setForm((current) => ({
      ...current,
      fullName: hasRealFullName(user) ? String(user.full_name || "").trim() : getDisplayName(user),
      employeeId: user.employee_id ?? current.employeeId,
      department: user.department ?? current.department,
      program: user.program ?? current.program,
      division: user.division ?? current.division,
      university: user.university_name ?? current.university,
      officeDay: parsedOh.day ?? current.officeDay,
      officeFrom: parsedOh.from || current.officeFrom,
      officeTo: parsedOh.to || current.officeTo,
      email: user.email,
    }));
  }, [user]);

  const [notifs, setNotifs] = useState({
    generation: true,
    compliance: true,
    comments:   true,
    summary:    false,
  });

  const set = (k: keyof typeof form) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm((p) => ({ ...p, [k]: e.target.value }));

  const handleAvatarChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (f) setAvatar(URL.createObjectURL(f));
  };

  const handleUpdatePassword = async () => {
    const errs: { oldPw?: string; newPw?: string; confirmPw?: string; general?: string } = {};
    if (!form.oldPw) {
      errs.oldPw = "Current password is required";
    }
    if (!form.newPw) {
      errs.newPw = "New password is required";
    } else {
      if (form.newPw.length < 8) {
        errs.newPw = "Password must be at least 8 characters long";
      } else if (!/[A-Z]/.test(form.newPw)) {
        errs.newPw = "Password must contain at least one uppercase letter";
      } else if (!/[a-z]/.test(form.newPw)) {
        errs.newPw = "Password must contain at least one lowercase letter";
      } else if (!/\d/.test(form.newPw)) {
        errs.newPw = "Password must contain at least one number";
      } else if (!/[!@#$%^&*()_+\-=\[\]{};':"\\|,.<>\/?]/.test(form.newPw)) {
        errs.newPw = "Password must contain at least one special character";
      } else if (form.newPw === form.oldPw) {
        errs.newPw = "New password must be different from current password";
      }
    }

    if (!form.confirmPw) {
      errs.confirmPw = "Please confirm your new password";
    } else if (form.newPw && form.confirmPw !== form.newPw) {
      errs.confirmPw = "New password and confirm password do not match";
    }

    if (Object.keys(errs).length > 0) {
      setPwErrors(errs);
      return;
    }

    setPwErrors({});
    setPwSubmitting(true);
    try {
      await authApi.changePassword({
        current_password: form.oldPw,
        new_password: form.newPw,
        confirm_password: form.confirmPw,
      });
      setForm((p) => ({ ...p, oldPw: "", newPw: "", confirmPw: "" }));
      setShowSuccessModal(true);
    } catch (err: any) {
      const msg = err?.message || "Failed to update password";
      if (msg.toLowerCase().includes("current password")) {
        setPwErrors({ oldPw: "Current password is incorrect" });
      } else if (msg.toLowerCase().includes("too many failed")) {
        setPwErrors({ general: "Too many failed attempts. Please wait 15 minutes." });
        toast.error("Rate limit exceeded", { description: "Too many failed attempts. Please wait 15 minutes." });
      } else {
        setPwErrors({ general: msg });
        toast.error("Password update failed", { description: msg });
      }
    } finally {
      setPwSubmitting(false);
    }
  };

  const [saving, setSaving] = useState(false);

  const handleSave = async () => {
    if (!form.fullName.trim()) {
      toast.error("Full name is required");
      return;
    }
    if (timeSlotToMinutes(form.officeFrom) >= timeSlotToMinutes(form.officeTo)) {
      toast.error('Office Hours: "From" time must be earlier than "To" time.');
      return;
    }
    const formattedOfficeHours = `${form.officeDay ? `${form.officeDay} ` : ""}${formatTimeRange(
      form.officeFrom,
      form.officeTo
    )}`;
    setSaving(true);
    try {
      await authApi.updateProfile({
        full_name: form.fullName.trim(),
        employee_id: form.employeeId,
        department: form.department,
        program: form.program,
        division: form.division,
        university_name: form.university,
        office_hours: formattedOfficeHours,
      });
      await refreshUser();
      toast.success("Settings saved", { description: "Your profile has been updated successfully." });
    } catch (err: any) {
      toast.error("Save failed", { description: err?.message || "Could not update profile" });
    } finally {
      setSaving(false);
    }
  };

  // ── Shared input style ──────────────────────────────────────────────────────
  const INPUT: React.CSSProperties = {
    width: "100%", background: T.inputBg, border: `1px solid ${T.inputBorder}`,
    borderRadius: 10, color: T.inputColor, fontSize: 14, padding: "10px 14px",
    outline: "none", transition: "border-color 0.15s, box-shadow 0.15s",
    colorScheme: T.isDark ? "dark" : "light",
  };
  const INPUT_RO: React.CSSProperties = {
    ...INPUT, background: T.surfaceSunken, color: T.textSecondary, cursor: "not-allowed",
  };
  const onFocus = (e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) => {
    e.target.style.borderColor = T.accent;
    e.target.style.boxShadow   = `0 0 0 3px ${T.accent}33`;
  };
  const onBlur = (e: React.FocusEvent<HTMLInputElement | HTMLSelectElement>) => {
    e.target.style.borderColor = T.inputBorder;
    e.target.style.boxShadow   = "none";
  };

  // ── Card style ──────────────────────────────────────────────────────────────
  const CARD: React.CSSProperties = {
    background: T.cardBg, border: `1px solid ${T.cardBorder}`,
    borderRadius: 16, boxShadow: T.cardShadow, padding: 32,
    transition: "background 200ms, border-color 200ms",
  };

  // ── Toggle switch ───────────────────────────────────────────────────────────
  const Toggle = ({ on, onChange }: { on: boolean; onChange: () => void }) => (
    <button
      onClick={onChange}
      className="relative flex-shrink-0 transition-colors"
      style={{
        width: 44, height: 24, borderRadius: 12,
        background: on ? T.accent : T.surfaceSunken,
        border: `1px solid ${T.border}`,
      }}
    >
      <span
        className="absolute top-1 transition-all"
        style={{ width: 14, height: 14, borderRadius: 7, background: on ? T.textOnAccent : T.textMuted, left: on ? 24 : 4 }}
      />
    </button>
  );

  // ── Theme preview thumbnails ────────────────────────────────────────────────
  const DarkPreview = () => (
    <div className="w-full rounded-lg overflow-hidden flex" style={{ height: 100, background: "#080920" }} /* color-ok: theme preview swatch */>
      <div className="flex-shrink-0 flex flex-col" style={{ width: 40, background: "#0C0D24", borderRight: "1px solid #1E2050" }} /* color-ok: theme preview swatch */>
        {[0,1,2,3].map((i) => (
          <div key={i} className="mx-1.5 my-1 rounded" style={{ height: 6, background: i === 1 ? "#4F46E5" : "#1E2050" }} /* color-ok: theme preview swatch */ />
        ))}
      </div>
      <div className="flex-1 p-2 flex flex-col gap-1">
        <div className="rounded" style={{ height: 18, background: "#10122A", border: "1px solid #1E2050" }} /* color-ok: theme preview swatch */ />
        <div className="rounded" style={{ height: 18, background: "#10122A", border: "1px solid #1E2050" }} /* color-ok: theme preview swatch */ />
        <div className="flex gap-1 mt-1">
          <div className="flex-1 rounded" style={{ height: 14, background: "#4F46E5", opacity: 0.7 }} /* color-ok: theme preview swatch */ />
          <div className="flex-1 rounded" style={{ height: 14, background: "#1E2050" }} /* color-ok: theme preview swatch */ />
        </div>
      </div>
    </div>
  );

  const LightPreview = () => (
    <div className="w-full rounded-lg overflow-hidden flex" style={{ height: 100, background: "#F1F5F9" }} /* color-ok: theme preview swatch */>
      <div className="flex-shrink-0 flex flex-col" style={{ width: 40, background: "#FFFFFF", borderRight: "1px solid #E2E8F0" }} /* color-ok: theme preview swatch */>
        {[0,1,2,3].map((i) => (
          <div key={i} className="mx-1.5 my-1 rounded" style={{ height: 6, background: i === 1 ? "#4F46E5" : "#E2E8F0" }} /* color-ok: theme preview swatch */ />
        ))}
      </div>
      <div className="flex-1 p-2 flex flex-col gap-1">
        <div className="rounded" style={{ height: 18, background: "#FFFFFF", border: "1px solid #E2E8F0" }} /* color-ok: theme preview swatch */ />
        <div className="rounded" style={{ height: 18, background: "#FFFFFF", border: "1px solid #E2E8F0" }} /* color-ok: theme preview swatch */ />
        <div className="flex gap-1 mt-1">
          <div className="flex-1 rounded" style={{ height: 14, background: "#4F46E5", opacity: 0.7 }} /* color-ok: theme preview swatch */ />
          <div className="flex-1 rounded" style={{ height: 14, background: "#E2E8F0" }} /* color-ok: theme preview swatch */ />
        </div>
      </div>
    </div>
  );

  const ThemeCard = ({
    mode, selected, preview: Preview, icon: Icon, iconColor, label, desc,
  }: {
    mode: "dark" | "light"; selected: boolean;
    preview: React.FC; icon: typeof Moon; iconColor: string; label: string; desc: string;
  }) => (
    <button
      onClick={() => { if (selected) return; T.toggleTheme(); }}
      className="relative flex flex-col rounded-xl overflow-hidden transition-all"
      style={{
        width: "48%",
        border: selected ? `2px solid ${T.accent}` : `1px solid ${T.cardBorder}`,
        background: T.surfaceSunken,
        boxShadow: selected ? `0 0 0 3px ${T.accent}33` : "none",
        padding: 0,
        textAlign: "left",
      }}
    >
      {/* Checkmark badge */}
      {selected && (
        <div
          className="absolute top-2 right-2 w-6 h-6 rounded-full flex items-center justify-center z-10"
          style={{ background: T.accent }}
        >
          <Check className="w-3.5 h-3.5" style={{ color: T.textOnAccent }} />
        </div>
      )}
      {/* Preview */}
      <div className="p-2">
        <Preview />
      </div>
      {/* Info */}
      <div className="px-3 pb-3 flex items-center gap-2">
        <Icon className="w-4 h-4 flex-shrink-0" style={{ color: iconColor }} />
        <div>
          <p className="text-sm font-medium" style={{ color: T.textPrimary }}>{label}</p>
          <p className="text-xs" style={{ color: T.textMuted }}>{desc}</p>
        </div>
      </div>
    </button>
  );

  // ─── RENDER ─────────────────────────────────────────────────────────────────
  return (
    <>
      <Toaster />
      <div
        className="h-full overflow-y-auto"
        style={{ background: T.pageBg, padding: "32px", transition: "background 200ms" }}
      >
        <div className="max-w-3xl mx-auto">

          {/* Page heading */}
          <div className="mb-6">
            <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>Settings</h1>
            <p className="text-sm mt-1" style={{ color: T.textSecondary }}>Manage your faculty profile and preferences</p>
          </div>

          {/* Tab navigation */}
          <div
            className="flex gap-1 p-1 rounded-xl mb-6 w-fit border"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
          >
            {(["profile", "preferences"] as Tab[]).map((t) => (
              <button
                key={t}
                onClick={() => setTab(t)}
                className="px-5 py-2 rounded-lg text-sm font-medium transition-all capitalize"
                style={{
                  background: tab === t ? T.accent : "transparent",
                  color:      tab === t ? T.textOnAccent : T.textSecondary,
                }}
              >
                {t}
              </button>
            ))}
          </div>

          {/* ── PROFILE TAB ──────────────────────────────────────────────────── */}
          {tab === "profile" && (
            <div style={CARD}>

              {/* Avatar */}
              <div className="flex flex-col items-center mb-8">
                <div className="relative mb-3">
                  {avatar
                    ? <img src={avatar} className="rounded-full object-cover" style={{ width: 72, height: 72 }} alt="Profile" />
                    : (
                      <div className="rounded-full flex items-center justify-center font-bold" style={{ width: 72, height: 72, background: T.accent, color: T.textOnAccent, fontSize: 22 }}>
                        {getUserInitials({ full_name: form.fullName, email: form.email })}
                      </div>
                    )
                  }
                  <button
                    onClick={() => fileRef.current?.click()}
                    className="absolute -bottom-1 -right-1 rounded-full flex items-center justify-center border-2 transition-all hover:scale-110"
                    style={{ width: 22, height: 22, background: T.accent, borderColor: T.cardBg }}
                  >
                    <svg viewBox="0 0 24 24" className="w-2.5 h-2.5" style={{ fill: T.textOnAccent }}><circle cx="12" cy="12" r="3.5"/><path d="M9 2L7.17 4H4c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V6c0-1.1-.9-2-2-2h-3.17L15 2H9zm3 15c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5z"/></svg>
                  </button>
                  <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={handleAvatarChange} />
                </div>
                <p className="font-semibold" style={{ color: T.textPrimary, fontSize: 18 }}>{form.fullName}</p>
                <button onClick={() => fileRef.current?.click()} className="mt-1 hover:underline font-medium" style={{ color: T.textAccent, fontSize: 12 }}>
                  Change Photo
                </button>
              </div>

              {/* 2-col form */}
              <div className="grid grid-cols-2 gap-5" style={{ marginTop: 28 }}>
                {/* LEFT */}
                <div className="flex flex-col gap-4">
                  {[
                    { label: "Full Name",   key: "fullName"   as const, type: "text" },
                    { label: "Employee ID", key: "employeeId" as const, type: "text" },
                  ].map(({ label, key, type }) => (
                    <div key={key}>
                      <FieldLabel color={T.textMuted}>{label}</FieldLabel>
                      <input value={form[key]} onChange={set(key)} type={type} style={INPUT} onFocus={onFocus} onBlur={onBlur} />
                    </div>
                  ))}
                  <div>
                    <FieldLabel color={T.textMuted}>Department</FieldLabel>
                    <select value={form.department} onChange={set("department")} style={{ ...INPUT, appearance: "none" as const }} onFocus={onFocus} onBlur={onBlur}>
                      {(form.department && !DEPARTMENTS.includes(form.department) ? [form.department, ...DEPARTMENTS] : DEPARTMENTS).map((d) => (
                        <option key={d} value={d} style={{ backgroundColor: T.surface, color: T.text }}>{d}</option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <FieldLabel color={T.textMuted}>Program</FieldLabel>
                    <select value={form.program} onChange={set("program")} style={{ ...INPUT, appearance: "none" as const }} onFocus={onFocus} onBlur={onBlur}>
                      {PROGRAMS.map((p) => <option key={p} style={{ backgroundColor: T.surface, color: T.text }}>{p}</option>)}
                    </select>
                  </div>
                  <div>
                    <FieldLabel color={T.textMuted}>Division</FieldLabel>
                    <select value={form.division} onChange={set("division")} style={{ ...INPUT, appearance: "none" as const }} onFocus={onFocus} onBlur={onBlur}>
                      {DIVISIONS.map((d) => <option key={d} style={{ backgroundColor: T.surface, color: T.text }}>{d}</option>)}
                    </select>
                  </div>
                </div>

                {/* RIGHT */}
                <div className="flex flex-col gap-4">
                  <div>
                    <FieldLabel color={T.textMuted}>University Name</FieldLabel>
                    <input value={form.university} onChange={set("university")} style={INPUT} onFocus={onFocus} onBlur={onBlur} />
                  </div>
                  <div>
                    <FieldLabel color={T.textMuted}>Email</FieldLabel>
                    <div className="relative">
                      <input value={form.email} readOnly style={{ ...INPUT_RO, paddingRight: "2.5rem" }} />
                      <Lock className="absolute right-3 top-1/2 -translate-y-1/2 w-4 h-4" style={{ color: T.textMuted }} />
                    </div>
                  </div>
                  <div>
                    <FieldLabel color={T.textMuted}>Office Hours</FieldLabel>
                    <div className="grid grid-cols-3 gap-2">
                      <select
                        value={form.officeDay}
                        onChange={set("officeDay")}
                        style={{ ...INPUT, padding: "10px 8px", appearance: "none" as const }}
                        onFocus={onFocus}
                        onBlur={onBlur}
                        aria-label="Office Day"
                      >
                        {OFFICE_DAYS.map((d) => (
                          <option key={d} value={d} style={{ backgroundColor: T.surface, color: T.text }}>{d}</option>
                        ))}
                      </select>
                      <select
                        value={form.officeFrom}
                        onChange={(e) => setForm((p) => ({ ...p, officeFrom: e.target.value }))}
                        style={{ ...INPUT, padding: "10px 8px", appearance: "none" as const }}
                        onFocus={onFocus}
                        onBlur={onBlur}
                        aria-label="Office From"
                      >
                        {TIME_SLOTS_30M.map((slot) => (
                          <option key={slot} value={slot} style={{ backgroundColor: T.surface, color: T.text }}>{slot}</option>
                        ))}
                      </select>
                      <select
                        value={form.officeTo}
                        onChange={(e) => setForm((p) => ({ ...p, officeTo: e.target.value }))}
                        style={{ ...INPUT, padding: "10px 8px", appearance: "none" as const }}
                        onFocus={onFocus}
                        onBlur={onBlur}
                        aria-label="Office To"
                      >
                        {TIME_SLOTS_30M.map((slot) => (
                          <option key={slot} value={slot} style={{ backgroundColor: T.surface, color: T.text }}>{slot}</option>
                        ))}
                      </select>
                    </div>
                  </div>
                  <div>
                    <FieldLabel color={T.textMuted}>Cluster Mentor Name</FieldLabel>
                    <input value={form.clusterMentor} onChange={set("clusterMentor")} style={INPUT} onFocus={onFocus} onBlur={onBlur} />
                  </div>
                </div>
              </div>

              {/* Change Password */}
              <div className="mt-8 pt-6" style={{ borderTop: `1px solid ${T.divider}` }}>
                <button
                  onClick={() => setPwOpen((v) => !v)}
                  className="flex items-center justify-between w-full"
                >
                  <span className="font-medium" style={{ color: T.textPrimary, fontSize: 15 }}>Change Password</span>
                  <ChevronDown className="w-4 h-4 transition-transform" style={{ color: T.textMuted, transform: pwOpen ? "rotate(180deg)" : "none" }} />
                </button>

                {pwOpen && (
                  <div className="mt-5 flex flex-col gap-4">
                    {pwErrors.general && (
                      <div className="flex items-center gap-2 p-3 rounded-xl text-xs border" style={{ background: T.status.failed.bg, color: T.status.failed.text, borderColor: T.status.failed.border }}>
                        <AlertCircle className="w-4 h-4 flex-shrink-0" />
                        <span>{pwErrors.general}</span>
                      </div>
                    )}
                    {[
                      { label: "Current Password", key: "oldPw" as const, show: showOld, toggle: () => setShowOld((v) => !v) },
                      { label: "New Password",      key: "newPw" as const, show: showNew, toggle: () => setShowNew((v) => !v) },
                      { label: "Confirm Password",  key: "confirmPw" as const, show: showCnf, toggle: () => setShowCnf((v) => !v) },
                    ].map(({ label, key, show, toggle }) => (
                      <div key={key}>
                        <FieldLabel color={T.textMuted}>{label}</FieldLabel>
                        <div className="relative">
                          <input
                            type={show ? "text" : "password"}
                            value={form[key]}
                            onChange={(e) => {
                              setForm((p) => ({ ...p, [key]: e.target.value }));
                              if (pwErrors[key]) setPwErrors((p) => ({ ...p, [key]: undefined }));
                            }}
                            placeholder="••••••••"
                            style={{
                              ...INPUT,
                              paddingRight: "2.5rem",
                              borderColor: pwErrors[key] ? T.status.failed.border : undefined,
                            }}
                            onFocus={onFocus}
                            onBlur={onBlur}
                          />
                          <button type="button" onClick={toggle} className="absolute right-3 top-1/2 -translate-y-1/2 transition-opacity hover:opacity-80" style={{ color: T.textMuted }} /* color-ok: hover opacity */>
                            {show ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                          </button>
                        </div>
                        {pwErrors[key] && (
                          <p className="text-xs mt-1 flex items-center gap-1" style={{ color: T.status.failed.text }}>
                            <span>{pwErrors[key]}</span>
                          </p>
                        )}
                      </div>
                    ))}
                    <button
                      type="button"
                      disabled={pwSubmitting}
                      onClick={handleUpdatePassword}
                      className="px-5 py-2.5 rounded-xl text-sm font-semibold border transition-all w-fit flex items-center gap-2 disabled:opacity-50" /* color-ok: disabled opacity */
                      style={{ borderColor: T.textAccent, color: T.textAccent, background: T.surfaceSunken }}
                    >
                      {pwSubmitting ? (
                        <>
                          <span className="w-3.5 h-3.5 border-2 border-t-transparent rounded-full animate-spin" style={{ borderColor: T.accent, borderTopColor: "transparent" }} />
                          <span>Updating Password...</span>
                        </>
                      ) : (
                        <span>Update Password</span>
                      )}
                    </button>
                  </div>
                )}
              </div>

              {/* Save Changes */}
              <div className="mt-7">
                <button
                  onClick={handleSave}
                  disabled={saving}
                  className="w-full flex items-center justify-center font-medium rounded-xl transition-all disabled:opacity-50" /* color-ok: disabled opacity */
                  style={{ height: 48, background: T.accent, color: T.textOnAccent, fontSize: 15, boxShadow: `0 4px 20px ${T.accent}40` }}
                >
                  {saving ? "Saving Changes..." : "Save Changes"}
                </button>
                <p className="text-center mt-3" style={{ color: T.textMuted, fontSize: 12 }}>
                  Last saved: 23 Jan 2026 at 2:34 PM
                </p>
              </div>
            </div>
          )}

          {/* ── PREFERENCES TAB ──────────────────────────────────────────────── */}
          {tab === "preferences" && (
            <div style={CARD}>

              {/* APPEARANCE */}
              <h2 className="font-medium mb-5" style={{ color: T.textPrimary, fontSize: 16 }}>Appearance</h2>

              {/* RESEARCH SEARCH SERVICE STATUS */}
              {searchProvider && (
                <div
                  className="mb-6 p-4 rounded-xl border flex items-start gap-3"
                  style={{
                    background:
                      searchProvider.status === "ok"
                        ? T.status.success.bg
                        : T.status.warning.bg,
                    borderColor:
                      searchProvider.status === "ok"
                        ? T.status.success.border
                        : T.status.warning.border,
                  }}
                >
                  {searchProvider.status === "ok" ? (
                    <CheckCircle2 className="w-5 h-5 shrink-0 mt-0.5" style={{ color: T.status.success.text }} />
                  ) : (
                    <AlertTriangle className="w-5 h-5 shrink-0 mt-0.5" style={{ color: T.status.warning.text }} />
                  )}
                  <div className="min-w-0">
                    <p
                      className="text-sm font-semibold"
                      style={{
                        color:
                          searchProvider.status === "ok"
                            ? T.status.success.text
                            : T.status.warning.text,
                      }}
                    >
                      Research Web Search (Tavily .env):{" "}
                      {searchProvider.status === "ok"
                        ? "Active"
                        : searchProvider.status === "exhausted"
                        ? "Quota Exhausted — Using Free Fallbacks"
                        : searchProvider.status === "missing"
                        ? "Not Configured in .env — Using Free Fallbacks"
                        : "Unavailable — Using Free Fallbacks"}
                    </p>
                    <p className="text-xs mt-1" style={{ color: T.textSecondary }}>
                      {searchProvider.message}
                    </p>
                  </div>
                </div>
              )}

              {/* Theme cards */}
              <div className="flex gap-4 mb-8">
                <ThemeCard
                  mode="dark"
                  selected={T.isDark}
                  preview={DarkPreview}
                  icon={Moon}
                  iconColor={T.accent}
                  label="Dark Mode"
                  desc="Deep navy with indigo accents"
                />
                <ThemeCard
                  mode="light"
                  selected={!T.isDark}
                  preview={LightPreview}
                  icon={Sun}
                  iconColor={T.status.warning.text}
                  label="Light Mode"
                  desc="Clean white with indigo accents"
                />
              </div>

              {/* NOTIFICATIONS */}
              <div className="pt-6 mb-6" style={{ borderTop: `1px solid ${T.divider}` }}>
                <h2 className="font-medium mb-4" style={{ color: T.textPrimary, fontSize: 16 }}>Notifications</h2>
                <div className="flex flex-col divide-y" style={{ borderColor: T.divider }}>
                  {[
                    { key: "generation" as const, label: "AAP Generation Complete",  sub: "Notify when all 17 agents finish"          },
                    { key: "compliance" as const, label: "NBA Compliance Alert",      sub: "Alert if compliance check finds issues"    },
                    { key: "comments"   as const, label: "HOD Comment Received",      sub: "Notify when mentor leaves feedback"        },
                    { key: "summary"    as const, label: "Weekly Summary",            sub: "Weekly AAP generation summary email"       },
                  ].map(({ key, label, sub }) => (
                    <div key={key} className="flex items-center justify-between py-3.5" style={{ minHeight: 48 }}>
                      <div>
                        <p className="text-sm font-medium" style={{ color: T.textPrimary }}>{label}</p>
                        <p className="text-xs" style={{ color: T.textMuted }}>{sub}</p>
                      </div>
                      <Toggle on={notifs[key]} onChange={() => setNotifs((p) => ({ ...p, [key]: !p[key] }))} />
                    </div>
                  ))}
                </div>
              </div>

              {/* LANGUAGE */}
              <div className="pt-6" style={{ borderTop: `1px solid ${T.divider}` }}>
                <h2 className="font-medium mb-4" style={{ color: T.textPrimary, fontSize: 16 }}>Language and Region</h2>
                <div className="relative">
                  <Globe className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 pointer-events-none" style={{ color: T.textMuted }} />
                  <select
                    defaultValue="English"
                    style={{ ...INPUT, paddingLeft: 40, appearance: "none" as const }}
                    onFocus={onFocus}
                    onBlur={onBlur}
                  >
                    <option>English</option>
                    <option>Hindi</option>
                    <option>Marathi</option>
                  </select>
                </div>
              </div>

              {/* Save Preferences */}
              <div className="mt-8">
                <button
                  onClick={() => toast.success("Preferences saved")}
                  className="w-full flex items-center justify-center font-medium rounded-xl transition-all"
                  style={{ height: 48, background: T.accent, color: T.textOnAccent, fontSize: 15, boxShadow: `0 4px 20px ${T.accent}40` }}
                >
                  Save Preferences
                </button>
              </div>
            </div>
          )}

        </div>
      </div>

      {/* Password Changed Success Modal */}
      {showSuccessModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center backdrop-blur-sm p-4 animate-in fade-in duration-200" style={{ background: "rgba(0,0,0,0.6)" }} /* color-ok: modal backdrop */>
          <div
            className="w-full max-w-md rounded-2xl p-6 shadow-2xl flex flex-col items-center text-center animate-in zoom-in-95 duration-200"
            style={{ background: T.cardBg, border: `1px solid ${T.cardBorder}` }}
          >
            <div className="w-14 h-14 rounded-full flex items-center justify-center mb-4 border" style={{ background: T.status.success.bg, borderColor: T.status.success.border }}>
              <CheckCircle2 className="w-8 h-8" style={{ color: T.status.success.text }} />
            </div>
            <h3 className="text-lg font-semibold mb-2" style={{ color: T.textPrimary }}>
              Password Changed Successfully
            </h3>
            <p className="text-sm mb-6" style={{ color: T.textSecondary, lineHeight: 1.6 }}>
              Password changed successfully. Please log in again with your new password.
            </p>
            <button
              onClick={() => {
                logout();
                navigate("/login");
              }}
              className="w-full py-3 rounded-xl font-medium transition-opacity hover:opacity-90 cursor-pointer" /* color-ok: hover opacity */
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              OK
            </button>
          </div>
        </div>
      )}
    </>
  );
}
