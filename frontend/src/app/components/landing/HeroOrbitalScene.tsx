import { useEffect, useRef, useState } from "react";
import {
  BookOpen,
  BookOpenCheck,
  CheckCircle2,
  ClipboardList,
  FileCheck,
  FileQuestion,
  FileSpreadsheet,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import { useTheme } from "../../context/ThemeContext";
import { usePrefersReducedMotion } from "../../lib/motion";

export type OrbitDocNode = {
  id: string;
  shortLabel: string;
  title: string;
  subtitle: string;
  coTag: string;
};

export const ORBIT_DOCS: OrbitDocNode[] = [
  {
    id: "aap",
    shortLabel: "AAP.docx",
    title: "Academic Admin Plan",
    subtitle: "12 institutional sections · CO–PO matrix · verified refs",
    coTag: "12 Sections",
  },
  {
    id: "syllabus",
    shortLabel: "Detailed Syllabus",
    title: "Detailed Syllabus",
    subtitle: "Confirmed L/T/P hours, credits, LO–PI chain & practicals",
    coTag: "LO → PI Chain",
  },
  {
    id: "handbook",
    shortLabel: "Lecturer Handbook",
    title: "Lecturer Handbook",
    subtitle: "Session pacing, classroom guides & private study plan",
    coTag: "Session Plan",
  },
  {
    id: "audit",
    shortLabel: "Question Paper Audit",
    title: "Question Paper Audit",
    subtitle: "Parts A1/A2/B Bloom & module weightage compliance",
    coTag: "Bloom L1–L6",
  },
  {
    id: "qp",
    shortLabel: "Question Paper",
    title: "Question Paper",
    subtitle: "MSE/ESE paper formatted & synchronized with Audit",
    coTag: "MSE / ESE",
  },
  {
    id: "studio",
    shortLabel: "Question Paper Studio",
    title: "Question Paper Studio",
    subtitle: "Custom paper + audit · theory, numerical, derivation, real-world, application, thought-provoking",
    coTag: "6 Styles",
  },
  {
    id: "assignments",
    shortLabel: "Personalised Assignments",
    title: "Personalised Assignments",
    subtitle: "Unique version per student · sheet (Word), student files (ZIP), & Excel table",
    coTag: "Per-Student",
  },
];

const STATIC_ICONS = [
  FileSpreadsheet,
  BookOpenCheck,
  BookOpen,
  FileCheck,
  FileQuestion,
  SlidersHorizontal,
  ClipboardList,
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
  const frameRef = useRef<HTMLDivElement>(null);
  const canvasHostRef = useRef<HTMLDivElement>(null);

  const [inView, setInView] = useState(false);
  const [webglReady, setWebglReady] = useState(false);
  const [hoveredDoc, setHoveredDoc] = useState<(OrbitDocNode & { x: number; y: number }) | null>(null);
  const [selectedStaticId, setSelectedStaticId] = useState<string>(ORBIT_DOCS[0].id);

  // Detect hero visibility so Three.js only loads when hero is onscreen
  useEffect(() => {
    const el = wrapperRef.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }
    const obs = new IntersectionObserver(
      (entries) => setInView(entries.some((e) => e.isIntersecting)),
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
      const camera = new THREE.PerspectiveCamera(44, 1, 0.1, 100);
      camera.position.set(0, 0, 8.2);

      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
      renderer.domElement.style.display = "block";
      renderer.domElement.style.width = "100%";
      renderer.domElement.style.height = "100%";
      host.appendChild(renderer.domElement);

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
        new THREE.SpriteMaterial({
          map: makeGlowTex(accentColor, T.isDark ? 0.78 : 0.42),
          transparent: true,
          blending: blendMode,
          depthWrite: false,
        })
      );
      innerGlow.scale.set(2.3, 2.3, 1);
      group.add(innerGlow);

      const outerGlow = new THREE.Sprite(
        new THREE.SpriteMaterial({
          map: makeGlowTex(secondaryColor, T.isDark ? 0.42 : 0.2),
          transparent: true,
          blending: blendMode,
          depthWrite: false,
        })
      );
      outerGlow.scale.set(3.8, 3.8, 1);
      group.add(outerGlow);

      // Central Syllabus Core crystal + radiating spikes (smaller radius so ring clears cleanly)
      const coreMesh = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.32, 1),
        new THREE.MeshBasicMaterial({ color: accentColor, transparent: true, opacity: 0.96 })
      );
      group.add(coreMesh);

      const coreWire = new THREE.Mesh(
        new THREE.IcosahedronGeometry(0.44, 0),
        new THREE.MeshBasicMaterial({ color: secondaryColor, wireframe: true, transparent: true, opacity: 0.6 })
      );
      group.add(coreWire);

      const spikeGroup = new THREE.Group();
      const dirs = new THREE.IcosahedronGeometry(1, 0).attributes.position;
      for (let i = 0; i < dirs.count; i += 3) {
        const dir = new THREE.Vector3(dirs.getX(i), dirs.getY(i), dirs.getZ(i)).normalize();
        const len = 0.65 + (i % 4) * 0.1;
        const cone = new THREE.Mesh(
          new THREE.ConeGeometry(0.036, len, 6),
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

      // Centered elliptical orbit rings matched to card orbits
      const outerRing = new THREE.Mesh(
        new THREE.TorusGeometry(1, 0.01, 8, 96),
        new THREE.MeshBasicMaterial({
          color: accentColor,
          transparent: true,
          opacity: T.isDark ? 0.3 : 0.25,
        })
      );
      group.add(outerRing);

      const innerRing = new THREE.Mesh(
        new THREE.TorusGeometry(0.58, 0.008, 8, 72),
        new THREE.MeshBasicMaterial({
          color: successColor,
          transparent: true,
          opacity: T.isDark ? 0.28 : 0.22,
        })
      );
      innerRing.rotation.x = 0.42;
      innerRing.rotation.y = -0.3;
      group.add(innerRing);

      // Subtle background particle shell scaled safely inside view
      const pCount = 90;
      const pPos = new Float32Array(pCount * 3);
      for (let i = 0; i < pCount; i++) {
        const r = 1.6 + ((i * 37) % 100) / 80;
        const theta = (i * 2.399) % (Math.PI * 2);
        const phi = Math.acos(1 - (2 * (i + 0.5)) / pCount);
        pPos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
        pPos[i * 3 + 1] = r * Math.sin(phi) * Math.sin(theta) * 0.72;
        pPos[i * 3 + 2] = r * Math.cos(phi) * 0.5;
      }
      const pGeo = new THREE.BufferGeometry();
      pGeo.setAttribute("position", new THREE.BufferAttribute(pPos, 3));
      const pts = new THREE.Points(
        pGeo,
        new THREE.PointsMaterial({ color: accentColor, size: 0.04, transparent: true, opacity: T.isDark ? 0.4 : 0.3 })
      );
      group.add(pts);

      // Build crisp sprite cards wide enough for longest label ("Personalised Assignments")
      const makeDocSpriteTexture = (doc: OrbitDocNode, idx: number) => {
        const cv = document.createElement("canvas");
        cv.width = 340;
        cv.height = 104;
        const c2 = cv.getContext("2d")!;
        const surf = styles.getPropertyValue("--surface").trim() || T.surface;
        const bdr = styles.getPropertyValue("--accent-border").trim() || T.accentBorder;
        const txt = styles.getPropertyValue("--text").trim() || T.text;
        const badgeCol = idx % 2 === 0 ? accentColor : successColor;

        c2.fillStyle = surf;
        c2.beginPath();
        c2.roundRect(4, 4, 332, 96, 18);
        c2.fill();
        c2.lineWidth = 3;
        c2.strokeStyle = bdr;
        c2.stroke();

        c2.fillStyle = badgeCol.getStyle();
        c2.beginPath();
        c2.arc(28, 36, 8, 0, Math.PI * 2);
        c2.fill();

        c2.fillStyle = txt;
        c2.font = "700 20px Inter, system-ui, sans-serif";
        c2.fillText(doc.shortLabel, 46, 43);

        c2.globalAlpha = 0.78;
        c2.font = "500 15px JetBrains Mono, monospace";
        c2.fillText(doc.coTag, 46, 75);
        c2.globalAlpha = 1;

        return new THREE.CanvasTexture(cv);
      };

      const docSprites: import("three").Sprite[] = [];
      const linePositions = new Float32Array(ORBIT_DOCS.length * 6);

      ORBIT_DOCS.forEach((doc, i) => {
        const angle = (i / ORBIT_DOCS.length) * Math.PI * 2 - Math.PI / 2;
        const sprite = new THREE.Sprite(
          new THREE.SpriteMaterial({ map: makeDocSpriteTexture(doc, i), transparent: true, depthTest: false })
        );
        sprite.renderOrder = 2;
        sprite.userData = { doc, angle, baseOpacity: 0.94 };
        group.add(sprite);
        docSprites.push(sprite);
      });

      const linkGeo = new THREE.BufferGeometry();
      linkGeo.setAttribute("position", new THREE.BufferAttribute(linePositions, 3));
      const linkMat = new THREE.LineBasicMaterial({
        color: accentColor,
        transparent: true,
        opacity: T.isDark ? 0.34 : 0.28,
      });
      const linkLines = new THREE.LineSegments(linkGeo, linkMat);
      group.add(linkLines);

      // Layout metrics updated dynamically from ResizeObserver + camera frustum
      const layoutState = {
        w: 446,
        h: 370,
        rx: 1.9,
        ry: 1.6,
        spriteW: 1.48,
        spriteH: 0.45,
      };

      const syncSize = () => {
        if (!renderer) return;
        const w = Math.max(260, host.clientWidth);
        const h = Math.max(240, host.clientHeight);
        renderer.setSize(w, h, false);
        camera.aspect = w / h;
        camera.updateProjectionMatrix();

        // Compute visible half-extents at z=0 and derive centered orbit + sprite scale with guaranteed margin
        const halfH = camera.position.z * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
        const halfW = halfH * camera.aspect;

        const baseSw = Math.min(1.56, Math.max(1.12, halfW * 0.44));
        const baseSh = baseSw * (104 / 340);

        // Leave margin >= half sprite size + 0.35 world units for bounded mouse parallax
        const safeRx = Math.max(1.05, halfW - baseSw * 0.62 - 0.32);
        const safeRy = Math.max(1.05, halfH - baseSh * 0.72 - 0.28);

        layoutState.w = w;
        layoutState.h = h;
        layoutState.rx = safeRx;
        layoutState.ry = safeRy;
        layoutState.spriteW = baseSw;
        layoutState.spriteH = baseSh;

        outerRing.scale.set(safeRx, safeRy, 1);
        innerRing.scale.set(safeRx * 0.65, safeRy * 0.65, 1);
      };

      const raycaster = new THREE.Raycaster();
      const mouseNDC = new THREE.Vector2(10, 10);
      let targetRotX = 0;
      let targetRotY = 0;
      let curRotX = 0;
      let curRotY = 0;
      let hoveredSprite: import("three").Sprite | null = null;

      // Limit parallax angles to +/- 0.11 rad so outer cards & core stay well inside frame
      const onPointerMove = (e: PointerEvent) => {
        const rect = host.getBoundingClientRect();
        const nx = ((e.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
        const ny = -(((e.clientY - rect.top) / Math.max(1, rect.height)) * 2 - 1);
        mouseNDC.set(nx, ny);
        targetRotY = Math.max(-1, Math.min(1, nx)) * 0.11;
        targetRotX = Math.max(-1, Math.min(1, -ny)) * 0.08;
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

      const originVec = new THREE.Vector3(0, 0, 0);

      const animate = () => {
        if (cancelled) return;
        if (!document.hidden) {
          const t = clock.getElapsedTime();
          coreMesh.rotation.y += 0.008;
          coreWire.rotation.y -= 0.006;
          spikeGroup.rotation.y -= 0.003;
          outerRing.rotation.z += 0.0014;
          innerRing.rotation.z -= 0.0018;

          // Update smooth camera parallax
          curRotX += (targetRotX - curRotX) * 0.08;
          curRotY += (targetRotY - curRotY) * 0.08;
          camera.position.x = Math.sin(curRotY) * 8.2;
          camera.position.z = Math.cos(curRotY) * 8.2 * Math.cos(curRotX);
          camera.position.y = Math.sin(curRotX) * 2.2;
          camera.lookAt(0, 0, 0);
          camera.updateMatrixWorld();

          // Position cards evenly around an unobstructed XY ellipse with subtle Z wobble
          const posAttr = linkGeo.getAttribute("position") as import("three").BufferAttribute;
          docSprites.forEach((sp, idx) => {
            const ang = sp.userData.angle + t * 0.14;
            const nx = Math.cos(ang) * layoutState.rx;
            const ny = Math.sin(ang) * layoutState.ry;
            const nz = Math.sin(ang + idx) * 0.25;
            sp.position.set(nx, ny, nz);
            posAttr.setXYZ(idx * 2, 0, 0, 0);
            posAttr.setXYZ(idx * 2 + 1, nx, ny, nz);
          });
          posAttr.needsUpdate = true;

          raycaster.setFromCamera(mouseNDC, camera);
          const hits = raycaster.intersectObjects(docSprites);
          const activeHit = hits.length > 0 ? (hits[0].object as import("three").Sprite) : null;
          hoveredSprite = activeHit;

          docSprites.forEach((sp) => {
            const isHov = sp === hoveredSprite;
            sp.renderOrder = isHov ? 10 : 2;
            const mat = sp.material as import("three").SpriteMaterial;
            mat.opacity = hoveredSprite ? (isHov ? 1.0 : 0.52) : 0.96;
            const scaleMul = isHov ? 1.16 : 1.0;
            sp.scale.set(layoutState.spriteW * scaleMul, layoutState.spriteH * scaleMul, 1);
          });

          if (hoveredSprite) {
            const projected = hoveredSprite.position.clone().project(camera);
            const px = Math.max(96, Math.min(layoutState.w - 96, (projected.x * 0.5 + 0.5) * layoutState.w));
            const py = Math.max(30, Math.min(layoutState.h - 48, (-projected.y * 0.5 + 0.5) * layoutState.h - 24));
            setHoveredDoc({ ...(hoveredSprite.userData.doc as OrbitDocNode), x: px, y: py });
          } else {
            setHoveredDoc(null);
          }

          renderer?.render(scene, camera);

          // Expose deterministic projected core & card bounds for QA verification
          if (frameRef.current) {
            const coreProj = originVec.clone().project(camera);
            const corePx = Math.round((coreProj.x * 0.5 + 0.5) * layoutState.w);
            const corePy = Math.round((-coreProj.y * 0.5 + 0.5) * layoutState.h);
            const cardBoxes = docSprites.map((sp) => {
              const p = sp.position.clone().project(camera);
              const cx = (p.x * 0.5 + 0.5) * layoutState.w;
              const cy = (-p.y * 0.5 + 0.5) * layoutState.h;
              const halfHWorld = camera.position.z * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2));
              const pxPerUnit = layoutState.h / (2 * halfHWorld);
              const bw = sp.scale.x * pxPerUnit;
              const bh = sp.scale.y * pxPerUnit;
              return {
                id: (sp.userData.doc as OrbitDocNode).id,
                cx: Math.round(cx),
                cy: Math.round(cy),
                left: Math.round(cx - bw / 2),
                right: Math.round(cx + bw / 2),
                top: Math.round(cy - bh / 2),
                bottom: Math.round(cy + bh / 2),
              };
            });
            frameRef.current.dataset.heroTelemetry = JSON.stringify({
              mode: "webgl",
              frameW: layoutState.w,
              frameH: layoutState.h,
              coreX: corePx,
              coreY: corePy,
              cards: cardBoxes,
            });
          }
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

  // Evenly distribute 7 nodes around a centered radial ellipse keeping all chips inside bounds and non-overlapping from 320px+
  const radialCoords = ORBIT_DOCS.map((doc, i) => {
    const theta = (i / ORBIT_DOCS.length) * Math.PI * 2 - Math.PI / 2;
    const isBottomPair = i === 3 || i === 4;
    const pctX = i === 3 ? 73 : i === 4 ? 27 : Math.round(50 + Math.cos(theta) * 27);
    const pctY = isBottomPair ? 84 : Math.round(50 + Math.sin(theta) * 35);
    const svgX = i === 3 ? 278 : i === 4 ? 122 : Math.round(200 + Math.cos(theta) * 108);
    const svgY = isBottomPair ? 216 : Math.round(130 + Math.sin(theta) * 86);
    return { doc, pctX, pctY, svgX, svgY };
  });

  return (
    <div
      ref={wrapperRef}
      role="region"
      aria-label={`Interactive syllabus core connected to ${ORBIT_DOCS.length} CourseCraft deliverables`}
      className="w-full mx-auto rounded-2xl border overflow-hidden flex flex-col"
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
      <div ref={frameRef} className="relative h-[380px] sm:h-[400px] w-full overflow-hidden">
        {/* Accessible SVG / Interactive Static Fallback */}
        <div
          className="absolute inset-0 p-3 sm:p-4 flex flex-col justify-between"
          style={{
            opacity: webglReady ? 0 : 1,
            pointerEvents: webglReady ? "none" : "auto",
            transition: "opacity 220ms ease",
          }}
        >
          <div className="relative flex-1 w-full">
            <svg
              viewBox="0 0 400 260"
              className="w-full h-full block"
              role="img"
              aria-label={`Central Syllabus Hub connected to ${ORBIT_DOCS.length} CourseCraft templates`}
            >
              <ellipse cx="200" cy="130" rx="104" ry="86" fill="none" stroke={T.border} strokeDasharray="4 4" />
              <circle cx="200" cy="130" r="44" fill="none" stroke={T.accentBorder} />
              {radialCoords.map(({ doc, svgX, svgY }) => (
                <line
                  key={doc.id}
                  x1="200"
                  y1="130"
                  x2={svgX}
                  y2={svgY}
                  stroke={doc.id === selectedStaticId ? T.accent : T.border}
                  strokeWidth={doc.id === selectedStaticId ? 2 : 1.2}
                />
              ))}
              <circle cx="200" cy="130" r="24" fill={T.accent} />
              <text x="200" y="127" textAnchor="middle" fontSize="9" fontWeight="700" fill={T.textOnAccent}>
                SYLLABUS
              </text>
              <text x="200" y="138" textAnchor="middle" fontSize="7.5" fill={T.textOnAccent}>
                CORE PDF
              </text>
            </svg>

            {/* Radial orbital chips centered symmetrically around the core */}
            {radialCoords.map(({ doc, pctX, pctY }, idx) => {
              const Icon = STATIC_ICONS[idx % STATIC_ICONS.length];
              const isSel = doc.id === selectedStaticId;
              return (
                <button
                  key={doc.id}
                  type="button"
                  data-orbit-card={doc.id}
                  onClick={() => setSelectedStaticId(doc.id)}
                  aria-pressed={isSel}
                  className="absolute -translate-x-1/2 -translate-y-1/2 inline-flex items-center gap-1 px-2 py-1 rounded-lg border text-[10px] sm:text-[11px] font-medium cursor-pointer transition-colors max-w-[120px] sm:max-w-none"
                  style={{
                    left: `${pctX}%`,
                    top: `${pctY}%`,
                    background: isSel ? T.navActiveBg : T.surfaceSunken,
                    borderColor: isSel ? T.accent : T.border,
                    color: isSel ? T.textAccent : T.text,
                    zIndex: isSel ? 5 : 2,
                  }}
                >
                  <Icon className="w-3 h-3 shrink-0" aria-hidden="true" />
                  <span className="truncate">{doc.shortLabel}</span>
                </button>
              );
            })}
          </div>

          <div
            className="mt-1 px-3 py-2 rounded-lg border flex items-center justify-between gap-2 text-xs"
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
            className="absolute pointer-events-none px-3 py-2 rounded-xl border text-xs -translate-x-1/2 -translate-y-full z-20 max-w-[260px]"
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
              <Sparkles className="w-3 h-3 shrink-0" style={{ color: T.accent }} aria-hidden="true" />
              <span>{hoveredDoc.title}</span>
            </div>
            <div className="text-[11px] leading-snug" style={{ color: T.textSecondary }}>
              {hoveredDoc.subtitle}
            </div>
          </div>
        )}
      </div>

      {/* Dynamic footer caption derived from ORBIT_DOCS.length */}
      <div
        className="px-4 py-2 border-t flex items-center justify-between text-xs"
        style={{ background: T.surfaceSunken, borderColor: T.border, color: T.textMuted }}
      >
        <span>{webglReady ? "Move pointer to tilt · Hover cards to inspect" : "Select a node to inspect template role"}</span>
        <span className="font-mono font-semibold" style={{ color: T.textAccent }}>
          {ORBIT_DOCS.length} outputs · 1 source
        </span>
      </div>
    </div>
  );
}
