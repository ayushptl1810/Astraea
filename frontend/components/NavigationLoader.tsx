"use client";

import { createContext, useCallback, useContext, useLayoutEffect, useState, type ReactNode } from "react";

type NavigationLoaderContextValue = {
  start: () => void;
  finish: () => void;
};

const NavigationLoaderContext = createContext<NavigationLoaderContextValue | null>(null);

export function NavigationLoaderProvider({ children }: { children: ReactNode }) {
  const [visible, setVisible] = useState(false);

  const start = useCallback(() => setVisible(true), []);
  const finish = useCallback(() => setVisible(false), []);

  return (
    <NavigationLoaderContext.Provider value={{ start, finish }}>
      {children}
      <div className="route-loader" data-visible={visible} aria-hidden={!visible}>
        <span className="route-loader-spinner" />
      </div>
    </NavigationLoaderContext.Provider>
  );
}

export function useNavigationLoader() {
  const context = useContext(NavigationLoaderContext);
  if (!context) throw new Error("useNavigationLoader must be used within NavigationLoaderProvider");
  return context;
}

/** Drop into any route that has nothing to wait for, so the loader releases as soon as it mounts. */
export function RouteReady() {
  const { finish } = useNavigationLoader();
  useLayoutEffect(() => {
    finish();
  }, [finish]);
  return null;
}
