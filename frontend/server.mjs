import console from "node:console";
import { randomUUID } from "node:crypto";
import http from "node:http";
import process from "node:process";
import { URL } from "node:url";
import next from "next";
import WebSocket, { WebSocketServer } from "ws";

const dev = process.argv.includes("--dev");
const port = Number(process.env.PORT ?? 3000);
const hostname = process.env.HOST ?? "0.0.0.0";
// Next registers its own upgrade listener on the supplied server. Keep that
// listener separate so the public listener can route voice before Next handles HMR.
const nextUpgrades = http.createServer();
const app = next({ dev, port, hostname, httpServer: nextUpgrades });
await app.prepare();
const handle = app.getRequestHandler();

const MAX_BUFFER = 1024 * 1024;
const voice = new WebSocketServer({ noServer: true, maxPayload: MAX_BUFFER });
const server = http.createServer((request, response) => handle(request, response));

function reject(socket, status) {
  if (!socket.writable || socket.writableEnded) return;
  socket.end(`HTTP/1.1 ${status} ${http.STATUS_CODES[status]}\r\nConnection: close\r\nContent-Length: 0\r\n\r\n`);
}

function relayCode(code) {
  const standard = code >= 1000 && code <= 1014 && ![1004, 1005, 1006].includes(code);
  return standard || (code >= 3000 && code < 5000) ? code : 1011;
}

function relayVoice(request, socket, head, path, learner) {
  const backend = new URL(process.env.BACKEND_URL ?? "http://127.0.0.1:8000");
  const target = new URL("/api/v1/voice/socket", backend);
  const suppliedId = path.searchParams.get("connection") ?? "";
  const connection = /^[0-9a-f-]{36}$/.test(suppliedId) ? suppliedId : randomUUID();
  const approvedKeys = ["workshop", "practice", "parent", "viewed_step", "plan_revision", "inspect"];
  for (const key of approvedKeys) {
    const value = path.searchParams.get(key);
    if (value !== null) target.searchParams.set(key, value);
  }
  target.searchParams.set("connection", connection);
  target.protocol = target.protocol === "https:" ? "wss:" : "ws:";

  const upstream = new WebSocket(target, {
    origin: backend.origin,
    headers: { Cookie: `afterclass_learner=${learner}` },
    handshakeTimeout: 8000,
    maxPayload: MAX_BUFFER,
    perMessageDeflate: false,
  });
  const startedAt = Date.now();
  let client;
  let closed = false;

  function logClose(source, code) {
    if (closed) return;
    closed = true;
    console.info("AfterClass local voice relay closed", { connection, source, code, elapsedMs: Date.now() - startedAt });
  }

  function forward(destination, data, binary) {
    if (destination.readyState !== WebSocket.OPEN) return;
    if (destination.bufferedAmount >= MAX_BUFFER) {
      client?.close(1013);
      upstream.close(1013);
      return;
    }
    destination.send(data, { binary });
  }

  socket.once("close", () => {
    if (!client && upstream.readyState !== WebSocket.CLOSED) upstream.terminate();
  });
  upstream.on("unexpected-response", (_request, response) => {
    response.resume();
    const status = [401, 403].includes(response.statusCode) ? response.statusCode : 502;
    logClose("upstream_rejected", status);
    reject(socket, status);
    upstream.terminate();
  });
  upstream.on("error", () => {
    logClose("upstream_error", 1011);
    if (client) client.close(1011);
    else reject(socket, 502);
  });
  upstream.on("close", (code) => {
    logClose("backend", code);
    if (client) client.close(relayCode(code));
    else reject(socket, 502);
  });
  upstream.once("open", () => {
    if (socket.destroyed || socket.writableEnded) {
      upstream.close();
      return;
    }
    voice.handleUpgrade(request, socket, head, (browser) => {
      client = browser;
      upstream.on("message", (data, binary) => forward(browser, data, binary));
      browser.on("message", (data, binary) => forward(upstream, data, binary));
      browser.on("error", () => upstream.terminate());
      browser.on("close", (code) => {
        logClose("browser", code);
        upstream.close(relayCode(code));
      });
    });
  });
}

server.on("upgrade", (request, socket, head) => {
  const path = new URL(request.url ?? "/", "http://localhost");
  if (path.pathname !== "/api/voice/socket") {
    if (dev) void app.getUpgradeHandler()(request, socket, head);
    else socket.destroy();
    return;
  }

  let origin;
  try { origin = new URL(request.headers.origin); } catch { reject(socket, 403); return; }
  if (origin.host !== request.headers.host || !["http:", "https:"].includes(origin.protocol)) {
    reject(socket, 403);
    return;
  }
  const learner = request.headers.cookie?.match(/(?:^|;\s*)afterclass_learner=([A-Za-z0-9_-]{43})(?:;|$)/)?.[1];
  if (!learner) {
    reject(socket, 401);
    return;
  }
  socket.once("error", () => socket.destroy());
  relayVoice(request, socket, head, path, learner);
});
server.listen(port, hostname);
