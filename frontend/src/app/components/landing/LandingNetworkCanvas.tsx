import { useEffect, useRef } from "react";
import { useTheme } from "../../context/ThemeContext";
import { usePrefersReducedMotion } from "../../lib/motion";

interface NodeDot {
  x: number;
  y: number;
  vx: number;
  vy: number;
  kind: "CO" | "PO" | "Topic";
  radius: number;
}

/**
 * Ambient CO / PO / Topic connected-dot canvas fixed behind the landing page.
 * Reads all strokes & fills from CSS theme tokens, caps DPR at 2, uses fewer nodes on mobile,
 * and pauses automatically when the tab is hidden or reduced-motion is enabled.
 */
export function LandingNetworkCanvas({ scrollBoost = 0 }: { scrollBoost?: number }) {
  const T = useTheme();
  const reducedMotion = usePrefersReducedMotion();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const boostRef = useRef(scrollBoost);
  boostRef.current = scrollBoost;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const styles = getComputedStyle(document.documentElement);
    const colCo = styles.getPropertyValue("--accent-color").trim() || T.accent;
    const colPo = styles.getPropertyValue("--status-success-text").trim() || T.status.success.text;
    const colTopic = styles.getPropertyValue("--status-info-text").trim() || T.status.info.text;

    let width = 0;
    let height = 0;
    let dpr = 1;
    let nodes: NodeDot[] = [];
    let rafId = 0;
    let hidden = document.hidden;

    const initNodes = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const isMobile = width < 768;
      const targetCount = isMobile ? 16 : 36;
      const kinds: Array<"CO" | "PO" | "Topic"> = ["CO", "PO", "Topic"];
      nodes = Array.from({ length: targetCount }, (_, i) => ({
        x: Math.random() * width,
        y: Math.random() * height,
        vx: (Math.random() - 0.5) * (isMobile ? 0.16 : 0.24),
        vy: (Math.random() - 0.5) * (isMobile ? 0.16 : 0.24),
        kind: kinds[i % kinds.length],
        radius: i % 3 === 0 ? 2.2 : 1.7,
      }));
    };

    const drawFrame = (moveNodes: boolean) => {
      ctx.clearRect(0, 0, width, height);
      const maxDist = width < 768 ? 115 : 150;
      const boostFactor = 1 + Math.min(0.65, boostRef.current * 0.4);
      const baseLineAlpha = (T.isDark ? 0.14 : 0.11) * boostFactor;
      const baseDotAlpha = T.isDark ? 0.42 : 0.34;

      for (let i = 0; i < nodes.length; i++) {
        const p = nodes[i];
        if (moveNodes) {
          p.x += p.vx;
          p.y += p.vy;
          if (p.x < 0 || p.x > width) p.vx *= -1;
          if (p.y < 0 || p.y > height) p.vy *= -1;
        }

        const color = p.kind === "CO" ? colCo : p.kind === "PO" ? colPo : colTopic;
        ctx.globalAlpha = baseDotAlpha;
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2);
        ctx.fill();

        for (let j = i + 1; j < nodes.length; j++) {
          const q = nodes[j];
          const dx = p.x - q.x;
          const dy = p.y - q.y;
          const dist = Math.hypot(dx, dy);
          if (dist < maxDist) {
            ctx.globalAlpha = baseLineAlpha * (1 - dist / maxDist);
            ctx.strokeStyle = colCo;
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(p.x, p.y);
            ctx.lineTo(q.x, q.y);
            ctx.stroke();
          }
        }
      }
      ctx.globalAlpha = 1;
    };

    const loop = () => {
      if (hidden || reducedMotion) return;
      drawFrame(true);
      rafId = requestAnimationFrame(loop);
    };

    const onVisibility = () => {
      hidden = document.hidden;
      if (!hidden && !reducedMotion) {
        cancelAnimationFrame(rafId);
        rafId = requestAnimationFrame(loop);
      } else {
        cancelAnimationFrame(rafId);
      }
    };

    const onResize = () => {
      initNodes();
      drawFrame(false);
    };

    initNodes();
    drawFrame(false);
    if (!reducedMotion) {
      rafId = requestAnimationFrame(loop);
    }

    window.addEventListener("resize", onResize, { passive: true });
    document.addEventListener("visibilitychange", onVisibility);

    return () => {
      cancelAnimationFrame(rafId);
      window.removeEventListener("resize", onResize);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [T.isDark, T.accent, T.status.success.text, T.status.info.text, reducedMotion]);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className="pointer-events-none"
      style={{
        position: "fixed",
        inset: 0,
        width: "100vw",
        height: "100vh",
        zIndex: 0,
      }}
    />
  );
}
