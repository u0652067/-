// Forwards /api/* to the backend named by AQT_API_URL (read at run time, so one image fits every deployment).
// Only the methods the backend offers; the body and the Authorization header pass through unchanged.
export const dynamic = "force-dynamic";

const backend = () => (process.env.AQT_API_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

async function forward(req: Request, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const url = new URL(req.url);
  const target = `${backend()}/api/${path.map(encodeURIComponent).join("/")}${url.search}`;
  const headers = new Headers();
  for (const h of ["content-type", "authorization", "accept"]) {
    const v = req.headers.get(h);
    if (v) headers.set(h, v);
  }
  try {
    const r = await fetch(target, {
      method: req.method, headers, cache: "no-store",
      body: req.method === "GET" || req.method === "HEAD" ? undefined : await req.text(),
    });
    return new Response(await r.arrayBuffer(), {
      status: r.status, headers: { "content-type": r.headers.get("content-type") ?? "application/json" },
    });
  } catch {
    return Response.json({ detail: "後端無法連線" }, { status: 502 });
  }
}

export { forward as GET, forward as POST, forward as PUT };
