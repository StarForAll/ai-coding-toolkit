import { test } from "node:test";
import assert from "node:assert/strict";
import { fileURLToPath } from "node:url";
import { LlmAdapter, createUserMessage } from "@deepseek-ai/dsh-llm";
import { agentRuntime, createAgent } from "./helpers/agent-runtime.js";
import * as plugin from "../lib/index.js";

const cwd = fileURLToPath(new URL("./fixtures/breadcrumb-project", import.meta.url));
const prompt = (text) =>
  createUserMessage({ content: [{ type: "text", text }], source: { kind: "user" } });

class WaitAdapter extends LlmAdapter {
  requests = [];
  async *stream(options) {
    options.signal?.throwIfAborted();
    this.requests.push(options);
    if (this.requests.length === 1) {
      yield { type: "block-start", index: 0, blockType: "tool-call" };
      yield { type: "block-end", index: 0, block: {
        type: "tool-call",
        id: "failed",
        name: "trellis_wait",
        arguments: JSON.stringify({ subagent_id: "child" }),
      } };
      yield { type: "finish", reason: { kind: "tool-calls" } };
    } else {
      yield { type: "block-start", index: 0, blockType: "text" };
      yield { type: "block-end", index: 0, block: { type: "text", text: "Continued after the failure" } };
      yield { type: "finish", reason: { kind: "stop" } };
    }
  }
}

test("a failing trellis_wait call surfaces its error without leaking settlement listeners", {
  timeout: 15_000,
}, async (t) => {
  const ctx = await agentRuntime(t);
  ctx.provide("commands", { register: () => () => {} });
  ctx.provide("shellEnv", { register: () => () => {} });
  const failure = new Error("injected catalog failure");
  ctx.provide("subagents", {
    async listChildren() {
      throw failure;
    },
  });
  await ctx.plugin(plugin, { projectRootMarkers: [".trellis"], commandsEnabled: false });
  const adapter = new WaitAdapter();
  ctx.llm.registerAdapter(["scripted"], adapter);
  const agent = await createAgent(
    ctx,
    "failure-parent",
    { provider: "scripted", model: "local" },
    { cwd },
  );
  const listeners = () =>
    ctx.events.dispatch("emit", ["subagent/end", { id: "child" }]).length;
  const baselineListeners = listeners();
  agent.followup(prompt("Wait for the child"));
  await agent.whenIdle();
  const events = agent.session.snapshotEvents();
  const results = events.filter((event) => event.type === "tool/result");
  assert.equal(results.length, 1);
  assert.equal(results[0].data.message.toolCallId, "failed");
  assert.equal(results[0].data.message.isError, true);
  assert.match(results[0].data.message.content[0].text, /injected catalog failure/);
  // The turn continues to the follow-up model request and no listener remains.
  assert.equal(adapter.requests.length, 2);
  assert.equal(listeners(), baselineListeners);
  const second = adapter.requests[1];
  assert.equal(
    second.messages.filter((message) => message.role === "tool").length,
    1,
    "the failed call is recorded once, not replayed",
  );
});
