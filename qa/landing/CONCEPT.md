# CourseCraft Landing Page Redesign — Concept & Motion Specification

## 1. Visual Language & Tokens (Preserved)
- **Zero theme changes:** All surfaces, borders, text inks, accents, and semantic statuses read exclusively from CourseCraft's existing theme tokens (`ThemeContext.tsx` `useTheme()`, `theme.css`, `tokens.css`) in both Light (`#F8FAFC` / `#FFFFFF` / `#4F46E5`) and Dark Navy (`#080920` / `#10122A` / `#6366F1` / `#818CF8`) modes.
- **Typography:** Preserves existing `'Inter'` body/UI and `'JetBrains Mono'` technical code/metrics font families.
- **Motion Contract:** Shares `MOTION_DURATION` (`150–600ms`), `MOTION_EASE.out` (`cubic-bezier(0.22, 1, 0.36, 1)`), and `usePrefersReducedMotion()` from `src/app/lib/motion.ts`. Under `prefers-reduced-motion: reduce`, parallax, cursor trails, orbit motion, canvas drifting, and typewriter/looping mini-animations are disabled; transitions collapse to fast fades, and all content remains readable without animation.

---

## 2. Portfolio Reference Techniques Adapted to CourseCraft

| Technique in `kirtana-portfolio-full.html` | CourseCraft Adaptation |
|---|---|
| Boot-sequence loader (`bootFill`, `%` counter, typed steps) | Optional ~1.2s session-once intro (`sessionStorage` flag `coursecraft_boot_seen`): *"Reading syllabus… mapping outcomes… assembling documents… ready"*, with an instant **Skip intro** button & Escape support, never blocking repeat visits or `reducedMotion`. |
| `#netcanvas` connected-dot background | Full-viewport fixed `CO–PO–Topic` canvas mesh tinted with `var(--accent-color)` / status accent RGB derived via `getComputedStyle`. Lines subtly brighten when scrolled sections approach viewport center; pauses off-screen / `document.hidden` / `reducedMotion`; lower node count on `<768px`. |
| Three.js glowing star + spikes + torus rings + orbiting sprites + hover tooltips | Dynamically imported `three` (`THREE.WebGLRenderer`, capped `devicePixelRatio <= 2`, only mounted when hero intersects and `WebGLRenderingContext` is available & desktop/capable). Radiating indigo syllabus core + glow sprites + 2 orbital rings + 5 orbiting document nodes (`AAP`, `Detailed Syllabus`, `Lecturer Handbook`, `Question Paper Audit`, `Question Paper`) connected by `CO–PO` line segments + interactive raycast hover tooltips & parallax. Static clean SVG orbital diagram fallback when WebGL is unavailable, mobile/low-power, or `reducedMotion`. |
| Floating blurred nav pill + scroll-spy | Sticky floating frosted glass pill (`backdrop-blur-md`) with `IntersectionObserver` scroll-spy across `#hero`, `#how-it-works`, `#documents`, `#roles`, `#trust`, plus theme switcher, "Open CourseCraft" / "Log in" CTA, and mobile drawer menu (body scroll-locked cleanly only while open). |
| Vertical scroll narrative | Scroll-drawn SVG connector (`stroke-dashoffset` driven by viewport scroll progress) linking 7 clear pipeline steps, each with its own lightweight looping mini-widget (static snapshot when reduced-motion is enabled). |
| Folder-tab document switcher | Interactive folder-tab bar switching across the 5 submission-ready documents with smooth cross-fade preview & real structural section contents. |
| Spotlight hover & magnetic CTA | Pointer-tracking radial gradient spotlight inside Faculty & Cluster Mentor cards + subtle cursor-pull magnetic CTA at closing section (0 displacement under reduced-motion). |

---

## 3. Section-by-Section Content & Motion Map

### (Optional) Session-Once Intro Overlay
- Shown at most once per browser session on first visit when motion is enabled.
- Steps (1.2s total): `> Reading syllabus PDF...`, `> Mapping COs -> LOs -> POs...`, `> Verifying references & assembling DOCX...`, `[ ready ]`.
- Includes visible `Skip intro ->` button; never blocks underlying DOM semantics.

### a) Floating Nav Pill (`<header>`)
- Brand crest + `"CourseCraft"`, scroll-spy links (`Pipeline`, `Documents`, `Roles`, `Quality`), Light/Dark toggle, `"Log in"`, `"Open CourseCraft"` primary CTA, and accessible mobile menu drawer.

