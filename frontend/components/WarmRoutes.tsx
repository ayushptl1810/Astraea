"use client";

import { useEffect } from "react";

import { fetchDemoScenes } from "@/utils/demoSceneApi";

// The incident view and case files both wait on Cesium (~4 MB of JS) and the scene
// catalog, and only request them after navigation. Fetch both once the current page is
// idle so switching pages is instant; the module and the catalog are cached for the session.
export function WarmRoutes() {
  useEffect(() => {
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData) return;

    const warm = () => {
      window.CESIUM_BASE_URL = "/Cesium/";
      void import("cesium");
      void fetchDemoScenes().catch(() => {}); // the pages surface backend errors themselves
    };

    // Safari has no requestIdleCallback; a short timeout after load is close enough there.
    const hasIdle = typeof window.requestIdleCallback === "function";
    let idle = 0;
    const schedule = () => {
      idle = hasIdle ? window.requestIdleCallback(warm, { timeout: 4000 }) : window.setTimeout(warm, 2000);
    };
    if (document.readyState === "complete") schedule();
    else window.addEventListener("load", schedule, { once: true });

    return () => {
      window.removeEventListener("load", schedule);
      if (hasIdle) window.cancelIdleCallback(idle);
      else window.clearTimeout(idle);
    };
  }, []);

  return null;
}
