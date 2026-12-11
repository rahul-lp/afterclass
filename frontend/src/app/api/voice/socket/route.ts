import { upgradeWebSocket } from "@vercel/functions";
import type { NextRequest } from "next/server";
import WebSocket, { type RawData } from "ws";

export const runtime = "nodejs";
export const maxDuration = 300;

const RELAY_CLOSE_CODE = 4001;
const MAX_BUFFER = 1024 * 1024;
const QUERY_KEYS = ["workshop", "practice", "parent", "viewed_step", "plan_revision", "connection"];

export function GET(request: NextRequest) {
  const host = request.headers.get("host");
  if (!host || request.headers.get("origin") !== `https://${host}`) {
    return new Response(null, { status: 403 });
  }
  const learner = request.cookies.get("afterclass_learner")?.value;
  if (!learner || !/^[a-zA-Z0-9_-]{43}$/.test(learner)) {
    return new Response(null, { status: 401 });
  }
  if (request.headers.get("upgrade")?.toLowerCase() !== "websocket") {
    return new Response(null, { status: 426 });
  }
  const backend = URL.parse(process.env.BACKEND_URL ?? "");
  if (!backend || backend.protocol !== "https:" || backend.username || backend.password) {
    return new Response(null, { status: 503 });
  }
  const target = new URL("/api/v1/voice/socket", backend);
  for (const key of QUERY_KEYS) {
    const value = request.nextUrl.searchParams.get(key);
    if (value !== null) target.searchParams.set(key, value);
  }
  target.protocol = "wss:";
  const suppliedId = target.searchParams.get("connection") ?? "";
  const connection = /^[0-9a-f-]{36}$/.test(suppliedId) ? suppliedId : crypto.randomUUID();
  target.searchParams.set("connection", connection);

  return upgradeWebSocket((client) => {
    // The public origin was checked above. Send only the learner cookie to the
    // configured Railway service, which validates the identity before upgrading.
    const upstream = new WebSocket(target, {
      origin: backend.origin,
      headers: { Cookie: `afterclass_learner=${learner}` },
      handshakeTimeout: 8_000,
      maxPayload: MAX_BUFFER,
      perMessageDeflate: false,
    });
    const pending: { data: RawData; binary: boolean }[] = [];
    let pendingBytes = 0;
    const startedAt = Date.now();
    let firstClose = false;
    const recordClose = (source: string, code: number) => {
      if (firstClose) return;
      firstClose = true;
      console.info("AfterClass voice relay closed", { connection, source, code, elapsedMs: Date.now() - startedAt });
    };
    const warning = setTimeout(() => {
      if (client.readyState === WebSocket.OPEN) client.send(JSON.stringify({ type: "relay_expiring" }));
    }, 270_000);
    const deadline = setTimeout(() => {
      recordClose("relay_limit", RELAY_CLOSE_CODE);
      if (client.readyState === WebSocket.OPEN) client.close(RELAY_CLOSE_CODE, "Voice relay time limit");
      if (upstream.readyState === WebSocket.OPEN) upstream.close();
      else if (upstream.readyState === WebSocket.CONNECTING) upstream.terminate();
    }, 285_000);

    function stop(code: number) {
      recordClose("relay_error", code);
      if (client.readyState === WebSocket.OPEN) client.close(code);
      if (upstream.readyState !== WebSocket.CLOSED) upstream.terminate();
    }

    function relay(socket: WebSocket, data: RawData, binary: boolean) {
      if (socket.readyState !== WebSocket.OPEN) return;
      if (socket.bufferedAmount >= MAX_BUFFER) {
        stop(1013);
        return;
      }
      socket.send(data, { binary }, (error) => { if (error) stop(1011); });
    }

    client.on("message", (data: RawData, binary: boolean) => {
      if (upstream.readyState === WebSocket.CONNECTING) {
        pendingBytes += Array.isArray(data) ? data.reduce((sum, part) => sum + part.length, 0) : data.byteLength;
        if (pendingBytes > MAX_BUFFER || pending.length >= 128) {
          stop(1013);
          return;
        }
        pending.push({ data, binary });
      } else {
        relay(upstream, data, binary);
      }
    });
    upstream.on("open", () => {
      for (const { data, binary } of pending.splice(0)) relay(upstream, data, binary);
    });
    upstream.on("message", (data, binary) => relay(client, data, binary));
    upstream.on("error", () => stop(1011));
    upstream.on("close", (code) => {
      recordClose("backend", code);
      if (client.readyState !== WebSocket.OPEN) return;
      const valid = (code >= 1000 && code <= 1014 && ![1004, 1005, 1006].includes(code))
        || (code >= 3000 && code < 5000);
      client.close(valid ? code : 1011);
    });
    client.on("error", () => stop(1011));
    client.on("close", (code) => {
      clearTimeout(warning);
      clearTimeout(deadline);
      recordClose("browser", code);
      if (upstream.readyState === WebSocket.OPEN) upstream.close();
      else if (upstream.readyState === WebSocket.CONNECTING) upstream.terminate();
    });
  });
}
