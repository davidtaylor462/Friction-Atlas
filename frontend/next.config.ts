import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // cacheComponents is deliberately off: it keeps visited pages mounted (hidden), which would
  // retain one user's data after sign-out and duplicate form field ids.
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
