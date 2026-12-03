	import { networkInterfaces } from 'os';

function getLocalIpOrigins() {
  const ips = new Set();
  for (const nets of Object.values(networkInterfaces())) {
    for (const net of nets || []) {
      if (!net.internal && net.address) ips.add(net.address);
    }
  }
  return [...ips];
}

/** @type {import('next').NextConfig} */
const nextConfig = {
  output: "export",
  images: { unoptimized: true },
  transpilePackages: ["three", "urdf-loader", "postprocessing"],
  webpack(config) {
    config.externals = [...(config.externals || []), { canvas: "canvas" }];
    return config;
  },

  // Allow access to the dev server (HMR + /_next/* assets) from other machines / VPNs.
  // Next.js 14 only accepts string origins (no regex).
  //
  // Usage:
  //   ALLOWED_DEV_ORIGINS=http://100.89.134.15:3001 npm run dev
  allowedDevOrigins: [
    ...getLocalIpOrigins(),
    ...(process.env.ALLOWED_DEV_ORIGINS
      ? process.env.ALLOWED_DEV_ORIGINS.split(',').map((s) => s.trim()).filter(Boolean)
      : []),
  ],

  // No proxy/rewrite for /stream.
  // The frontend always connects directly to the backend using full URL
  // (see useSensorStream.js). This prevents "Failed to proxy" errors
  // when the backend server is not running.
  //
  // To use a different backend:
  // NEXT_PUBLIC_STREAM_URL=http://your-ip:8080/stream npm run dev
};

export default nextConfig;
