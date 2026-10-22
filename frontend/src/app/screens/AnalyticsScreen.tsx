import { useState } from "react";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell,
} from "recharts";
import { useTheme } from "../context/ThemeContext";
import {
  BarChart2, ShieldCheck, Target, Star, BookOpen,
  ChevronDown, AlertTriangle,
} from "lucide-react";

const CO_DATA = [
  { co: "CO1", pct: 95 },
  { co: "CO2", pct: 88 },
  { co: "CO3", pct: 70 },
  { co: "CO4", pct: 85 },
  { co: "CO5", pct: 90 },
  { co: "CO6", pct: 72 },
];

const BLOOM_DATA = [
  { level: "L1",  label: "Remember",   count: 12 },
  { level: "L2",  label: "Understand", count: 18 },
  { level: "L3",  label: "Apply",      count: 22 },
  { level: "L4",  label: "Analyze",    count: 15 },
  { level: "L5",  label: "Evaluate",   count: 8  },
  { level: "L6",  label: "Create",     count: 5  },
];

const BLOOM_COLORS = ["#4F46E5", "#5B52E8", "#6A61EB", "#7A70EE", "#8A80F1", "#818CF8"];

// CARD + TOOLTIP are now dynamic via useTheme()

const TRADITIONAL = 40;
const PPN_HOURS   = 8;
const SAVED       = TRADITIONAL - PPN_HOURS;

