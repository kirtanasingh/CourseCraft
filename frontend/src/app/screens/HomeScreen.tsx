import { useNavigate } from "react-router";
import {
  Upload,
  Bot,
  Download,
  Zap,
  Database,
  FileText,
  Network,
  Award,
  Package,
  Play,
} from "lucide-react";

const NAV_LINK =
  "text-sm transition-colors cursor-pointer hover:text-white";

const GLASS_CARD = {
  background: "rgba(16,18,42,0.7)",
  border: "1px solid #1E2050",
  backdropFilter: "blur(12px)",
};

const features = [
  {
    icon: Bot,
    title: "Specialized Agents",
    desc: "Each agent owns one AAP section, working in parallel for maximum accuracy.",
  },
  {
    icon: Award,
    title: "NBA Compliant Output",
    desc: "Validated against accreditation criteria — ready to submit, no gaps.",
  },
  {
    icon: Network,
    title: "CO-PO Mapping",
    desc: "Automatic correlation tables with strength scores across all outcomes.",
  },
  {
    icon: Zap,
    title: "Groq Powered",
    desc: "llama-3.3-70b inference for fast, accurate, context-rich generation.",
  },
  {
    icon: Database,
    title: "RAG Pipeline",
    desc: "Your syllabus becomes the knowledge base — every section is grounded in it.",
  },
  {
    icon: Package,
    title: "One-Click Export",
    desc: "DOCX, XLSX, and full ZIP bundle — ready to submit to your institution.",
  },
];

const steps = [
  {
    n: "01",
    icon: Upload,
    title: "Upload",
    desc: "Drop your syllabus PDF and marking scheme. That's all we need.",
  },
  {
    n: "02",
    icon: Bot,
    title: "Generate",
    desc: "Specialized AI agents build every section of your AAP simultaneously.",
  },
  {
    n: "03",
    icon: Download,
    title: "Download",
    desc: "Get NBA-compliant DOCX, lesson plans, and full documentation package.",
  },
];

