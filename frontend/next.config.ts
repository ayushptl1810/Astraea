import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Cesium's worker/assets are copied into public/Cesium by the
  // predev/prebuild npm scripts (see package.json), not here — Vercel
  // snapshots public/ before webpack runs, so a webpack-time copy never
  // makes it into the deployed output.
  turbopack: {},
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "images.unsplash.com",
      },
    ],
  },
  // public/ files default to max-age=0; these don't change between deploys.
  async headers() {
    const cache = [{ key: "Cache-Control", value: "public, max-age=86400, stale-while-revalidate=604800" }];
    return [
      { source: "/Cesium/:path*", headers: cache },
      { source: "/media/:path*", headers: cache },
    ];
  },
};

export default nextConfig;
