"use client";

import type { Application } from "@splinetool/runtime";
import { useEffect, useRef, useState } from "react";

// One full Earth turn every 90 s, driven here so it loops forever with no seam.
const SPIN_RAD_PER_MS = (Math.PI * 2) / 90_000;

export function HeroScene({ scene }: { scene: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const canvas = canvasRef.current;

    // Reduced-motion users keep the static poster and never load the runtime.
    if (!canvas || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      return;
    }

    let app: Application | null = null;
    let earth: ReturnType<Application["findObjectByName"]>;
    let visible = true;
    let disposed = false;
    let frame = 0;
    let last = 0;

    const spin = (now: number) => {
      if (earth && last) {
        earth.rotation.y += (now - last) * SPIN_RAD_PER_MS;
      }
      last = now;
      frame = requestAnimationFrame(spin);
    };

    const resume = () => {
      app?.play();
      if (earth && !frame) {
        last = 0;
        frame = requestAnimationFrame(spin);
      }
    };

    const pause = () => {
      app?.stop();
      cancelAnimationFrame(frame);
      frame = 0;
    };

    // Stop rendering (and spinning) while the hero is off-screen.
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.isIntersecting;
      if (visible) {
        resume();
      } else {
        pause();
      }
    });
    observer.observe(canvas);

    // Fetch the runtime after the page is idle so the heading and poster paint first.
    const start = async () => {
      const { Application } = await import("@splinetool/runtime");
      if (disposed) {
        return;
      }

      app = new Application(canvas, { renderer: "webgl", htmlContentMode: "none" });
      await app.load(scene);
      if (disposed) {
        return;
      }

      earth = app.findObjectByName("Earth");
      if (visible) {
        resume();
      } else {
        pause();
      }
      setLoaded(true);
    };

    let cancelIdle: () => void;
    if ("requestIdleCallback" in window) {
      const id = window.requestIdleCallback(() => void start(), { timeout: 1500 });
      cancelIdle = () => window.cancelIdleCallback(id);
    } else {
      const id = setTimeout(() => void start(), 300);
      cancelIdle = () => clearTimeout(id);
    }

    return () => {
      disposed = true;
      observer.disconnect();
      cancelIdle();
      cancelAnimationFrame(frame);
      app?.dispose();
    };
  }, [scene]);

  return (
    <div className="hero-scene" data-loaded={loaded || undefined} aria-hidden="true">
      <canvas ref={canvasRef} />
    </div>
  );
}
