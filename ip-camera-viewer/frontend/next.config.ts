import type { NextConfig } from "next";
import path from "node:path";

const backend = process.env.BACKEND_URL || "http://127.0.0.1:5050";

const nextConfig: NextConfig = {
  // Nhiều lockfile trong monorepo → chỉ định rõ root
  outputFileTracingRoot: path.join(__dirname, ".."),
  // Cho phép truy cập dev server từ máy khác trong mạng (LAN / Tailscale)
  allowedDevOrigins: ["100.89.134.15", "localhost", "127.0.0.1"],
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${backend}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
