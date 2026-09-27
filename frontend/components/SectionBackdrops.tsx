"use client";

import dynamic from "next/dynamic";
import { useSyncExternalStore } from "react";

// Loaded client-side only so ogl stays out of the initial bundle.
const Threads = dynamic(() => import("@/components/backgrounds/Threads"), { ssr: false });
const Tide = dynamic(() => import("@/components/backgrounds/Tide"), { ssr: false });

const REDUCED = "(prefers-reduced-motion: reduce)";

function useReducedMotion() {
  return useSyncExternalStore(
    (onChange) => {
      const query = window.matchMedia(REDUCED);
      query.addEventListener("change", onChange);
      return () => query.removeEventListener("change", onChange);
    },
    () => window.matchMedia(REDUCED).matches,
    () => true, // server: render nothing until the client knows
  );
}

// The closing scene is the panel's only visual, so reduced motion gets a still frame, not nothing.
export function TideBackdrop() {
  return <Tide still={useReducedMotion()} />;
}

export function ThreadsBackdrop() {
  if (useReducedMotion()) return null;
  return (
    <div className="section-backdrop section-backdrop--threads" aria-hidden="true">
      <Threads color={[0.36, 0.62, 0.95]} amplitude={1} distance={0} />
    </div>
  );
}
