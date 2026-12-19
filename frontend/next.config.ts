import type { NextConfig } from "next";

// TEACHING POINT: `standalone` output copies only the files needed at runtime into
// .next/standalone, which keeps the Docker image small (see Dockerfile runner stage).
const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
};

export default nextConfig;
