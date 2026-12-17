// 개발용 서버: 정적 파일 제공 + /api 를 백엔드로 프록시 (같은 도메인처럼 동작 → CORS 설정 불필요, 쿠키 정상 동작)
// 사용법: node dev-server.mjs            (프론트 http://localhost:5178, 백엔드 http://localhost:8000)
//         BACKEND=http://localhost:8000 PORT=5178 node dev-server.mjs
import { createServer, request as httpRequest } from "node:http";
import { readFile, stat } from "node:fs/promises";
import { extname, join, normalize, posix, resolve, sep } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(fileURLToPath(new URL(".", import.meta.url)));
const PORT = Number(process.env.PORT || 5178);
const HOST = process.env.HOST || "127.0.0.1"; // 기본은 이 컴퓨터에서만 접속 (같은 네트워크의 다른 기기에서 열려면 HOST=0.0.0.0)
const BACKEND = new URL(process.env.BACKEND || "http://localhost:8000");

const TYPES = {
  ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
  ".mjs": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8", ".svg": "image/svg+xml",
  ".png": "image/png", ".jpg": "image/jpeg", ".webp": "image/webp", ".ico": "image/x-icon", ".woff2": "font/woff2", ".map": "application/json",
};

// /api 요청 주소를 검사해 "정규화한 경로"만 백엔드로 보냅니다. (../, 인코딩된 점·슬래시, 역슬래시로 /api 밖을 가리키면 거절)
function apiPath(rawUrl) {
  try {
    const u = new URL(rawUrl, "http://x");
    if (/%2e|%2f|%5c|\\/i.test(u.pathname)) return null; // 점·슬래시·역슬래시를 인코딩해 우회하는 요청
    const path = posix.normalize(decodeURIComponent(u.pathname));
    return path.startsWith("/api/") ? path + u.search : null;
  } catch { return null; }
}

function proxy(req, res, path) {
  const upstream = httpRequest(
    { hostname: BACKEND.hostname, port: BACKEND.port, path, method: req.method, headers: { ...req.headers, host: BACKEND.host } },
    (up) => { res.writeHead(up.statusCode || 502, up.headers); up.pipe(res); },
  );
  upstream.on("error", () => {
    res.writeHead(502, { "Content-Type": "application/json; charset=utf-8" });
    res.end(JSON.stringify({ detail: `백엔드(${BACKEND.origin})에 연결할 수 없어요. 서버가 켜져 있는지 확인해 주세요.` }));
  });
  req.pipe(upstream);
}

async function serveStatic(req, res) {
  let urlPath;
  try { urlPath = decodeURIComponent(new URL(req.url, "http://x").pathname); }
  catch { res.writeHead(400).end("Bad Request"); return; } // 잘못된 % 인코딩
  let file = normalize(join(ROOT, urlPath));
  // ROOT 자체이거나 ROOT 아래 경로만 허용 (frontend-secret 같은 이웃 폴더 차단)
  if (file !== ROOT && !file.startsWith(ROOT + sep)) { res.writeHead(403).end("Forbidden"); return; }
  try {
    if ((await stat(file)).isDirectory()) file = join(file, "index.html");
    const body = await readFile(file);
    res.writeHead(200, { "Content-Type": TYPES[extname(file)] || "application/octet-stream", "Cache-Control": "no-cache" });
    res.end(body);
  } catch {
    res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" }).end("Not Found");
  }
}

createServer((req, res) => {
  if (req.url.startsWith("/api")) {
    const path = apiPath(req.url);
    if (path) proxy(req, res, path);
    else { res.writeHead(400, { "Content-Type": "application/json; charset=utf-8" }); res.end(JSON.stringify({ detail: "허용되지 않는 주소예요." })); }
  } else serveStatic(req, res).catch(() => { if (!res.headersSent) res.writeHead(500); res.end(); });
}).listen(PORT, HOST, () => console.log(`프론트  http://localhost:${PORT}\n프록시  /api → ${BACKEND.origin}`));
