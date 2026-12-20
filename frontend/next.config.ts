import type { NextConfig } from "next";

const rawBackendTarget =
  process.env.BACKEND_INTERNAL_URL?.trim() ||
  process.env.NEXT_PUBLIC_API_BASE_URL?.trim() ||
  "http://127.0.0.1:8000";

const normalizedBackendTarget = /^https?:\/\//i.test(rawBackendTarget)
  ? rawBackendTarget
  : `https://${rawBackendTarget}`;

const backendTarget = normalizedBackendTarget.replace(/\/+$/, "");

const nextConfig: NextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [
      {
        source: "/health",
        destination: `${backendTarget}/health`,
      },
      {
        source: "/api/:path*",
        destination: `${backendTarget}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
