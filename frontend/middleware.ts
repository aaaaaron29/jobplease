/**
 * Vercel Routing Middleware: forwards /api/* to the backend named by the BACKEND_URL
 * environment variable (e.g. https://tracker.example.com), so the API is same-origin
 * for the browser (cookies work, no CORS) and the server's address stays out of the repo.
 * Not used locally: Vite's dev server proxies /api, and `python app.py` serves both.
 */
export const config = { matcher: "/api/:path*" };

export default async function middleware(request: Request): Promise<Response> {
  const backend = (process.env.BACKEND_URL || "").replace(/\/+$/, "").replace(/\/api$/, "");
  if (!backend) {
    return Response.json({ detail: "BACKEND_URL is not set in the Vercel project." }, { status: 502 });
  }
  const url = new URL(request.url);
  const headers = new Headers(request.headers);
  headers.delete("host");
  headers.delete("accept-encoding");
  const hasBody = !["GET", "HEAD"].includes(request.method);
  const upstream = await fetch(backend + url.pathname + url.search, {
    method: request.method,
    headers,
    body: hasBody ? await request.arrayBuffer() : undefined,
    redirect: "manual",
  });
  // fetch has already decoded the body, so its original encoding and length no longer apply.
  const out = new Headers(upstream.headers);
  out.delete("content-encoding");
  out.delete("content-length");
  return new Response(upstream.body, { status: upstream.status, statusText: upstream.statusText, headers: out });
}
