import type { NextConfig } from "next";

// The API is a Python (Flask) app in api/index.py.
// - On Vercel it runs as a Python function; vercel.json routes /api/* to it.
// - Locally `npm run dev` / `npm start` also start it on API_PORT (scripts/api-server.mjs)
//   and Next.js forwards /api/* to it here.
const API_PORT = process.env.API_PORT ?? "5328";

const nextConfig: NextConfig = {
  async rewrites() {
    if (process.env.VERCEL) return [];
    return [{ source: "/api/:path*", destination: `http://127.0.0.1:${API_PORT}/api/:path*` }];
  },
  experimental: {
    // the pipeline can take a while on big PDFs (default proxy timeout is 30 s)
    proxyTimeout: 300_000,
    // forward uploads up to the local 50 MB limit (default 10 MB)
    proxyClientMaxBodySize: "60mb",
  },
};

export default nextConfig;
