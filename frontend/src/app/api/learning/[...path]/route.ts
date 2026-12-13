import type { NextRequest } from "next/server";

type Context = { params: Promise<{ path: string[] }> };

const endpoints: Record<string, RegExp> = {
  GET: /^(home|identity\/profiles|workshops\/[a-z0-9-]+|practices\/[a-z0-9-]+(?:\/(?:visual|reflection|timer))?)$/,
  POST: /^(identity(?:\/profiles)?|workshops\/[a-z0-9-]+\/(recall|practices)|practices\/[a-z0-9-]+\/(prepare|complete-step|transition|revise-plan|reflection|visual|timer))$/,
  PUT: /^practices\/[a-z0-9-]+\/(journal|equipment)$/,
};

async function proxy(request: NextRequest, context: Context) {
  const path = (await context.params).path.join("/");
  if (!endpoints[request.method]?.test(path)) {
    return new Response(null, { status: 404 });
  }
  const requestOrigin = request.headers.get("origin");
  const browserOrigin = requestOrigin ? URL.parse(requestOrigin) : null;
  if (request.method !== "GET" && (
    !browserOrigin || !["http:", "https:"].includes(browserOrigin.protocol) ||
    browserOrigin.host !== request.headers.get("host")
  )) {
    return new Response(null, { status: 403 });
  }
  const origin = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
  const headers = new Headers();
  const cookieNames = ["afterclass_learner"];
  if (path === "identity/profiles") {
    if (process.env.AFTERCLASS_DEMO_PROFILES !== "1") return new Response(null, { status: 404 });
    cookieNames.push("afterclass_demo_browser");
  }
  const cookies = cookieNames.flatMap((name) => {
    const value = request.cookies.get(name)?.value;
    return value && /^[a-zA-Z0-9_-]{43}$/.test(value) ? [`${name}=${value}`] : [];
  });
  if (cookies.length) headers.set("cookie", cookies.join("; "));
  let body: string | undefined;
  if (request.method !== "GET" && path !== "identity") {
    if (request.headers.get("content-type")?.split(";")[0] !== "application/json") {
      return new Response(null, { status: 415 });
    }
    body = await request.text();
    if (body.length > (path.endsWith("/revise-plan") ? 512_000 : 16_000)) return new Response(null, { status: 413 });
    headers.set("content-type", "application/json");
  }
  try {
    const visual = path.endsWith("/visual");
    const url = new URL(`/api/v1/${visual ? "voice" : "learning"}/${path}`, origin);
    if (visual) url.search = request.nextUrl.search;
    const response = await fetch(url, {
      method: request.method, headers, body, cache: "no-store", signal: AbortSignal.timeout(path.endsWith("/recall") ? 22_000 : 5000),
    });
    const outgoing = new Headers({ "cache-control": "no-store" });
    const type = response.headers.get("content-type");
    if (type) outgoing.set("content-type", type);
    for (const cookie of response.headers.getSetCookie()) {
      const secure = browserOrigin?.protocol === "https:" && !/;\s*Secure(?:;|$)/i.test(cookie);
      outgoing.append("set-cookie", secure ? `${cookie}; Secure` : cookie);
    }
    return new Response(response.body, { status: response.status, headers: outgoing });
  } catch {
    return Response.json({ detail: "Learning history is temporarily unavailable." }, { status: 503 });
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