export function AnalyticsScreen() {
  const T = useTheme();
  const CARD = T.cardStyle;
  const TOOLTIP_STYLE = { backgroundColor: T.tooltipBg, border: `1px solid ${T.tooltipBorder}`, borderRadius: 8 };
  const [_range, setRange] = useState("This Semester");

  const kpis = [
    { icon: BarChart2,    label: "Total AAPs Generated", value: "6",    sub: "+2 this month",    subColor: "#34D399", iconColor: "#818CF8", iconBg: "rgba(79,70,229,0.12)"   },
    { icon: ShieldCheck,  label: "NBA Pass Rate",         value: "94%",  sub: "↑ Above target",   subColor: "#34D399", iconColor: "#818CF8", iconBg: "rgba(79,70,229,0.12)"   },
    { icon: Target,       label: "Avg CO Coverage",       value: "88%",  sub: "↑ This semester",  subColor: "#34D399", iconColor: "#818CF8", iconBg: "rgba(79,70,229,0.12)"   },
    { icon: Star,         label: "Avg Quality Score",     value: "91/100", sub: "Excellent",      subColor: "#818CF8", iconColor: "#818CF8", iconBg: "rgba(79,70,229,0.12)"   },
    { icon: BookOpen,     label: "Courses This Semester", value: "6",    sub: "2 in progress",    subColor: "#818CF8", iconColor: "#818CF8", iconBg: "rgba(79,70,229,0.12)"   },
  ];

  return (
    <div className="h-full overflow-auto" style={{ background: T.pageBg, transition: "background 200ms" }}>
      <div className="p-8 max-w-7xl mx-auto">

        {/* Page header */}
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-semibold" style={{ color: T.textPrimary }}>Faculty Analytics</h1>
            <p className="text-sm mt-0.5" style={{ color: T.textSecondary }}>Comprehensive analysis of your AAP quality and coverage</p>
          </div>
          <button
            className="flex items-center gap-1.5 px-4 py-2 rounded-xl text-sm font-medium border transition-colors hover:bg-indigo-900/20"
            style={{ borderColor: T.divider, color: T.textSecondary }}
            onClick={() => setRange("This Semester")}
          >
            This Semester
            <ChevronDown className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* KPI cards — 3 then 2 */}
        <div className="grid grid-cols-1 gap-4 mb-6 md:grid-cols-2 xl:grid-cols-3">
          {kpis.map((k) => {
            const Icon = k.icon;
            return (
              <div key={k.label} className="p-5 rounded-2xl" style={CARD}>
                <div className="flex items-center gap-3 mb-3">
                  <div className="w-10 h-10 rounded-xl flex items-center justify-center" style={{ background: k.iconBg }}>
                    <Icon className="w-5 h-5" style={{ color: k.iconColor }} />
                  </div>
                  <p className="text-xs" style={{ color: T.textSecondary }}>{k.label}</p>
                </div>
                <p className="text-3xl font-bold" style={{ color: T.textPrimary }}>{k.value}</p>
                <span
                  className="inline-block mt-1 text-xs px-2 py-0.5 rounded-full"
                  style={{ background: "rgba(52,211,153,0.08)", color: k.subColor }}
                >
                  {k.sub}
                </span>
              </div>
            );
          })}
        </div>

        {/* Charts row */}
        <div className="grid grid-cols-2 gap-5 mb-5">
          {/* CO Coverage chart */}
          <div className="p-6 rounded-2xl" style={CARD}>
            <h3 className="font-medium mb-1" style={{ color: T.textPrimary, fontSize: 15 }}>CO Coverage by Course Outcome</h3>
            <p className="text-xs mb-5" style={{ color: T.textMuted }}>Attainment percentages CO1–CO6</p>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={CO_DATA} barSize={36} style={{ background: "transparent" }}>
                <CartesianGrid strokeDasharray="3 3" stroke={T.divider} />
                <XAxis dataKey="co" stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} />
                <YAxis stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} domain={[0, 100]} unit="%" />
                <Tooltip
                  formatter={(v) => [`${v}%`, "Coverage"]}
                  contentStyle={TOOLTIP_STYLE as React.CSSProperties}
                  labelStyle={{ color: T.textPrimary }}
                />
                <Bar dataKey="pct" radius={[6, 6, 0, 0]}>
                  {CO_DATA.map((d, i) => (
                    <Cell key={i} fill={d.pct < 75 ? "#F59E0B" : "#4F46E5"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* Bloom's chart */}
          <div className="p-6 rounded-2xl" style={CARD}>
            <h3 className="font-medium mb-1" style={{ color: T.textPrimary, fontSize: 15 }}>Bloom&apos;s Taxonomy Distribution</h3>
            <p className="text-xs mb-5" style={{ color: T.textMuted }}>Question count per cognitive level</p>
            <ResponsiveContainer width="100%" height={240}>
              <BarChart data={BLOOM_DATA} barSize={36} style={{ background: "transparent" }}>
                <CartesianGrid strokeDasharray="3 3" stroke={T.divider} />
                <XAxis dataKey="level" stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} />
                <YAxis stroke={T.textMuted} tick={{ fontSize: 12, fill: T.textSecondary }} />
                <Tooltip
                  formatter={(v, _n, props) => [v, props.payload.label]}
                  contentStyle={TOOLTIP_STYLE as React.CSSProperties}
                  labelStyle={{ color: T.textPrimary }}
                />
                <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                  {BLOOM_DATA.map((_d, i) => (
                    <Cell key={i} fill={BLOOM_COLORS[i]} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* CO Distribution + Quality Report */}
        <div className="grid grid-cols-2 gap-5 mb-5">
          {/* CO Attainment Distribution */}
          <div className="p-6 rounded-2xl" style={CARD}>
            <h3 className="font-medium mb-4" style={{ color: T.textPrimary, fontSize: 14 }}>CO Attainment Distribution</h3>
            <div className="flex flex-col gap-3">
              {CO_DATA.map((co) => {
                const warn = co.pct < 75;
                return (
                  <div key={co.co}>
                    <div className="flex items-center justify-between mb-1">
                      <div className="flex items-center gap-1.5">
                        <span style={{ color: T.textSecondary, fontSize: 12 }}>{co.co}</span>
                        {warn && <AlertTriangle className="w-3 h-3" style={{ color: "#F59E0B" }} />}
                      </div>
                      <span style={{ color: T.textPrimary, fontSize: 12, fontWeight: 500 }}>{co.pct}%</span>
                    </div>
                    <div className="h-2 rounded-full overflow-hidden" style={{ background: T.divider }}>
                      <div
                        className="h-full rounded-full transition-all duration-700"
                        style={{
                          width: `${co.pct}%`,
                          background: warn ? "#F59E0B" : "#4F46E5",
                        }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Quality Report */}
          <div className="p-6 rounded-2xl" style={CARD}>
            <h3 className="font-medium mb-5" style={{ color: T.textPrimary, fontSize: 14 }}>Quality Report</h3>
            <div className="flex flex-col gap-5">
              {/* Strengths */}
              <div className="pl-3" style={{ borderLeft: "3px solid #065F46" }}>
                <p className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: "#34D399" }}>Strengths</p>
                {["Excellent CO–PO mapping across all 6 outcomes", "Bloom distribution well-balanced across L1–L4", "NBA annexures complete and formatted correctly"].map((s) => (
                  <p key={s} className="text-sm mb-1" style={{ color: T.textSecondary }}>• {s}</p>
                ))}
              </div>

              {/* Improvements */}
              <div className="pl-3" style={{ borderLeft: "3px solid #92400E" }}>
                <p className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: "#FCD34D" }}>Areas for Improvement</p>
                {["CO3 at 70% — add application-level activities", "CO6 at 72% — insufficient create-level tasks"].map((s) => (
                  <p key={s} className="text-sm mb-1" style={{ color: T.textSecondary }}>• {s}</p>
                ))}
              </div>

              {/* Recommendations */}
              <div className="pl-3" style={{ borderLeft: "3px solid #3730A3" }}>
                <p className="text-xs font-semibold uppercase tracking-wider mb-2" style={{ color: "#818CF8" }}>Recommendations</p>
                {["AAP meets NBA standards — ready for submission", "Consider adding mini-project for CO6 attainment"].map((s) => (
                  <p key={s} className="text-sm mb-1" style={{ color: T.textSecondary }}>• {s}</p>
                ))}
              </div>
            </div>
          </div>
        </div>

        {/* Time Saved Analysis — full width */}
        <div className="p-7 rounded-2xl" style={CARD}>
          <h3 className="font-medium mb-6" style={{ color: T.textPrimary, fontSize: 15 }}>Time Saved Analysis</h3>
          <div className="flex items-center justify-between">
            {/* Traditional */}
            <div className="flex-1 flex flex-col items-center text-center">
              <p className="text-xs mb-2" style={{ color: T.textSecondary }}>Traditional Method</p>
              <p className="font-bold leading-none" style={{ color: "#F87171", fontSize: 48 }}>{TRADITIONAL}h</p>
              <p className="text-xs mt-2" style={{ color: T.textMuted }}>per course manual</p>
            </div>

            {/* Divider + VS */}
            <div className="flex items-center gap-4">
              <div className="w-px h-16" style={{ background: T.divider }} />
              <span className="font-medium" style={{ color: "#475569", fontSize: 16 }}>VS</span>
              <div className="w-px h-16" style={{ background: T.divider }} />
            </div>

            {/* Course Craft */}
            <div className="flex-1 flex flex-col items-center text-center">
              <p className="text-xs mb-2" style={{ color: T.textSecondary }}>Course Craft Generated</p>
              <p className="font-bold leading-none" style={{ color: "#4F46E5", fontSize: 48 }}>{PPN_HOURS}h</p>
              <p className="text-xs mt-2" style={{ color: T.textMuted }}>per course with AI</p>
            </div>

            {/* Divider */}
            <div className="w-px h-16" style={{ background: T.divider }} />

            {/* Saved */}
            <div className="flex-1 flex flex-col items-center text-center">
              <p className="font-bold leading-none" style={{ color: "#34D399", fontSize: 36 }}>{SAVED}h Saved</p>
              <p className="text-xs mt-2" style={{ color: T.textMuted }}>per course on average</p>
            </div>
          </div>
        </div>

      </div>
    </div>
  );
}
