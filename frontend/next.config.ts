import type { NextConfig } from "next";

// /api/* is forwarded to the FastAPI backend at run time by app/api/[...path]/route.ts (AQT_API_URL).
const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
};

export default config;
