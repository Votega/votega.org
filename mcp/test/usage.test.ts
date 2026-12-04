/** The tool-use counter records a tool name and outcome, and nothing else (spec §9). */
import { createExecutionContext } from "cloudflare:test";
import { describe, expect, it } from "vitest";
import { fixtureLoader } from "../src/data";
import { makeWorker } from "../src/worker";
import { PHASE3_FILES, voteFixtures } from "./phase3-fixtures";

const files: Record<string, unknown> = { ...PHASE3_FILES, ...(await voteFixtures()) };
const worker = makeWorker(() => fixtureLoader(files));

type Point = { blobs?: string[]; doubles?: number[]; indexes?: string[] };

async function call(env: unknown, name: string, args: unknown) {
  const res = await worker.fetch(
    new Request("http://localhost/mcp", {
      method: "POST",
      headers: {
        host: "localhost",
        "content-type": "application/json",
        accept: "application/json, text/event-stream",
        "mcp-protocol-version": "2025-06-18",
        "user-agent": "secret-client/1.0",
      },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name, arguments: args } }),
    }),
    env as never,
    createExecutionContext(),
  );
  await res.text();
}

describe("usage counter", () => {
  it("records the tool name and outcome, not arguments or client", async () => {
    const points: Point[] = [];
    const env = { USAGE: { writeDataPoint: (p: Point) => void points.push(p) } };
    await call(env, "find_my_representatives", { zip: "30001" });
    await call(env, "find_my_representatives", { zip: "3000" }); // rejected input: no data point from the tool
    expect(points).toEqual([
      { indexes: ["find_my_representatives"], blobs: ["find_my_representatives", "ok"], doubles: [1] },
    ]);
    const dump = JSON.stringify(points);
    expect(dump).not.toContain("30001");
    expect(dump).not.toContain("secret-client");
  });

  it("works with no binding and survives a failing recorder", async () => {
    await call({}, "get_data_freshness", {});
    const env = { USAGE: { writeDataPoint: () => { throw new Error("quota"); } } };
    await call(env, "get_data_freshness", {});
  });
});
