export interface BasicUser {
  id?: string;
  email?: string | null;
  full_name?: string | null;
  department?: string | null;
  program?: string | null;
}

export const KNOWN_DEPARTMENTS: string[] = [
  "Information Technology",
  "Computer Engineering",
  "Electronics & Telecommunication",
  "Electronics & Computer Science",
  "Biomedical Engineering",
  "Data Science",
  "Artificial Intelligence & Machine Learning",
  "Cyber Security",
  "First Year Engineering",
];

export const OFFICE_DIVISIONS: string[] = ["A", "B", "C", "D", "E", "F"];

export const OFFICE_DAYS: string[] = [
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

function buildHalfHourSlots(): string[] {
  const slots: string[] = [];
  for (let h = 8; h <= 20; h++) {
    for (const m of [0, 30]) {
      if (h === 20 && m > 0) continue;
      const period = h >= 12 ? "PM" : "AM";
      const h12 = h % 12 === 0 ? 12 : h % 12;
      const hStr = String(h12).padStart(2, "0");
      const mStr = String(m).padStart(2, "0");
      slots.push(`${hStr}:${mStr} ${period}`);
    }
  }
  return slots;
}

export const TIME_SLOTS_30M: string[] = buildHalfHourSlots();

export function timeSlotToMinutes(slot: string): number {
  const m = String(slot || "").trim().match(/^(\d{1,2}):(\d{2})\s*(AM|PM)?$/i);
  if (!m) return -1;
  let hh = parseInt(m[1], 10);
  const mm = parseInt(m[2], 10);
  const mer = (m[3] || "").toUpperCase();
  if (mer === "PM" && hh < 12) hh += 12;
  if (mer === "AM" && hh === 12) hh = 0;
  return hh * 60 + mm;
}

export function normalizeSlotLabel(raw: string): string {
  const mins = timeSlotToMinutes(raw);
  if (mins < 0) return "";
  const hh24 = Math.floor(mins / 60);
  const mm = mins % 60;
  const period = hh24 >= 12 ? "PM" : "AM";
  const h12 = hh24 % 12 === 0 ? 12 : hh24 % 12;
  // Format with padded 2-digit hour in TIME_SLOTS_30M keys for pickers
  const padded = `${String(h12).padStart(2, "0")}:${String(mm).padStart(2, "0")} ${period}`;
  if (TIME_SLOTS_30M.includes(padded)) return padded;
  // Snap to nearest 30-min option if legacy had odd minutes
  const snapped = Math.round(mins / 30) * 30;
  const sh = Math.min(20, Math.max(8, Math.floor(snapped / 60)));
  const sm = sh === 20 ? 0 : snapped % 60;
  const sp = sh >= 12 ? "PM" : "AM";
  const sh12 = sh % 12 === 0 ? 12 : sh % 12;
  return `${String(sh12).padStart(2, "0")}:${String(sm).padStart(2, "0")} ${sp}`;
}

export function formatOfficeTimeLabel(slot: string): string {
  // Renders "04:00 PM" -> "4:00 PM" to match "Friday 4:00 PM - 5:00 PM"
  return String(slot || "").trim().replace(/^0(\d:)/, "$1");
}

export function formatTimeRange(from: string, to: string): string {
  const f = formatOfficeTimeLabel(from);
  const t = formatOfficeTimeLabel(to);
  if (!f && !t) return "";
  if (f && t) return `${f} - ${t}`;
  return f || t;
}

export function parseTimeRange(raw: string): { day?: string; from: string; to: string } {
  const txt = String(raw || "").trim();
  let detectedDay: string | undefined;
  for (const d of OFFICE_DAYS) {
    if (txt.toLowerCase().startsWith(d.toLowerCase())) {
      detectedDay = d;
      break;
    }
  }
  const timeMatches = txt.match(/\d{1,2}:\d{2}\s*(?:AM|PM)?/gi) ?? [];
  if (timeMatches.length >= 2) {
    return {
      day: detectedDay,
      from: normalizeSlotLabel(timeMatches[0]) || "04:00 PM",
      to: normalizeSlotLabel(timeMatches[1]) || "05:00 PM",
    };
  }
  if (timeMatches.length === 1) {
    const f = normalizeSlotLabel(timeMatches[0]) || "04:00 PM";
    const idx = TIME_SLOTS_30M.indexOf(f);
    const t = idx >= 0 && idx + 2 < TIME_SLOTS_30M.length ? TIME_SLOTS_30M[idx + 2] : "05:00 PM";
    return { day: detectedDay, from: f, to: t };
  }
  return { day: detectedDay, from: "04:00 PM", to: "05:00 PM" };
}

export function formatEmailPrefixName(email?: string | null): string {
  const raw = String(email || "").trim();
  const local = raw.includes("@") ? raw.split("@")[0] : raw;
  const words = local.split(/[._-]+/).filter(Boolean);
  if (words.length === 0) return "";
  return words.map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
}

export function hasRealFullName(user?: BasicUser | null): boolean {
  const fn = String(user?.full_name || "").trim();
  if (!fn) return false;
  return !["faculty member", "user", "course faculty"].includes(fn.toLowerCase());
}

export function getDisplayName(user?: BasicUser | null): string {
  if (hasRealFullName(user)) {
    return String(user?.full_name || "").trim();
  }
  const fromEmail = formatEmailPrefixName(user?.email);
  return fromEmail || "Faculty";
}

export function getUserInitials(user?: BasicUser | null): string {
  const name = getDisplayName(user);
  const parts = name
    .replace(/\b(dr|prof|mr|ms|mrs)\.?\b/gi, "")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (parts.length >= 2) {
    return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
  }
  return name.slice(0, 2).toUpperCase() || "CC";
}

export function needsProfileCompletion(user?: BasicUser | null): boolean {
  if (!user) return false;
  return !hasRealFullName(user) || !String(user.department || "").trim();
}

export type CanonicalBloom = "remember" | "understand" | "apply" | "analyze" | "evaluate" | "create";

export const CANONICAL_BLOOM_ORDER: CanonicalBloom[] = [
  "remember",
  "understand",
  "apply",
  "analyze",
  "evaluate",
  "create",
];

const BLOOM_SYNONYMS: Array<[RegExp, CanonicalBloom]> = [
  [/\b(l1|remembering|remember|recall|knowledge|define)\b/i, "remember"],
  [/\b(l2|understanding|understand|comprehend|comprehension|explain)\b/i, "understand"],
  [/\b(l3|applying|apply|application|use|implement)\b/i, "apply"],
  [/\b(l4|analysing|analyzing|analyse|analyze|analysis)\b/i, "analyze"],
  [/\b(l5|evaluating|evaluate|evaluation|assess|critique)\b/i, "evaluate"],
  [/\b(l6|creating|create|creation|design|synthesize|synthesise)\b/i, "create"],
];

export function normalizeBloomLevels(raw: unknown): CanonicalBloom[] {
  if (raw == null) return [];
  const items = Array.isArray(raw) ? raw : [raw];
  const found: CanonicalBloom[] = [];
  for (const item of items) {
    if (typeof item !== "string" && typeof item !== "number") continue;
    const text = String(item).trim();
    if (!text) continue;
    const parts = text.split(/(?:,|\/|;|\band\b|&|\|)+/i).map((p) => p.trim()).filter(Boolean);
    const candidates = parts.length > 0 ? parts : [text];
    for (const cand of candidates) {
      for (const [rx, canon] of BLOOM_SYNONYMS) {
        if (rx.test(cand) && !found.includes(canon)) {
          found.push(canon);
        }
      }
    }
  }
  return found;
}
