/**
 * VoteGA MCP server (Phase 3: the full v1 tool set except executive orders; live but unannounced
 * until launch, spec §13).
 *
 * A stateless, read-only MCP server on Cloudflare Workers (createMcpHandler, MCP SDK v2, no
 * Durable Objects). It reads only listed files under https://www.votega.org/assets/data/: the
 * index files build_mcp_index.py publishes, and the site's vote files (src/data.ts). Spec:
 * docs/superpowers/specs/2026-10-23-mcp-server-design.md.
 *
 * Privacy (spec §9): no request logging (Workers Observability is off in wrangler.jsonc), no
 * cookies, no state. A ZIP a user enters is used for the lookup and kept nowhere. The one thing
 * counted is which tool ran and whether it succeeded: an Analytics Engine data point holding the
 * tool name and an ok/error flag, never an argument, IP, header or client name (USAGE binding).
 *
 * Workers forbid random values at module scope and freeze the clock there (Date reads
 * 1970-01-01), so the clock is read inside each request.
 *
 * Routes: POST /mcp (MCP), GET / (plain text), GET /health (JSON).
 *
 * src/index.ts is the entry module and exports only the handler: workerd rejects any other
 * named export from the entry, so everything tests import lives here.
 */
import { createMcpHandler } from "agents/mcp/server";
import { httpLoader, type Loader } from "./data";
import { createServer, VERSION, type RecordToolUse } from "./server";
import type { Meta } from "./types";

export const MAX_BODY = 16 * 1024; // spec §9

/** The Analytics Engine binding, absent in tests and local runs. */
type Env = { USAGE?: { writeDataPoint(point: { blobs?: string[]; doubles?: number[]; indexes?: string[] }): void } };

/** Tool name and outcome only; the sole index is the tool name so queries sample per tool. */
export function usageRecorder(env: unknown): RecordToolUse {
  const usage = (env as Env | undefined)?.USAGE;
  if (!usage) return () => {};
  return (tool, ok) => usage.writeDataPoint({ indexes: [tool], blobs: [tool, ok ? "ok" : "error"], doubles: [1] });
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body, null, 2), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
  });

/** The Worker, with the loader factory injectable for tests. */
export function makeWorker(loaderFor: (nowMs: number) => Loader = (now) => httpLoader(now)) {
  return {
    async fetch(request: Request, env: unknown, ctx: ExecutionContext): Promise<Response> {
      const { pathname } = new URL(request.url);
      const now = Date.now();
      if (pathname === "/mcp") {
        const len = Number(request.headers.get("content-length") ?? "0");
        if (len > MAX_BODY) return json({ error: "request body too large" }, 413);
        const loader = loaderFor(now);
        const handler = createMcpHandler(() => createServer(loader, now, usageRecorder(env)), {
          route: "/mcp",
          allowedHostnames: ["mcp.votega.org", "localhost", "127.0.0.1"],
        });
        return handler(request, env, ctx);
      }
      if (pathname === "/health") {
        let index: { generatedAt: string | null; ageHours: number | null; stale: boolean } | null = null;
        try {
          const loader = loaderFor(now);
          const meta = await loader.load<Meta>("meta.json");
          const at = meta?.metadata.generatedAt ?? null;
          index = {
            generatedAt: at,
            ageHours: at ? Math.round((now - Date.parse(at)) / 360_000) / 10 : null,
            stale: loader.stale,
          };
        } catch {
          index = null;
        }
        return json({ ok: index !== null && index.generatedAt !== null, version: VERSION, index });
      }
      if (pathname === "/") {
        return new Response(
          "VoteGA MCP server: in testing, not yet announced.\n" +
            "MCP endpoint: POST /mcp (Streamable HTTP). Health: GET /health.\n" +
            "Data: https://www.votega.org/open-data\n",
          { headers: { "content-type": "text/plain; charset=utf-8" } },
        );
      }
      return new Response("Not found", { status: 404 });
    },
  } satisfies ExportedHandler;
}

