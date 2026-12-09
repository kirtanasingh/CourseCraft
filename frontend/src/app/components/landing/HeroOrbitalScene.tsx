import { useEffect, useRef, useState } from "react";
import { BookOpen, BookOpenCheck, CheckCircle2, FileCheck, FileQuestion, FileSpreadsheet, Sparkles } from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { usePrefersReducedMotion } from "../../lib/motion";

export type OrbitDocNode = {
  id: string;
  shortLabel: string;
  title: string;
  subtitle: string;
  coTag: string;
};

const ORBIT_DOCS: OrbitDocNode[] = [
  {
    id: "aap",
    shortLabel: "AAP.docx",
    title: "Academic Admin Plan",
    subtitle: "12 institutional sections · CO-PO matrix · verified refs",
    coTag: "CO1–CO6",
  },
  {
    id: "syllabus",
    shortLabel: "Syllabus.docx",
    title: "Detailed Syllabus",
    subtitle: "Confirmed hours, credits, LO-PI chain & practicals",
    coTag: "LO → PI",
  },
  {
    id: "handbook",
    shortLabel: "Handbook.docx",
    title: "Lecturer Handbook",
    subtitle: "Session pacing, classroom guides & private study",
    coTag: "Pedagogy",
  },
  {
    id: "audit",
    shortLabel: "QP_Audit.docx",
    title: "Question Paper Audit",
    subtitle: "Parts A1/A2/B Bloom & module weightage checks",
    coTag: "Bloom L1–L6",
  },
  {
    id: "qp",
    shortLabel: "Paper.docx",
    title: "Question Paper",
    subtitle: "MSE/ESE paper formatted & synchronized with Audit",
    coTag: "Verified",
  },
];

function checkWebGLCapability(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const params = new URLSearchParams(window.location.search);
    if (params.get("nowebgl") === "1") return false;
    if (window.innerWidth < 768) return false;
    const canvas = document.createElement("canvas");
    const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
    return Boolean(gl);
  } catch {
    return false;
  }
}

