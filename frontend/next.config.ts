import type { NextConfig } from "next";
import CopyPlugin from "copy-webpack-plugin";
import path from "node:path";

const nextConfig: NextConfig = {
  // Cesium's worker/assets copy is configured below through Webpack.
  // Keep an explicit Turbopack config so direct Next.js commands do not
  // treat the custom Webpack config as an accidental bundler mismatch.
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
  webpack: (config, { isServer }) => {
    if (!isServer) {
      config.plugins.push(
        new CopyPlugin({
          patterns: [
            {
              from: path.join(process.cwd(), "node_modules/cesium/Build/Cesium/Workers"),
              to: path.join(process.cwd(), "public/Cesium/Workers"),
            },
            {
              from: path.join(process.cwd(), "node_modules/cesium/Build/Cesium/ThirdParty"),
              to: path.join(process.cwd(), "public/Cesium/ThirdParty"),
            },
            {
              from: path.join(process.cwd(), "node_modules/cesium/Build/Cesium/Assets"),
              to: path.join(process.cwd(), "public/Cesium/Assets"),
            },
            {
              from: path.join(process.cwd(), "node_modules/cesium/Build/Cesium/Widgets"),
              to: path.join(process.cwd(), "public/Cesium/Widgets"),
            },
          ],
        }),
      );
    }

    return config;
  },
};

export default nextConfig;
