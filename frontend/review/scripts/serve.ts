import { existsSync, statSync } from "node:fs";
import { join, normalize } from "node:path";

const port = Number(process.env.PORT ?? "4173");
const repoRoot = normalize(join(import.meta.dir, "../../.."));

Bun.serve({
  port,
  async fetch(request) {
    const url = new URL(request.url);
    const pathname = decodeURIComponent(url.pathname === "/" ? "/frontend/review/dist/index.html" : url.pathname);
    const path = normalize(join(repoRoot, pathname));
    if (!path.startsWith(repoRoot) || !existsSync(path) || statSync(path).isDirectory()) {
      return new Response("Not found", { status: 404 });
    }
    return new Response(Bun.file(path));
  },
});

console.log(`CameraCalibLab review UI: http://localhost:${port}/frontend/review/dist/`);
