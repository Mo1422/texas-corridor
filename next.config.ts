import type { NextConfig } from "next";

const githubPages = process.env.GITHUB_PAGES === "1";
const basePath = githubPages ? "/texas-corridor" : "";

const nextConfig: NextConfig = {
  /* config options here */
  ...(githubPages
    ? {
        output: "export" as const,
        basePath,
        trailingSlash: true,
      }
    : {}),
  env: {
    NEXT_PUBLIC_BASE_PATH: basePath,
  },
  cacheComponents: !githubPages,
  partialPrefetching: !githubPages,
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