export function HeroOrbitalScene() {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const wrapperRef = useRef<HTMLDivElement>(null);
  const canvasHostRef = useRef<HTMLDivElement>(null);

  const [inView, setInView] = useState(false);
  const [webglReady, setWebglReady] = useState(false);
  const [hoveredDoc, setHoveredDoc] = useState<(OrbitDocNode & { x: number; y: number }) | null>(null);
  const [selectedStaticId, setSelectedStaticId] = useState<string>("aap");

  // Detect hero visibility so Three.js only loads when hero is onscreen
  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const obs = new IntersectionObserver(
      (entries) => {
        setInView(entries.some((e) => e.isIntersecting));
      },
      { threshold: 0.08 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  // Dynamically load Three.js ONLY on capable desktop browsers when in view & motion allowed
  useEffect(() => {
    if (!inView || reducedMotion || !checkWebGLCapability()) {
      setWebglReady(false);
      return;
    }

    let cancelled = false;
    let rafId = 0;
    let renderer: import("three").WebGLRenderer | null = null;
    let ro: ResizeObserver | null = null;
    let cleanupEvents: (() => void) | null = null;

    (async () => {
      const THREE = await import("three");
      if (cancelled || !canvasHostRef.current) return;

      const host = canvasHostRef.current;
      host.innerHTML = "";

      const scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(46, 1, 0.1, 100);
      camera.position.set(0, 0, 7.2);

      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      host.appendChild(renderer.domElement);

      const syncSize = () => {
        if (!renderer) return;
        const w = Math.max(240, host.clientWidth);
        const h = Math.max(220, host.clientHeight);
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
      };

      const styles = getComputedStyle(document.documentElement);
      const accentColor = new THREE.Color(styles.getPropertyValue("--accent-color").trim() || T.accent);
      const secondaryColor = new THREE.Color(styles.getPropertyValue("--status-info-text").trim() || T.status.info.text);
      const successColor = new THREE.Color(styles.getPropertyValue("--status-success-text").trim() || T.status.success.text);

      const group = new THREE.Group();
      scene.add(group);

      // Programmatic radial glow sprite without literal rgba()/hex strings
      const makeGlowTex = (c: import("three").Color, peakAlpha: number) => {
        const size = 128;
        const cv = document.createElement("canvas");
        cv.width = cv.height = size;
        const ctx = cv.getContext("2d")!;
        const imgData = ctx.createImageData(size, size);
        const rByte = Math.round(c.r * 255);
        const gByte = Math.round(c.g * 255);
        const bByte = Math.round(c.b * 255);
        const half = size / 2;
        for (let py = 0; py < size; py++) {
          for (let px = 0; px < size; px++) {
            const dist = Math.hypot(px - half, py - half) / half;
            const falloff = Math.max(0, 1 - dist);
            const alpha = Math.round(Math.pow(falloff, 2.1) * peakAlpha * 255);
            const idx = (py * size + px) * 4;
            imgData.data[idx] = rByte;
            imgData.data[idx + 1] = gByte;
            imgData.data[idx + 2] = bByte;
            imgData.data[idx + 3] = alpha;
          }
        }
        ctx.putImageData(imgData, 0, 0);
        return new THREE.CanvasTexture(cv);
      };

      const blendMode = T.isDark ? THREE.AdditiveBlending : THREE.NormalBlending;
      const innerGlow = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: makeGlowTex(accentColor, T.isDark ? 0.82 : 0.45), transparent: true, blending: blendMode, depthWrite: false })
      );
      innerGlow.scale.set(2.9, 2.9, 1);
      group.add(innerGlow);

      const outerGlow = new THREE.Sprite(
        new THREE.SpriteMaterial({ map: makeGlowTex(secondaryColor, T.isDark ? 0.45 : 0.22), transparent: true, blending: blendMode, depthWrite: false })
      );
      outerGlow.scale.set(4.8, 4.8, 1);
      group.add(outerGlow);

      // Central Syllabus Core crystal + radiating knowledge spikes
      const coreMesh = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.42, 1),
        new THREE.MeshBasicMaterial({ color: accentColor, wireframe: false, transparent: true, opacity: 0.94 })
      );
      group.add(coreMesh);

      const coreWire = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.56, 0),
        new THREE.MeshBasicMaterial({ color: secondaryColor, wireframe: true, transparent: true, opacity: 0.55 })
      );
      group.add(coreWire);

      const spikeGroup = new THREE.Group();
      const dirs = new THREE.IcosahedronGeometry(1, 0).attributes.position;
      for (let i = 0; i < dirs.count; i += 3) {
        const dir = new THREE.Vector3(dirs.getX(i), dirs.getY(i), dirs.getZ(i)).normalize();
        const len = 0.85 + (i % 4) * 0.14;
        const cone = new THREE.Mesh(
          new THREE.ConeGeometry(0.045, len, 6),
          new THREE.MeshBasicMaterial({
            color: accentColor.clone().lerp(secondaryColor, (i % 5) / 5),
            transparent: true,
            opacity: T.isDark ? 0.85 : 0.55,
            blending: blendMode,
            depthWrite: false,
          })
        );
        cone.position.copy(dir).multiplyScalar(len / 2);
        cone.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir);
        spikeGroup.add(cone);
      }
      group.add(spikeGroup);

      // Orbit rings
      const rings: import("three").Mesh[] = [];
      [1.85, 2.65].forEach((rad, idx) => {
        const ring = new THREE.Mesh(
          new THREE.TorusGeometry(rad, 0.012, 8, 96),
          new THREE.MeshBasicMaterial({
            color: idx === 0 ? accentColor : successColor,
            transparent: true,
            opacity: T.isDark ? 0.34 : 0.28,
          })
        );
        ring.rotation.x = idx === 0 ? 1.05 : -0.78;
        ring.rotation.y = idx === 0 ? 0.35 : -0.45;
        ring.userData.spin = idx === 0 ? 0.0022 : -0.0018;
        group.add(ring);
        rings.push(ring);
      });

      // Ambient particle shell
      const pCount = 110;
      const pPos = new Float32Array(pCount * 3);
      for (let i = 0; i < pCount; i++) {
        const r = 2.5 + ((i * 37) % 100) / 60;
        const theta = (i * 2.399) % (Math.PI * 2);
        const phi = Math.acos(1 - (2 * (i + 0.5)) / pCount);
        pPos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
        pPos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta);
        pPos[i * 3 + 2] = r * Math.cos(phi);
      }
      const pGeo = new THREE.BufferGeometry();
      pGeo.setAttribute("position", new THREE.BufferAttribute(pPos, 3));
      const pts = new THREE.Points(
        pGeo,
        new THREE.PointsMaterial({ color: accentColor, size: 0.045, transparent: true, opacity: T.isDark ? 0.45 : 0.35 })
      );
      group.add(pts);

      // 5 Document Cards rendered as clean CanvasTexture Sprites orbiting core + CO-PO link lines
      const makeDocSpriteTexture = (doc: OrbitDocNode, idx: number) => {
        const cv = document.createElement("canvas");
        cv.width = 296;
        cv.height = 112;
        const c2 = cv.getContext("2d")!;
        const surf = styles.getPropertyValue("--surface").trim() || T.surface;
        const bdr = styles.getPropertyValue("--accent-border").trim() || T.accentBorder;
        const txt = styles.getPropertyValue("--text").trim() || T.text;
        const badgeCol = idx % 2 === 0 ? accentColor : successColor;

        c2.fillStyle = surf;
        c2.beginPath();
        c2.roundRect(4, 4, 288, 104, 18);
        c2.fill();
        c2.lineWidth = 3;
        c2.strokeStyle = bdr;
        c2.stroke();

        c2.fillStyle = badgeCol.getStyle();
        c2.beginPath();
        c2.arc(32, 36, 9, 0, Math.PI * 2);
        c2.fill();

        c2.fillStyle = txt;
        c2.font = "700 21px Inter, system-ui, sans-serif";
        c2.fillText(doc.shortLabel, 52, 44);

        c2.globalAlpha = 0.78;
        c2.font = "500 16px JetBrains Mono, monospace";
        c2.fillText(doc.coTag, 52, 78);
        c2.globalAlpha = 1;

        return new THREE.CanvasTexture(cv);
      };

      const docSprites: import("three").Sprite[] = [];
      const linePositions: number[] = [];

      ORBIT_DOCS.forEach((doc, i) => {
        const angle = (i / ORBIT_DOCS.length) * Math.PI * 2;
        const radius = i % 2 === 0 ? 2.45 : 2.1;
        const yOff = Math.sin(angle * 2) * 0.65;
        const pos = new THREE.Vector3(Math.cos(angle) * radius, yOff, Math.sin(angle) * radius * 0.72);
        const sprite = new THREE.Sprite(
          new THREE.SpriteMaterial({ map: makeDocSpriteTexture(doc, i), transparent: true })
        );
        sprite.position.copy(pos);
        sprite.scale.set(1.74, 0.66, 1);
        sprite.userData = { doc, basePos: pos.clone(), angle, radius, baseScaleX: 1.74, baseScaleY: 0.66 };
        group.add(sprite);
        docSprites.push(sprite);
        linePositions.push(0, 0, 0, pos.x, pos.y, pos.z);
      });

      // Dynamic lines updated each frame connecting core -> doc sprites
      const linkGeo = new THREE.BufferGeometry();
      linkGeo.setAttribute("position", new THREE.Float32BufferAttribute(linePositions, 3));
      const linkMat = new THREE.LineBasicMaterial({
        color: accentColor,
        transparent: true,
        opacity: T.isDark ? 0.38 : 0.32,
      });
      const linkLines = new THREE.LineSegments(linkGeo, linkMat);
      group.add(linkLines);

      const raycaster = new THREE.Raycaster();
      const mouseNDC = new THREE.Vector2(10, 10);
      let targetRotX = 0;
      let targetRotY = 0;
      let curRotX = 0;
      let curRotY = 0;
      let hoveredSprite: import("three").Sprite | null = null;

      const onPointerMove = (e: PointerEvent) => {
        const rect = host.getBoundingClientRect();
        const nx = ((e.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
        const ny = -(((e.clientY - rect.top) / Math.max(1, rect.height)) * 2 - 1);
        mouseNDC.set(nx, ny);
        targetRotY = nx * 0.32;
        targetRotX = -ny * 0.18;
      };
      const onPointerLeave = () => {
        mouseNDC.set(10, 10);
        targetRotX = 0;
        targetRotY = 0;
        setHoveredDoc(null);
      };

      host.addEventListener("pointermove", onPointerMove, { passive: true });
      host.addEventListener("pointerleave", onPointerLeave);
      ro = new ResizeObserver(syncSize);
      ro.observe(host);
      syncSize();

      cleanupEvents = () => {
        host.removeEventListener("pointermove", onPointerMove);
        host.removeEventListener("pointerleave", onPointerLeave);
      };

      const clock = new THREE.Clock();
      setWebglReady(true);

      const animate = () => {
        if (cancelled) return;
        if (!document.hidden) {
          const t = clock.getElapsedTime();
          coreMesh.rotation.y += 0.008;
          coreWire.rotation.y -= 0.006;
          spikeGroup.rotation.y -= 0.003;
          rings.forEach((r) => {
            r.rotation.z += r.userData.spin;
          });

          const posAttr = linkGeo.getAttribute("position") as import("three").BufferAttribute;
          docSprites.forEach((sp, idx) => {
            const ang = sp.userData.angle + t * 0.18;
            const rad = sp.userData.radius;
            const nx = Math.cos(ang) * rad;
            const nz = Math.sin(ang) * rad * 0.72;
            const ny = Math.sin(ang * 2 + t * 0.6) * 0.55;
            sp.position.set(nx, ny, nz);
            posAttr.setXYZ(idx * 2 + 1, nx, ny, nz);
          });
          posAttr.needsUpdate = true;

          curRotX += (targetRotX - curRotX) * 0.06;
          curRotY += (targetRotY - curRotY) * 0.06;
          camera.position.x = Math.sin(curRotY) * 7.2;
          camera.position.z = Math.cos(curRotY) * 7.2 * Math.cos(curRotX);
          camera.position.y = Math.sin(curRotX) * 2.8;
          camera.lookAt(0, 0, 0);

          raycaster.setFromCamera(mouseNDC, camera);
          const hits = raycaster.intersectObjects(docSprites);
          if (hits.length > 0) {
            const hit = hits[0].object as import("three").Sprite;
            if (hoveredSprite && hoveredSprite !== hit) {
              hoveredSprite.scale.set(hoveredSprite.userData.baseScaleX, hoveredSprite.userData.baseScaleY, 1);
            }
            hoveredSprite = hit;
            hit.scale.set(hit.userData.baseScaleX * 1.18, hit.userData.baseScaleY * 1.18, 1);
            const projected = hit.position.clone().project(camera);
            const rect = host.getBoundingClientRect();
            const px = Math.max(84, Math.min(rect.width - 84, (projected.x * 0.5 + 0.5) * rect.width));
            const py = Math.max(24, Math.min(rect.height - 48, (-projected.y * 0.5 + 0.5) * rect.height - 26));
            setHoveredDoc({ ...(hit.userData.doc as OrbitDocNode), x: px, y: py });
          } else if (hoveredSprite) {
            hoveredSprite.scale.set(hoveredSprite.userData.baseScaleX, hoveredSprite.userData.baseScaleY, 1);
            hoveredSprite = null;
            setHoveredDoc(null);
          }

          renderer?.render(scene, camera);
        }
        rafId = requestAnimationFrame(animate);
      };
      rafId = requestAnimationFrame(animate);
    })();

    return () => {
      cancelled = true;
      cancelAnimationFrame(rafId);
      cleanupEvents?.();
      ro?.disconnect();
      if (renderer) {
        renderer.dispose();
        renderer.domElement.remove();
      }
    };
  }, [inView, reducedMotion, T.isDark, T.accent, T.accentBorder, T.surface, T.text, T.status.info.text, T.status.success.text]);

  const activeStatic = ORBIT_DOCS.find((d) => d.id === selectedStaticId) || ORBIT_DOCS[0];
  const icons = [FileSpreadsheet, BookOpenCheck, BookOpen, FileCheck, FileQuestion];

  return (
    <div
      ref={wrapperRef}
      role="region"
      aria-label="Interactive syllabus core connected to 5 CourseCraft documents"
      className="rounded-2xl border overflow-hidden flex flex-col"
      style={{
        background: T.surface,
        borderColor: T.border,
        boxShadow: "var(--shadow-lg)",
      }}
    >
      {/* Window chrome */}
      <div
        className="px-4 py-2.5 border-b flex items-center justify-between gap-2 text-xs font-mono"
        style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
      >
        <div className="flex items-center gap-1.5" aria-hidden="true">
          <span className="w-2.5 h-2.5 rounded-full" style={{ background: T.border }} />
          <span className="w-2.5 h-2.5 rounded-full" style={{ background: T.accentBorder }} />
          <span className="w-2.5 h-2.5 rounded-full" style={{ background: T.status.success.text }} />
        </div>
        <span>syllabus-core · CO–PO orbit</span>
        <span
          className="px-2 py-0.5 rounded-full text-[11px] font-sans font-semibold border"
          style={{
            background: T.status.info.bg,
            borderColor: T.status.info.border,
            color: T.status.info.text,
          }}
        >
          {webglReady ? "3D Interactive" : "Vector Hub"}
        </span>
      </div>

      {/* Viewport */}
      <div className="relative h-[340px] sm:h-[370px] w-full">
        {/* Accessible SVG / Interactive Static Fallback (visible whenever Three.js isn't mounted) */}
        <div
          className="absolute inset-0 p-5 flex flex-col justify-between"
          style={{
            opacity: webglReady ? 0 : 1,
            pointerEvents: webglReady ? "none" : "auto",
            transition: "opacity 220ms ease",
          }}
        >
          <div className="relative flex-1 flex items-center justify-center">
            <svg
              viewBox="0 0 380 230"
              className="w-full h-full max-w-[360px]"
              role="img"
              aria-label="Central Syllabus Hub connected by CO-PO edges to 5 CourseCraft document templates"
            >
              <circle cx="190" cy="115" r="78" fill="none" stroke={T.border} strokeDasharray="4 4" />
              <circle cx="190" cy="115" r="50" fill="none" stroke={T.accentBorder} />
              {[
                { x: 64, y: 42 },
                { x: 316, y: 42 },
                { x: 328, y: 122 },
                { x: 294, y: 192 },
                { x: 86, y: 192 },
              ].map((pt, i) => (
                <line
                  key={i}
                  x1="190"
                  y1="115"
                  x2={pt.x}
                  y2={pt.y}
                  stroke={ORBIT_DOCS[i].id === selectedStaticId ? T.accent : T.border}
                  strokeWidth={ORBIT_DOCS[i].id === selectedStaticId ? 2 : 1.2}
                />
              ))}
              <circle cx="190" cy="115" r="28" fill={T.accent} />
              <text x="190" y="112" textAnchor="middle" fontSize="10" fontWeight="700" fill={T.textOnAccent}>
                SYLLABUS
              </text>
              <text x="190" y="124" textAnchor="middle" fontSize="8" fill={T.textOnAccent}>
                CORE PDF
              </text>
            </svg>

            {/* Interactive orbital chips */}
            {ORBIT_DOCS.map((doc, idx) => {
              const Icon = icons[idx];
              const isSel = doc.id === selectedStaticId;
              const posClasses = [
                "top-2 left-2",
                "top-2 right-2",
                "top-1/2 -translate-y-1/2 right-1",
                "bottom-2 right-4",
                "bottom-2 left-4",
              ][idx];
              return (
                <button
                  key={doc.id}
                  type="button"
                  onClick={() => setSelectedStaticId(doc.id)}
                  aria-pressed={isSel}
                  className={`absolute ${posClasses} inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium cursor-pointer transition-colors`}
                  style={{
                    background: isSel ? T.navActiveBg : T.surfaceSunken,
                    borderColor: isSel ? T.accent : T.border,
                    color: isSel ? T.textAccent : T.text,
                  }}
                >
                  <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                  <span>{doc.shortLabel}</span>
                </button>
              );
            })}
          </div>

          <div
            className="mt-2 px-3 py-2 rounded-lg border flex items-center justify-between gap-2 text-xs"
            style={{ background: T.surfaceSunken, borderColor: T.border }}
          >
            <div className="truncate">
              <span className="font-semibold" style={{ color: T.text }}>
                {activeStatic.title}:
              </span>{" "}
              <span style={{ color: T.textSecondary }}>{activeStatic.subtitle}</span>
            </div>
            <CheckCircle2 className="w-3.5 h-3.5 shrink-0" style={{ color: T.status.success.text }} aria-hidden="true" />
          </div>
        </div>

        {/* Dynamic Three.js canvas host */}
        <div
          ref={canvasHostRef}
          className="w-full h-full cursor-grab active:cursor-grabbing"
          aria-hidden={!webglReady}
        />

        {/* Raycast hover tooltip */}
        {webglReady && hoveredDoc && (
          <div
            role="tooltip"
            className="absolute pointer-events-none px-3 py-2 rounded-xl border text-xs -translate-x-1/2 -translate-y-full"
            style={{
              left: hoveredDoc.x,
              top: hoveredDoc.y,
              background: T.tooltipBg,
              borderColor: T.accentBorder,
              color: T.text,
              boxShadow: "var(--shadow-md)",
            }}
          >
            <div className="font-semibold flex items-center gap-1.5">
              <Sparkles className="w-3 h-3" style={{ color: T.accent }} aria-hidden="true" />
              <span>{hoveredDoc.title}</span>
            </div>
            <div className="text-[11px]" style={{ color: T.textSecondary }}>
              {hoveredDoc.subtitle}
            </div>
          </div>
        )}
      </div>

      {/* Window footer */}
      <div
        className="px-4 py-2 border-t flex items-center justify-between text-xs"
        style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
      >
        <span>{webglReady ? "Move pointer to tilt · Hover cards to inspect" : "Select a node to inspect template role"}</span>
        <span className="font-mono font-semibold" style={{ color: T.textAccent }}>
          5 outputs · 1 source
        </span>
      </div>
    </div>
  );
}
