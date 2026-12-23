import type { NextConfig } from "next";

// The browser only talks to this site; /api/* is forwarded to the FastAPI backend (AQT_API_URL).
const api = process.env.AQT_API_URL || "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${api}/api/:path*` }];
  },
};

export default config;
