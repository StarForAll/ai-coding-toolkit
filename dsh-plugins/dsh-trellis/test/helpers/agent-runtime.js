import { Context } from "@deepseek-ai/cordis";
import AgentRegistry from "@deepseek-ai/dsh-agent";
import AgentLoop from "@deepseek-ai/dsh-agent-loop";
import LlmRuntime from "@deepseek-ai/dsh-llm";
import PersistedSessionDataService from "@deepseek-ai/dsh-session-data-persisted";
import SessionStore from "@deepseek-ai/dsh-session-store";
import SessionProjectionRegistry from "@deepseek-ai/dsh-session-projection";
import SystemPrompt from "@deepseek-ai/dsh-system-prompt";
import ToolRuntime from "@deepseek-ai/dsh-tools";
import * as NativeToolRegistry from "@deepseek-ai/dsh-tool-registry-native";
import { mountWorkingDirectory } from "./working-directory-runtime.js";

export async function agentRuntime(t) {
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  await ctx.plugin(LlmRuntime);
  await ctx.plugin(PersistedSessionDataService);
  await ctx.plugin(SessionProjectionRegistry);
  await ctx.plugin(SessionStore);
  await ctx.plugin(SystemPrompt, { personaPrefix: "", personaSuffix: "" });
  await mountWorkingDirectory(ctx);
  await ctx.plugin(ToolRuntime);
  await ctx.plugin(NativeToolRegistry);
  await ctx.plugin(AgentRegistry);
  await ctx.plugin(AgentLoop);
  return ctx;
}

/**
 * Create one live Agent through the DSH 0.3 registry.
 *
 * DSH 0.3 removed the loop's declarative `agents` config and limited
 * `ctx.agentLoop.create()` metadata to `cwd`; Agent metadata such as
 * `parentSession` or `origin` goes through `ctx.agents.create()`.
 *
 * @param {import("@deepseek-ai/cordis").Context} ctx
 * @param {string} id
 * @param {{provider: string, model: string}} agentOptions
 * @param {object} [meta]
 * @returns {Promise<any>} the Agent.
 */
export async function createAgent(ctx, id, agentOptions, meta) {
  const handle = await ctx.agents.create({
    sessionId: id,
    agentOptions,
    ...(meta === undefined ? {} : { meta }),
  });
  return handle.agent;
}
