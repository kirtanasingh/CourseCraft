import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { UserCheck, X } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "../context/AuthContext";
import { useTheme } from "../context/ThemeContext";
import { authApi } from "../lib/api";
import {
  formatEmailPrefixName,
  hasRealFullName,
  KNOWN_DEPARTMENTS,
  needsProfileCompletion,
} from "../lib/userUtils";

const DISMISS_KEY_PREFIX = "coursecraft_profile_prompt_dismissed_v1_";

export function ProfilePromptModal({
  openOverride,
  onCloseOverride,
}: {
  openOverride?: boolean;
  onCloseOverride?: () => void;
}) {
  const { user, refreshUser } = useAuth();
  const T = useTheme();

  const [fullName, setFullName] = useState("");
  const [department, setDepartment] = useState("");
  const [saving, setSaving] = useState(false);
  const [dismissed, setDismissed] = useState(true);

  useEffect(() => {
    if (!user) {
      setDismissed(true);
      return;
    }
    const suggested = hasRealFullName(user)
      ? String(user.full_name || "").trim()
      : formatEmailPrefixName(user.email);
    setFullName(suggested);
    setDepartment(String(user.department || "").trim());

    const key = `${DISMISS_KEY_PREFIX}${user.id}`;
    const alreadyDismissed = window.localStorage.getItem(key) === "1";
    setDismissed(alreadyDismissed || !needsProfileCompletion(user));
  }, [user]);

  const isVisible = Boolean(openOverride || (user && !dismissed && needsProfileCompletion(user)));
  if (!isVisible || !user) return null;

  const deptOptions = department && !KNOWN_DEPARTMENTS.includes(department)
    ? [department, ...KNOWN_DEPARTMENTS]
    : KNOWN_DEPARTMENTS;

  const handleClose = () => {
    if (!openOverride) {
      window.localStorage.setItem(`${DISMISS_KEY_PREFIX}${user.id}`, "1");
      setDismissed(true);
    }
    onCloseOverride?.();
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanName = fullName.trim();
    const cleanDept = department.trim();
    if (!cleanName) {
      toast.error("Please enter your full name.");
      return;
    }
    setSaving(true);
    try {
      await authApi.updateProfile({
        full_name: cleanName,
        department: cleanDept || undefined,
      });
      await refreshUser();
      window.localStorage.setItem(`${DISMISS_KEY_PREFIX}${user.id}`, "1");
      setDismissed(true);
      toast.success("Profile updated");
      onCloseOverride?.();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to update profile");
    } finally {
      setSaving(false);
    }
  };

  const modalBody = (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 cc-fade-in"
      style={{ background: "rgba(15, 23, 42, 0.55)" }}
    >
      <div
        className="w-full max-w-md rounded-2xl border p-6 shadow-xl space-y-4 cc-scale-in"
        style={{ background: T.surface, borderColor: T.border }}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div
              className="w-9 h-9 rounded-xl flex items-center justify-center"
              style={{ background: T.surfaceSunken, color: T.accent }}
            >
              <UserCheck className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-base font-bold" style={{ color: T.textPrimary }}>
                {openOverride ? "Edit Profile" : "Complete your profile"}
              </h2>
              <p className="text-xs" style={{ color: T.textSecondary }}>
                {openOverride
                  ? "Update your display name and department across AAP & reviews."
                  : "Confirm your full name and department so your courses and reviews display accurately."}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleClose}
            className="p-1 rounded-lg hover:opacity-75"
            style={{ color: T.textMuted }}
            aria-label="Close"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSave} className="space-y-3.5">
          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: T.textSecondary }}>
              Full Name <span style={{ color: T.status.danger.text }}>*</span>
            </label>
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="e.g. Dr. Meenakshi Rao"
              className="w-full px-3 py-2 rounded-lg border text-sm"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            />
          </div>

          <div>
            <label className="block text-xs font-medium mb-1" style={{ color: T.textSecondary }}>
              Department
            </label>
            <select
              value={department}
              onChange={(e) => setDepartment(e.target.value)}
              className="w-full px-3 py-2 rounded-lg border text-sm"
              style={{ background: T.inputBg, borderColor: T.inputBorder, color: T.inputColor }}
            >
              <option value="">Select department...</option>
              {deptOptions.map((dept) => (
                <option key={dept} value={dept}>
                  {dept}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={handleClose}
              className="px-3.5 py-2 rounded-lg border text-xs font-medium"
              style={{ borderColor: T.border, color: T.textSecondary, background: T.surfaceSunken }}
            >
              {openOverride ? "Cancel" : "Skip for now"}
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg text-xs font-semibold disabled:opacity-50"
              style={{ background: T.accent, color: T.textOnAccent }}
            >
              {saving ? "Saving..." : "Save Profile"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );

  return typeof document !== "undefined" ? createPortal(modalBody, document.body) : modalBody;
}
