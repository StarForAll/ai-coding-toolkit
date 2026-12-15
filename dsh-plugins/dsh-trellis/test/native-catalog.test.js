import { test } from "node:test";
import assert from "node:assert/strict";
import { tmpdir } from "node:os";
import { LlmAdapter } from "@deepseek-ai/dsh-llm";
import { SubagentRuntime } from "@deepseek-ai/dsh-subagent";
import { SqliteSessionQueryEngine } from "@deepseek-ai/dsh-session-query-sqlite";
import { agentRuntime, createAgent } from "./helpers/agent-runtime.js";
import { registerWaitTool } from "../lib/wait-tool.js";

class GatedAdapter extends LlmAdapter {
  entered = Promise.withResolvers();
  release = Promise.withResolvers();
  async resolveModel(provider, model) {
    return { provider, id: model, name: model };
  }
  async *stream(options) {
    this.entered.resolve();
    await new Promise((resolve, reject) => {
      const abort = () => reject(options.signal.reason);
      options.signal.addEventListener("abort", abort, { once: true });
      this.release.promise.then(resolve, reject)
        .finally(() => options.signal.removeEventListener("abort", abort));
      if (options.signal.aborted) abort();
    });
    yield { type: "block-start", index: 0, blockType: "text" };
    yield { type: "block-end", index: 0, block: { type: "text", text: "child report" } };
    yield { type: "finish", reason: { kind: "stop" } };
  }
}

test("wait consumes the real catalog/projection/query and live Session store", {
  timeout: 15_000,
}, async (t) => {
  const ctx = await agentRuntime(t);
  await ctx.plugin(SubagentRuntime).await();
  await ctx.plugin(SqliteSessionQueryEngine, { path: ":memory:", openAt: "never" }).await();
  const adapter = new GatedAdapter();
  ctx.llm.registerAdapter(["gated"], adapter);
  const parent = await createAgent(
    ctx,
    "catalog-parent",
    { provider: "gated", model: "local" },
    { cwd: tmpdir() },
  );
  ctx.subagents.registerProvider({
    name: "local-test",
    capabilities: { agentOptions: false, agentPreset: false, outputSchema: false, depthLimit: true },
    inheritsParentContext: false,
    continuable: true,
  });
  const activation = await ctx.subagents.startActivation({
    provider: "local-test",
    label: "implement",
    delivery: "caller",
    signal: new AbortController().signal,
    parent,
    prompt: [{ type: "text", text: "report" }],
  });
  t.after(() => activation.dispose().catch(() => {}));
  await adapter.entered.promise;

  let tool;
  t.after(registerWaitTool({
    tools: { register(value) { tool = value; return () => {}; } },
    subagents: ctx.subagents,
    sessionProjections: ctx.sessionProjections,
    get: ctx.get.bind(ctx),
  }));

  const exec = { agent: parent };
  const pending = tool.execute({ subagent_id: activation.childId }, exec);
  await new Promise((resolve) => setImmediate(resolve));
  adapter.release.resolve();
  const result = await pending;
  assert.equal(result.outcome, "completed");
  assert.equal(result.settlementNoticeQueued, false);
  assert.equal(parent.inbox.nextStep.length, 0);

  // The durable catalog keeps the child after its Agent is released; the wait
  // tool must report that cold state instead of claiming a completion.
  await activation.dispose();
  const cold = await tool.execute({ subagent_id: activation.childId }, exec);
  assert.equal(cold.outcome, "unknown");
  assert.equal(cold.state, "already-inactive");
});
