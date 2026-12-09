import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router";
import { ArrowRight, Menu, Moon, ShieldCheck, Sparkles, Sun, X } from "lucide-react";
import { useTheme } from "../context/ThemeContext";
import { useAuth } from "../context/AuthContext";
import { MOTION_DURATION, usePrefersReducedMotion } from "../lib/motion";
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "../components/ui/accordion";
import { BootIntroOverlay } from "../components/landing/BootIntroOverlay";
import { LandingNetworkCanvas } from "../components/landing/LandingNetworkCanvas";
import { HeroOrbitalScene } from "../components/landing/HeroOrbitalScene";
import { ScrollStorySection } from "../components/landing/ScrollStorySection";
import { DocumentTabsSection } from "../components/landing/DocumentTabsSection";
import { RoleSpotlightSection } from "../components/landing/RoleSpotlightSection";
import { TrustQualitySection } from "../components/landing/TrustQualitySection";

const NAV_LINKS = [
  { id: "how-it-works", href: "#how-it-works", label: "Pipeline" },
  { id: "documents", href: "#documents", label: "Documents & Studios" },
  { id: "roles", href: "#roles", label: "Roles" },
  { id: "trust", href: "#trust", label: "Quality" },
];

const ROTATING_DOCS = [
  "Academic Admin Plan (AAP)",
  "Lecturer Handbook",
  "Detailed Syllabus",
  "Question Paper Studio",
  "Question Paper Audit",
  "Personalised Assignments",
];

const HERO_HEADLINE_WORDS = ["One", "syllabus", "in.", "Five", "verified", "documents", "out."];

const FAQS = [
  {
    q: "What inputs do I need to start preparing a course?",
    a: "Upload your Programme Structure PDF or course syllabus in PDF, DOCX, or plain text. For Question Paper Studio, you can also attach reference textbooks or lecture notes to generate grounded questions.",
  },
  {
    q: "Can I edit AI-drafted content before exporting DOCX files?",
    a: "Yes. Every section across Mapping, AAP, Detailed Syllabus, Lecturer Handbook, and Question Paper Audit is editable in Review, and Question Paper Studio lets you edit, regenerate, add, or reorder questions at any time.",
  },
  {
    q: "How does Cluster Mentor review work?",
    a: "Once course documents pass faculty approval, Send for Review freezes a versioned snapshot for your assigned Cluster Mentor. Mentors audit sections, score 5-criterion rubrics, and approve or request targeted revisions.",
  },
  {
    q: "What happens if external reference searches fail or time out?",
    a: "Core document drafting never blocks. CourseCraft verifies references against open catalogues (Open Library, Google Books, OpenAlex, Crossref) and preserves '--' for missing faculty fields instead of fabricating details.",
  },
];