### b) Hero (`#hero`)
- **Left column:**
  - Eyebrow badge: `"Academic Document Workspace · Vidyalankar Institute of Technology"`
  - Word-by-word reveal headline: `"One syllabus in. Five verified documents out."`
  - Rotating document type line (`AAP`, `Detailed Syllabus`, `Lecturer Handbook`, `Question Paper Audit`, `Question Paper`) cycling every `2.4s` (first item static under reduced-motion).
  - Concise subtitle explaining deterministic mapping, link verification, Cluster Mentor sign-off, and official Word bundle exports.
  - Primary CTA `"Open CourseCraft"` (`/signup` or `/dashboard`) + secondary CTA `"Explore pipeline"` (`#how-it-works`).
- **Right column:**
  - Windowed interactive **Syllabus-to-Documents Core Canvas**: dynamically loaded Three.js 3D orbital star core connected to the 5 document cards (`AAP`, `Syllabus`, `Handbook`, `QP Audit`, `Question Paper`) with raycast hover tooltips + gentle pointer parallax, falling back seamlessly to an accessible vector diagram on no-WebGL, mobile, or reduced-motion.

### c) Background CO–PO Canvas (`CO–PO Network`)
- Fixed low-contrast HTML5 `<canvas>` (`pointer-events: none`, `z-0`, `aria-hidden="true"`), node categories styled as `CO`, `PO`, and `Topic` dots synced to theme colors; pauses cleanly on `visibilitychange` (`document.hidden`).

### d) "How it works" Scroll Story (`#how-it-works`)
- 7 pipeline steps aligned along an SVG line that draws cleanly down the spine (`stroke-dashoffset` tied to scroll):
  1. **Upload syllabus** — Animated file-drop chip (`Syllabus.pdf` parsed into modules & hours)
  2. **Scan the programme structure** — L/T/P hour & MSE/ESE credit parser counter (`Sample`)
  3. **Agents draft each section** — Typed markdown/JSON draft lines preview
  4. **Map CO → LO → PO/PSO** — Mini `4×6` CO–PO heatmap filling cells sequentially (`4/36`)
  5. **Verify references & links** — Animated HTTP `200 OK` + title confirmation tick
  6. **Review with cluster mentor** — Live mentor comment bubble toggling status chip
  7. **Assemble & download** — `.docx` / `.zip` bundle checklist completion

### e) "Five documents, one upload" (`#documents`)
- Folder-style tab strip for:
  1. `AAP.docx` — 12-section Academic Administration Plan
  2. `Detailed_Syllabus.docx` — Outcomes, hours, module syllabus, CO-PO-PSO tables
  3. `Lecturer_Handbook.docx` — Session pacing, classroom activities, private study plan
  4. `Question_Paper_Audit.docx` — Parts A1/A2/B Bloom & module weightage compliance
  5. `Question_Paper.docx` — Formatted MSE/ESE question paper + synced Audit ZIP
- Tab switch cross-fades an annotated document anatomy preview (marked `"Sample"` where showing representative rows) + real deliverables checklist.

### f) "Built for faculty and mentors" (`#roles`)
- Two interactive cards with subtle radial cursor-following spotlight hover:
  - **Course Faculty:** Edit any section, configure Question Paper Studio & Assignment Generator, pass the 5-document approval gate.
  - **Cluster Mentor:** Inspect frozen versioned snapshots, score the 5-criterion rubric, leave section-anchored comments.
- Includes an interactive three-state approval flow animation: `AI generated` → `Faculty approved` → `Mentor approved`.

### g) "Trust and quality" (`#trust`)
- Live animated verification inspector (`Sample`) demonstrating CourseCraft's zero-fabrication discipline: Open Library / Crossref / OpenAlex / web URL resolution (`HTTP 200`, `title matched`, `"--"` preserved for faculty-only inputs).
- **Only truthful product counts:** `5` DOCX outputs from `1` upload, `12` structured AAP sections, `6` Bloom taxonomy audit levels (no invented testimonials, school counts, or fake usage metrics).

### h) Final CTA & Footer
- Center-aligned closing card with a subtle magnetic CTA button (`"Start with your syllabus"` -> `/signup`), secondary `"Sign in to workspace"` (`/login`), and compact footer preserving all navigation links and light/dark theme alignment.

---

## 4. Architecture & Bundle Isolation
- Route `/` in `src/app/routes.tsx` is lazy-loaded via `React.lazy(() => import("./screens/HomeScreen"))` so the landing bundle stays isolated from dashboard/studio routes.
- Landing subcomponents live under `src/app/components/landing/`:
  - `BootIntroOverlay.tsx`
  - `LandingNetworkCanvas.tsx`
  - `HeroOrbitalScene.tsx` (capability check + dynamic `import("three")` + static SVG fallback)
  - `ScrollStorySection.tsx`
  - `DocumentTabsSection.tsx`
  - `RoleSpotlightSection.tsx`
  - `TrustQualitySection.tsx`
- All ancestors keep `transform` / `will-change` unset cleanly so sticky frosted nav, mobile menu drawer, and `scroll-behavior` never trap overlays or clip scrolling.
