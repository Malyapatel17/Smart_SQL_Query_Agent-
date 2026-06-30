import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Emit a self-contained .next/standalone build (minimal server.js + only the
  // node_modules files actually used). Lets the Docker runtime image stay small.
  output: "standalone",
};

export default nextConfig;