function MagneticLink({
  to,
  children,
  reduced,
  className = "",
  style,
}: {
  to: string;
  children: ReactNode;
  reduced: boolean;
  className?: string;
  style?: React.CSSProperties;
}) {
  const ref = useRef<HTMLAnchorElement>(null);
  const [offset, setOffset] = useState({ x: 0, y: 0 });

  const onMove = (e: React.PointerEvent<HTMLAnchorElement>) => {
    if (reduced || !ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    const dx = (e.clientX - (rect.left + rect.width / 2)) * 0.2;
    const dy = (e.clientY - (rect.top + rect.height / 2)) * 0.25;
    setOffset({
      x: Math.max(-10, Math.min(10, dx)),
      y: Math.max(-8, Math.min(8, dy)),
    });
  };

  return (
    <Link
      ref={ref}
      to={to}
      onPointerMove={onMove}
      onPointerLeave={() => setOffset({ x: 0, y: 0 })}
      className={className}
      style={{
        ...style,
        transform: reduced ? "none" : `translate3d(${offset.x}px, ${offset.y}px, 0)`,
        transition: `transform ${MOTION_DURATION.fast}ms cubic-bezier(0.22, 1, 0.36, 1)`,
      }}
    >
      {children}
    </Link>
  );
}

export function HomeScreen() {
  const navigate = useNavigate();
  const T = useTheme();
  const { user, loading, isMentorOnly } = useAuth();
  const reducedMotion = usePrefersReducedMotion();

  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeNavId, setActiveNavId] = useState<string>("hero");
  const [rotIdx, setRotIdx] = useState(0);
  const [scrollBoost, setScrollBoost] = useState(0);

  // Redirect already authenticated users cleanly
  useEffect(() => {
    if (!loading && user) {
      navigate(isMentorOnly ? "/mentor/overview" : "/dashboard", { replace: true });
    }
  }, [loading, user, isMentorOnly, navigate]);

  // Smooth anchor scrolling support cleanly scoped to HomeScreen
  useEffect(() => {
    const html = document.documentElement;
    const prev = html.style.scrollBehavior;
    html.style.scrollBehavior = reducedMotion ? "auto" : "smooth";
    return () => {
      html.style.scrollBehavior = prev;
    };
  }, [reducedMotion]);

  // Scroll-spy using IntersectionObserver for floating nav pill
  useEffect(() => {
    if (typeof IntersectionObserver === "undefined") return;
    const ids = ["hero", ...NAV_LINKS.map((n) => n.id)];
    const elements = ids.map((id) => document.getElementById(id)).filter(Boolean) as HTMLElement[];
    if (!elements.length) return;

    const obs = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActiveNavId(entry.target.id);
            const idx = ids.indexOf(entry.target.id);
            if (idx >= 0) setScrollBoost(idx / Math.max(1, ids.length - 1));
          }
        }
      },
      { rootMargin: "-40% 0px -45% 0px", threshold: 0 }
    );
    elements.forEach((el) => obs.observe(el));
    return () => obs.disconnect();
  }, []);

  // Rotating hero document type line
  useEffect(() => {
    if (reducedMotion) return;
    const id = window.setInterval(() => {
      if (!document.hidden) setRotIdx((i) => (i + 1) % ROTATING_DOCS.length);
    }, 2400);
    return () => window.clearInterval(id);
  }, [reducedMotion]);

  // Lock body scroll ONLY while mobile drawer is open, always release cleanly
  useEffect(() => {
    if (!mobileMenuOpen) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setMobileMenuOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = prev;
      window.removeEventListener("keydown", onKey);
    };
  }, [mobileMenuOpen]);

  const handleAnchorClick = (e: React.MouseEvent<HTMLAnchorElement>, id: string) => {
    const target = document.getElementById(id);
    if (!target) return;
    e.preventDefault();
    setActiveNavId(id);
    setMobileMenuOpen(false);
    target.scrollIntoView({ behavior: reducedMotion ? "auto" : "smooth", block: "start" });
  };

  return (
    <div
      className="landing-bg min-h-screen flex flex-col relative"
      style={{ color: T.text }}
    >
      {/* Accessible Skip Link */}
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:px-4 focus:py-2 focus:rounded-lg focus:text-xs focus:font-semibold"
        style={{ background: T.accent, color: T.textOnAccent }}
      >
        Skip to main content
      </a>

      {/* Session-once Boot Intro Overlay */}
      <BootIntroOverlay />

      {/* Background Drifting CO-PO Network Canvas */}
      <LandingNetworkCanvas scrollBoost={scrollBoost} />

      {/* Floating Blurred Nav Pill */}
      <header className="sticky top-3 z-40 px-4 sm:px-6 lg:px-8 pt-3 pointer-events-none">
        <div
          className="pointer-events-auto max-w-6xl mx-auto h-14 px-3 sm:px-4 rounded-2xl border backdrop-blur-md flex items-center justify-between gap-3"
          style={{
            background: `color-mix(in srgb, ${T.surface} 84%, transparent)`,
            borderColor: T.border,
            boxShadow: "var(--shadow-sm)",
          }}
        >
          {/* Logo */}
          <Link
            to="/"
            className="flex items-center gap-2.5 rounded-lg px-1 py-1 focus-visible:outline-2 focus-visible:outline-current"
          >
            <div
              className="w-7 h-7 flex items-center justify-center shrink-0"
              style={{
                background: T.accent,
                clipPath: "polygon(50% 0%, 93% 25%, 93% 75%, 50% 100%, 7% 75%, 7% 25%)",
              }}
              aria-hidden="true"
            >
              <svg viewBox="0 0 24 24" className="w-3.5 h-3.5" fill="currentColor" style={{ color: T.textOnAccent }}>
                <polygon points="12,3 20,7.5 20,16.5 12,21 4,16.5 4,7.5" />
              </svg>
            </div>
            <span className="text-sm sm:text-base font-bold tracking-tight" style={{ color: T.text }}>
              CourseCraft
            </span>
          </Link>

          {/* Desktop Scroll-Spy Pill Links */}
          <nav
            aria-label="Landing page sections"
            className="hidden md:flex items-center gap-1 p-1 rounded-xl border"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
          >
            {NAV_LINKS.map((item) => {
              const isActive = activeNavId === item.id;
              return (
                <a
                  key={item.id}
                  href={item.href}
                  onClick={(e) => handleAnchorClick(e, item.id)}
                  className="px-3 py-1.5 rounded-lg text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-current"
                  style={{
                    background: isActive ? T.surface : "transparent",
                    color: isActive ? T.textAccent : T.textSecondary,
                    boxShadow: isActive ? "var(--shadow-xs)" : "none",
                  }}
                >
                  {item.label}
                </a>
              );
            })}
          </nav>

          {/* Actions */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={T.toggleTheme}
              aria-label={`Switch to ${T.isDark ? "light" : "dark"} mode`}
              className="cc-pressable p-2 rounded-lg border cursor-pointer"
              style={{
                background: T.surfaceSunken,
                borderColor: T.border,
                color: T.textSecondary,
              }}
            >
              {T.isDark ? (
                <Moon className="w-4 h-4" style={{ color: T.textAccent }} aria-hidden="true" />
              ) : (
                <Sun className="w-4 h-4" style={{ color: T.status.warning.text }} aria-hidden="true" />
              )}
            </button>

            <Link
              to="/login"
              className="cc-pressable hidden sm:inline-flex items-center px-3 py-1.5 rounded-lg text-xs font-medium border"
              style={{
                background: T.surface,
                borderColor: T.border,
                color: T.text,
              }}
            >
              Log in
            </Link>

            <Link
              to="/signup"
              className="cc-pressable inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold shadow-sm"
              style={{
                background: T.accent,
                color: T.textOnAccent,
              }}
            >
              <span>Open CourseCraft</span>
              <ArrowRight className="w-3.5 h-3.5 hidden sm:inline" aria-hidden="true" />
            </Link>

            <button
              type="button"
              onClick={() => setMobileMenuOpen((v) => !v)}
              aria-label={mobileMenuOpen ? "Close navigation menu" : "Open navigation menu"}
              aria-expanded={mobileMenuOpen}
              className="md:hidden cc-pressable p-2 rounded-lg border cursor-pointer"
              style={{
                background: T.surfaceSunken,
                borderColor: T.border,
                color: T.textSecondary,
              }}
            >
              {mobileMenuOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Mobile Drawer */}
        {mobileMenuOpen && (
          <nav
            aria-label="Mobile landing navigation"
            className="pointer-events-auto md:hidden mt-2 max-w-6xl mx-auto rounded-2xl border p-4 space-y-2 backdrop-blur-md"
            style={{ background: T.surface, borderColor: T.border, boxShadow: "var(--shadow-lg)" }}
          >
            {NAV_LINKS.map((item) => (
              <a
                key={item.id}
                href={item.href}
                onClick={(e) => handleAnchorClick(e, item.id)}
                className="block px-3 py-2.5 rounded-lg text-sm font-medium"
                style={{
                  background: activeNavId === item.id ? T.navActiveBg : "transparent",
                  color: activeNavId === item.id ? T.textAccent : T.textSecondary,
                }}
              >
                {item.label}
              </a>
            ))}
            <div className="pt-2 border-t flex items-center gap-2" style={{ borderColor: T.border }}>
              <Link
                to="/login"
                onClick={() => setMobileMenuOpen(false)}
                className="flex-1 text-center px-3 py-2.5 rounded-lg text-sm font-medium border"
                style={{ borderColor: T.border, color: T.text, background: T.surfaceSunken }}
              >
                Log in
              </Link>
              <Link
                to="/signup"
                onClick={() => setMobileMenuOpen(false)}
                className="flex-1 text-center px-3 py-2.5 rounded-lg text-sm font-semibold"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                Open CourseCraft
              </Link>
            </div>
          </nav>
        )}
      </header>

      <main id="main-content" className="flex-1 relative z-10">
        {/* HERO: Above-the-fold Two Column on Desktop */}
        <section id="hero" className="py-10 sm:py-14 lg:py-16 px-4 sm:px-6 lg:px-8">
          <div className="max-w-6xl mx-auto grid grid-cols-1 lg:grid-cols-[1.08fr_0.92fr] gap-8 lg:gap-10 items-center">
            {/* Hero Left Copy */}
            <div className="space-y-5">
              <div
                className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-full text-xs font-medium border"
                style={{
                  background: T.status.info.bg,
                  borderColor: T.status.info.border,
                  color: T.status.info.text,
                }}
              >
                <ShieldCheck className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>Academic Document Workspace · Vidyalankar Institute of Technology</span>
              </div>

              {/* Word-by-word reveal headline */}
              <h1
                className="text-3xl sm:text-5xl lg:text-[52px] font-bold tracking-tight leading-[1.1]"
                style={{ color: T.text }}
              >
                {HERO_HEADLINE_WORDS.map((word, idx) => (
                  <span
                    key={`${word}-${idx}`}
                    className="inline-block mr-[0.26em]"
                    style={{
                      animation: reducedMotion ? "none" : `cc-slide-up ${MOTION_DURATION.slow}ms cubic-bezier(0.22, 1, 0.36, 1) both`,
                      animationDelay: reducedMotion ? "0ms" : `${idx * 45}ms`,
                    }}
                  >
                    {word}
                  </span>
                ))}
              </h1>

              {/* Rotating Output Line */}
              <div className="flex flex-wrap items-center gap-2 text-sm sm:text-base font-medium">
                <span style={{ color: T.textSecondary }}>Generates:</span>
                <span
                  key={ROTATING_DOCS[rotIdx]}
                  className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg border font-mono text-xs sm:text-sm font-semibold"
                  style={{
                    background: T.navActiveBg,
                    borderColor: T.accentBorder,
                    color: T.textAccent,
                    animation: reducedMotion ? "none" : `cc-fade-in ${MOTION_DURATION.normal}ms cubic-bezier(0.22, 1, 0.36, 1)`,
                  }}
                >
                  <Sparkles className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{ROTATING_DOCS[rotIdx]}</span>
                </span>
              </div>

              <p className="text-sm sm:text-base leading-relaxed max-w-xl" style={{ color: T.textSecondary }}>
                Import a Programme Structure PDF and course syllabus once. CourseCraft computes single-source CO–PO matrices, drafts institutional documents, configures Question Papers and Audits in Studio, builds a distinct Personalised Assignment for every student, and routes snapshots through Cluster Mentor sign-off.
              </p>

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Link
                  to="/signup"
                  className="cc-pressable inline-flex items-center gap-2 px-5 py-3 rounded-xl text-sm font-semibold shadow-sm"
                  style={{ background: T.accent, color: T.textOnAccent }}
                >
                  <span>Open CourseCraft</span>
                  <ArrowRight className="w-4 h-4" aria-hidden="true" />
                </Link>

                <a
                  href="#how-it-works"
                  onClick={(e) => handleAnchorClick(e, "how-it-works")}
                  className="cc-pressable inline-flex items-center gap-2 px-5 py-3 rounded-xl text-sm font-medium border"
                  style={{
                    background: T.surface,
                    borderColor: T.border,
                    color: T.text,
                  }}
                >
                  <span>See the pipeline</span>
                </a>
              </div>
            </div>

            {/* Hero Right Visual: 3D Syllabus Core + Orbiting Docs */}
            <HeroOrbitalScene />
          </div>
        </section>

        {/* Scroll-Drawn 7-Step Story */}
        <ScrollStorySection />

        {/* Folder-Tab 5-Document Explorer */}
        <DocumentTabsSection />

        {/* Faculty & Cluster Mentor Role Spotlight Cards */}
        <RoleSpotlightSection />

        {/* Trust, Verification & Truthful Product Counters */}
        <TrustQualitySection />

        {/* Compact FAQ Section */}
        <section id="faq" className="relative z-10 py-16 px-4 sm:px-6 lg:px-8 border-t" style={{ borderColor: T.border }}>
          <div className="max-w-3xl mx-auto space-y-6">
            <div className="space-y-1.5 text-center">
              <p className="text-xs font-mono uppercase tracking-widest" style={{ color: T.textAccent }}>
                Frequently asked questions
              </p>
              <h2 className="text-2xl sm:text-3xl font-bold tracking-tight" style={{ color: T.text }}>
                Built for academic accuracy
              </h2>
            </div>

            <div className="rounded-2xl border px-5" style={{ background: T.surface, borderColor: T.border }}>
              <Accordion type="single" collapsible>
                {FAQS.map((item, idx) => (
                  <AccordionItem key={item.q} value={`faq-${idx}`} style={{ borderColor: T.divider }}>
                    <AccordionTrigger className="text-sm font-semibold text-left" style={{ color: T.text }}>
                      {item.q}
                    </AccordionTrigger>
                    <AccordionContent className="text-sm leading-relaxed" style={{ color: T.textSecondary }}>
                      {item.a}
                    </AccordionContent>
                  </AccordionItem>
                ))}
              </Accordion>
            </div>
          </div>
        </section>

        {/* Final Magnetic CTA */}
        <section className="relative z-10 py-20 px-4 sm:px-6 lg:px-8 border-t" style={{ borderColor: T.border }}>
          <div
            className="max-w-4xl mx-auto rounded-3xl border p-8 sm:p-12 text-center space-y-6"
            style={{
              background: T.surface,
              borderColor: T.accentBorder,
              boxShadow: "var(--shadow-lg)",
            }}
          >
            <h2 className="text-2xl sm:text-4xl font-bold tracking-tight" style={{ color: T.text }}>
              Ready to streamline your next course submission?
            </h2>
            <p className="text-sm sm:text-base max-w-xl mx-auto" style={{ color: T.textSecondary }}>
              Start with a Programme Structure PDF and export AAP, Detailed Syllabus, Lecturer Handbook, Question Paper + Audit, and cohort Assignment bundles cleanly.
            </p>
            <div className="flex flex-wrap items-center justify-center gap-3 pt-1">
              <MagneticLink
                to="/signup"
                reduced={reducedMotion}
                className="inline-flex items-center gap-2 px-6 py-3.5 rounded-xl text-sm font-semibold shadow-sm"
                style={{ background: T.accent, color: T.textOnAccent }}
              >
                <span>Open CourseCraft</span>
                <ArrowRight className="w-4 h-4" aria-hidden="true" />
              </MagneticLink>
              <Link
                to="/login"
                className="cc-pressable inline-flex items-center gap-2 px-5 py-3.5 rounded-xl text-sm font-medium border"
                style={{ background: T.surfaceSunken, borderColor: T.border, color: T.text }}
              >
                Sign in to workspace
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="relative z-10 border-t py-8 px-4 sm:px-6 lg:px-8" style={{ borderColor: T.border, background: T.surface }}>
        <div className="max-w-6xl mx-auto flex flex-col sm:flex-row items-center justify-between gap-4 text-xs" style={{ color: T.textMuted }}>
          <div className="flex items-center gap-2">
            <span className="font-semibold" style={{ color: T.text }}>
              CourseCraft
            </span>
            <span>· Academic Document Workspace · Vidyalankar Institute of Technology</span>
          </div>
          <nav aria-label="Footer navigation" className="flex flex-wrap items-center gap-5">
            {NAV_LINKS.map((item) => (
              <a
                key={item.id}
                href={item.href}
                onClick={(e) => handleAnchorClick(e, item.id)}
                className="hover:underline"
                style={{ color: T.textSecondary }}
              >
                {item.label}
              </a>
            ))}
            <Link to="/login" className="hover:underline" style={{ color: T.textAccent }}>
              Log in
            </Link>
          </nav>
        </div>
      </footer>
    </div>
  );
}

export default HomeScreen;
