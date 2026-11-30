import http from "node:http";
import https from "node:https";
import process from "node:process";
import { URL } from "node:url";
import next from "next";

const dev = process.argv.includes("--dev");
const port = Number(process.env.PORT ?? 3000);
const hostname = process.env.HOST ?? "0.0.0.0";
const app = next({ dev, port, hostname });
await app.prepare();
const handle = app.getRequestHandler();

const server = http.createServer((request, response) => handle(request, response));
server.on("upgrade", (request, socket, head) => {
  const path = new URL(request.url ?? "/", "http://localhost");
  if (path.pathname !== "/api/voice/socket") {
    if (dev) void app.getUpgradeHandler()(request, socket, head);
    else socket.destroy();
    return;
  }

  const backend = new URL(process.env.BACKEND_URL ?? "http://127.0.0.1:8000");
  const host = request.headers.host;
  let origin;
  try { origin = new URL(request.headers.origin); } catch { socket.destroy(); return; }
  if (origin.host !== host || !["http:", "https:"].includes(origin.protocol)) {
    socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    return;
  }
  backend.pathname = "/api/v1/voice/socket";
  backend.search = path.search;
  const headers = {};
  for (const name of ["host", "origin", "cookie", "upgrade", "connection", "sec-websocket-key", "sec-websocket-version"]) {
    if (request.headers[name]) headers[name] = request.headers[name];
  }
  const upstream = (backend.protocol === "https:" ? https : http).request(backend, { headers });
  upstream.setTimeout(10000, () => upstream.destroy());
  socket.on("error", () => upstream.destroy());
  socket.on("close", () => upstream.destroy());
  upstream.on("upgrade", (response, remote, buffered) => {
    remote.setTimeout(0);
    remote.on("error", () => socket.destroy());
    remote.on("close", () => socket.destroy());
    socket.once("close", () => remote.destroy());
    socket.write(`HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\n`);
    for (let index = 0; index < response.rawHeaders.length; index += 2) {
      socket.write(`${response.rawHeaders[index]}: ${response.rawHeaders[index + 1]}\r\n`);
    }
    socket.write("\r\n");
    if (buffered.length) socket.write(buffered);
    if (head.length) remote.write(head);
    remote.pipe(socket).pipe(remote);
  });
  upstream.on("response", (response) => {
    response.resume();
    socket.end(`HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\nConnection: close\r\n\r\n`);
  });
  upstream.on("error", () => socket.destroy());
  upstream.end();
});
server.listen(port, hostname);