export function HomeScreen() {
  const navigate = useNavigate();

  return (
    <div
      className="min-h-screen"
      style={{
        background: "#080920",
        color: "#fff",
        fontFamily: "system-ui, sans-serif",
      }}
    >
      {/* NAVBAR */}
      <nav
        className="fixed top-0 left-0 right-0 z-50 flex items-center justify-between px-10 h-16 border-b"
        style={{
          background: "rgba(8,9,32,0.92)",
          backdropFilter: "blur(12px)",
          borderColor: "#1E2050",
        }}
      >
        {/* Logo */}
        <div className="flex items-center gap-2.5">
          <div
            className="w-8 h-8 flex items-center justify-center rounded-lg"
            style={{
              background:
                "linear-gradient(135deg, #4F46E5, #7C3AED)",
            }}
          >
            <svg
              viewBox="0 0 24 24"
              className="w-4 h-4 fill-white"
            >
              <polygon points="12,2 22,7 22,17 12,22 2,17 2,7" />
            </svg>
          </div>
          <div>
            <span className="font-bold text-sm text-white">
              Course Craft
            </span>
            <span
              className="text-xs ml-1.5"
              style={{ color: "#94A3B8" }}
            >
              Course Craft
            </span>
          </div>
        </div>

        {/* Center links */}
        <div className="flex items-center gap-8">
          {["Features", "How It Works", "About"].map((l) => (
            <span
              key={l}
              className={NAV_LINK}
              style={{ color: "#94A3B8" }}
            >
              {l}
            </span>
          ))}
        </div>

        {/* Right buttons */}
        <div className="flex items-center gap-2">
          <button
            onClick={() => navigate("/login")}
            className="px-4 py-2 rounded-lg text-sm font-medium border transition-all hover:bg-indigo-900/30"
            style={{ borderColor: "#4F46E5", color: "#818CF8" }}
          >
            Log In
          </button>
          <button
            onClick={() => navigate("/signup")}
            className="px-4 py-2 rounded-lg text-sm font-medium transition-all hover:opacity-90"
            style={{ background: "#4F46E5", color: "#fff" }}
          >
            Sign Up
          </button>
        </div>
      </nav>

      {/* HERO */}
      <section
        className="relative flex flex-col items-center justify-center text-center pt-40 pb-28 px-6 overflow-hidden"
        style={{ minHeight: "100vh" }}
      >
        {/* Radial glow */}
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            background:
              "radial-gradient(ellipse 900px 600px at 50% 40%, rgba(79,70,229,0.18) 0%, transparent 70%)",
          }}
        />

        {/* Badge */}
        <div
          className="inline-flex items-center gap-2 px-4 py-1.5 rounded-full text-xs mb-8 border"
          style={{
            background: "rgba(79,70,229,0.12)",
            borderColor: "rgba(79,70,229,0.4)",
            color: "#818CF8",
          }}
        >
          <span>✦</span> AI-Powered Academic Planning for
          Universities
        </div>

        <h1
          className="max-w-3xl mb-6 leading-tight"
          style={{
            fontSize: "clamp(36px,5vw,58px)",
            fontWeight: 700,
            color: "#fff",
            letterSpacing: "-0.02em",
          }}
        >
          Generate Your Complete
          <br />
          <span
            style={{
              background:
                "linear-gradient(90deg,#818CF8,#C084FC)",
              WebkitBackgroundClip: "text",
              WebkitTextFillColor: "transparent",
            }}
          >
            NBA-Compliant AAP
          </span>{" "}
          in Minutes
        </h1>

        <p
          className="max-w-xl text-lg mb-10"
          style={{ color: "#94A3B8", lineHeight: 1.6 }}
        >
          Upload a syllabus. Specialized AI agents generate your
          complete Academic Administration Plan, CO-PO mapping,
          lesson plans, and NBA documentation automatically.
        </p>

        {/* CTA buttons */}
        <div className="flex items-center gap-4 mb-10">
          <button
            onClick={() => navigate("/signup")}
            className="flex items-center gap-2 px-7 py-3.5 rounded-xl text-sm font-semibold transition-all hover:opacity-90 hover:scale-105"
            style={{
              background: "#4F46E5",
              color: "#fff",
              boxShadow: "0 8px 32px rgba(79,70,229,0.4)",
            }}
          >
            Get Started →
          </button>
          <button
            className="flex items-center gap-2 px-7 py-3.5 rounded-xl text-sm font-medium border transition-all hover:bg-white/5"
            style={{ borderColor: "#1E2050", color: "#94A3B8" }}
          >
            <Play className="w-4 h-4" />
            See How It Works
          </button>
        </div>

        {/* Floating hero cards */}
        <div className="relative flex items-end justify-center gap-6 w-full max-w-4xl">
          {/* Left card — agent pipeline */}
          <div
            className="rounded-2xl p-5 w-72 flex-shrink-0"
            style={{
              ...GLASS_CARD,
              transform: "rotate(-3deg) translateY(8px)",
              boxShadow: "0 24px 64px rgba(79,70,229,0.2)",
            }}
          >
            <p
              className="text-xs font-semibold mb-3"
              style={{ color: "#818CF8" }}
            >
              Agent Pipeline
            </p>
            {[
              {
                id: "A1",
                name: "Course Extractor",
                st: "Completed",
                c: "#22C55E",
                bg: "#052e16",
              },
              {
                id: "A3",
                name: "Outcome Generator",
                st: "Running",
                c: "#818CF8",
                bg: "#1e1b4b",
              },
              {
                id: "A5",
                name: "Assessment Mapper",
                st: "Pending",
                c: "#64748B",
                bg: "#0f172a",
              },
              {
                id: "A11",
                name: "Lesson Planner",
                st: "Pending",
                c: "#64748B",
                bg: "#0f172a",
              },
            ].map((a) => (
              <div
                key={a.id}
                className="flex items-center justify-between py-2 border-b last:border-b-0"
                style={{ borderColor: "#1E2050" }}
              >
                <div className="flex items-center gap-2">
                  <span
                    className="text-xs px-1.5 py-0.5 rounded font-mono"
                    style={{
                      background: "#1e1b4b",
                      color: "#818CF8",
                    }}
                  >
                    {a.id}
                  </span>
                  <span
                    className="text-xs"
                    style={{ color: "#CBD5E1" }}
                  >
                    {a.name}
                  </span>
                </div>
                <span
                  className="text-xs px-2 py-0.5 rounded-full"
                  style={{ background: a.bg, color: a.c }}
                >
                  {a.st}
                </span>
              </div>
            ))}
          </div>

          {/* Right card — CO-PO table */}
          <div
            className="rounded-2xl p-5 w-72 flex-shrink-0"
            style={{
              ...GLASS_CARD,
              transform: "rotate(3deg) translateY(8px)",
              boxShadow: "0 24px 64px rgba(79,70,229,0.2)",
            }}
          >
            <p
              className="text-xs font-semibold mb-3"
              style={{ color: "#818CF8" }}
            >
              CO-PO Mapping
            </p>
            <table className="w-full text-xs">
              <thead>
                <tr>
                  <th
                    className="text-left pb-2"
                    style={{ color: "#64748B" }}
                  ></th>
                  {["PO1", "PO2", "PO3", "PO4", "PO5"].map(
                    (p) => (
                      <th
                        key={p}
                        className="text-center pb-2"
                        style={{ color: "#64748B" }}
                      >
                        {p}
                      </th>
                    ),
                  )}
                </tr>
              </thead>
              <tbody>
                {[
                  ["CO1", "3", "2", "1", "-", "-"],
                  ["CO2", "-", "3", "3", "2", "-"],
                  ["CO3", "-", "-", "2", "3", "2"],
                  ["CO4", "-", "-", "-", "2", "3"],
                ].map(([co, ...vals]) => (
                  <tr key={co}>
                    <td
                      className="py-1.5 font-semibold"
                      style={{ color: "#818CF8" }}
                    >
                      {co}
                    </td>
                    {vals.map((v, i) => (
                      <td
                        key={i}
                        className="text-center py-1.5"
                      >
                        <span
                          className="w-6 h-6 rounded flex items-center justify-center mx-auto text-xs font-medium"
                          style={{
                            background:
                              v === "3"
                                ? "rgba(79,70,229,0.3)"
                                : v === "2"
                                  ? "rgba(79,70,229,0.15)"
                                  : "rgba(30,32,80,0.5)",
                            color:
                              v === "-" ? "#334155" : "#818CF8",
                          }}
                        >
                          {v}
                        </span>
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* HOW IT WORKS */}
      <section
        className="py-24 px-10"
        style={{ background: "#0C0D24" }}
      >
        <div className="max-w-5xl mx-auto">
          <div className="text-center mb-14">
            <p
              className="text-xs font-semibold uppercase tracking-widest mb-3"
              style={{ color: "#4F46E5" }}
            >
              HOW IT WORKS
            </p>
            <h2
              className="text-4xl font-bold"
              style={{ color: "#fff" }}
            >
              Three steps to your complete AAP
            </h2>
          </div>

          <div className="relative flex items-start gap-0">
            {steps.map((s, i) => {
              const Icon = s.icon;
              return (
                <div
                  key={s.n}
                  className="flex-1 relative flex flex-col items-center text-center px-6"
                >
                  {/* Dashed connector */}
                  {i < steps.length - 1 && (
                    <div
                      className="absolute top-8 left-1/2 w-full h-px"
                      style={{
                        borderTop:
                          "2px dashed rgba(79,70,229,0.35)",
                        zIndex: 0,
                      }}
                    />
                  )}
                  <div
                    className="relative z-10 w-16 h-16 rounded-2xl flex items-center justify-center mb-5"
                    style={{
                      ...GLASS_CARD,
                      boxShadow:
                        "0 4px 24px rgba(79,70,229,0.2)",
                    }}
                  >
                    <Icon
                      className="w-7 h-7"
                      style={{ color: "#818CF8" }}
                    />
                  </div>
                  <span
                    className="text-4xl font-black mb-3 leading-none"
                    style={{ color: "rgba(79,70,229,0.25)" }}
                  >
                    {s.n}
                  </span>
                  <h3
                    className="text-base font-semibold mb-2"
                    style={{ color: "#fff" }}
                  >
                    {s.title}
                  </h3>
                  <p
                    className="text-sm leading-relaxed"
                    style={{ color: "#64748B" }}
                  >
                    {s.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* FEATURES */}
      <section
        className="py-24 px-10"
        style={{ background: "#080920" }}
      >
        <div className="max-w-5xl mx-auto">
          <div className="text-center mb-14">
            <p
              className="text-xs font-semibold uppercase tracking-widest mb-3"
              style={{ color: "#4F46E5" }}
            >
              FEATURES
            </p>
            <h2
              className="text-4xl font-bold max-w-xl mx-auto leading-tight"
              style={{ color: "#fff" }}
            >
              Everything your AAP needs, generated automatically
            </h2>
          </div>
          <div className="grid grid-cols-3 gap-5">
            {features.map((f) => {
              const Icon = f.icon;
              return (
                <div
                  key={f.title}
                  className="rounded-2xl p-6 transition-all hover:scale-[1.02]"
                  style={{
                    ...GLASS_CARD,
                    boxShadow: "0 4px 24px rgba(0,0,0,0.3)",
                  }}
                >
                  <div
                    className="w-10 h-10 rounded-xl flex items-center justify-center mb-4"
                    style={{
                      background: "rgba(79,70,229,0.15)",
                    }}
                  >
                    <Icon
                      className="w-5 h-5"
                      style={{ color: "#818CF8" }}
                    />
                  </div>
                  <h4
                    className="text-sm font-semibold mb-2"
                    style={{ color: "#fff" }}
                  >
                    {f.title}
                  </h4>
                  <p
                    className="text-xs leading-relaxed"
                    style={{ color: "#64748B" }}
                  >
                    {f.desc}
                  </p>
                </div>
              );
            })}
          </div>
        </div>
      </section>

      {/* STATS BAND */}
      <div
        className="py-16 px-10"
        style={{
          background: "#0F1035",
          borderTop: "1px solid #1E2050",
          borderBottom: "1px solid #1E2050",
        }}
      >
        <div className="max-w-3xl mx-auto flex items-center justify-around">
          {[
            { n: "30+", l: "Hours Saved per Course" },
            { n: "14", l: "Sections Generated" },
            { n: "100%", l: "NBA Compliant" },
          ].map((s, i) => (
            <div
              key={s.l}
              className="flex flex-col items-center"
            >
              <span
                className="text-4xl font-black mb-1"
                style={{ color: "#fff" }}
              >
                {s.n}
              </span>
              <span
                className="text-sm"
                style={{ color: "#64748B" }}
              >
                {s.l}
              </span>
              {i < 2 && <div className="hidden" />}
            </div>
          ))}
        </div>
      </div>

      {/* BOTTOM CTA */}
      <section
        className="py-28 px-10 text-center"
        style={{ background: "#080920" }}
      >
        <div className="max-w-2xl mx-auto">
          <h2
            className="text-4xl font-bold mb-4 leading-tight"
            style={{ color: "#fff" }}
          >
            Ready to eliminate hours of AAP paperwork?
          </h2>
          <p
            className="text-base mb-10"
            style={{ color: "#64748B" }}
          >
            Join faculty teams saving 30+ hours per course with
            AI-generated, NBA-ready documentation.
          </p>
          <div className="flex items-center justify-center gap-4">
            <button
              onClick={() => navigate("/signup")}
              className="px-8 py-3.5 rounded-xl text-sm font-semibold transition-all hover:opacity-90 hover:scale-105"
              style={{
                background: "#4F46E5",
                color: "#fff",
                boxShadow: "0 8px 32px rgba(79,70,229,0.35)",
              }}
            >
              Sign Up
            </button>
            <button
              onClick={() => navigate("/login")}
              className="px-8 py-3.5 rounded-xl text-sm font-medium border transition-all hover:bg-white/5"
              style={{
                borderColor: "#1E2050",
                color: "#94A3B8",
              }}
            >
              Log In
            </button>
          </div>
        </div>
      </section>

      {/* FOOTER */}
      <footer
        className="px-10 pt-10 pb-6 border-t"
        style={{
          background: "#0C0D24",
          borderColor: "#1E2050",
        }}
      >
        <div className="max-w-5xl mx-auto flex items-center justify-between mb-8">
          <div className="flex items-center gap-2.5">
            <div
              className="w-7 h-7 rounded-lg flex items-center justify-center"
              style={{
                background:
                  "linear-gradient(135deg,#4F46E5,#7C3AED)",
              }}
            >
              <svg
                viewBox="0 0 24 24"
                className="w-3.5 h-3.5 fill-white"
              >
                <polygon points="12,2 22,7 22,17 12,22 2,17 2,7" />
              </svg>
            </div>
            <span
              className="text-sm"
              style={{ color: "#64748B" }}
            >
              Course Craft
            </span>
          </div>
          <div className="flex items-center gap-8">
            {["Home", "Features", "How It Works", "About"].map(
              (l) => (
                <span
                  key={l}
                  className="text-sm cursor-pointer hover:text-white transition-colors"
                  style={{ color: "#64748B" }}
                >
                  {l}
                </span>
              ),
            )}
          </div>
          <span
            className="text-sm italic"
            style={{ color: "#334155" }}
          >
            Built for faculty, powered by AI
          </span>
        </div>
        <div
          className="max-w-5xl mx-auto pt-5 border-t text-center"
          style={{ borderColor: "#1E2050" }}
        >
          <p className="text-xs" style={{ color: "#334155" }}>
            © 2025 Course Craft · Vidyalankar Institute of Technology
          </p>
        </div>
      </footer>
    </div>
  );
}