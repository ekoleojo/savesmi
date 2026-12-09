import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    const apiBase = process.env.SAVESMI_API_URL || "http://127.0.0.1:8080";
    return [
      { source: "/go/:slug", destination: `${apiBase}/api/public/go/:slug` },
      { source: "/api/:path*", destination: `${apiBase}/api/:path*` },
      { source: "/health", destination: `${apiBase}/health` },
    ];
  },
};

export default nextConfig;
