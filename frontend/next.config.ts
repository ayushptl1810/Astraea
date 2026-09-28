import type { NextConfig } from "next";

const nextConfig: NextConfig = {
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
      { source: "/maplibre/:path*", headers: cache },
      { source: "/media/:path*", headers: cache },
    ];
  },
};

export default nextConfig;
