/**
 * Event-driven waiting for DeepSeek Harness continuable subagents.
 *
 * Trellis dispatches role agents in DSH's default background mode so the main
 * agent can keep doing independent work. When that work is exhausted, this
 * tool provides a native synchronization point: it waits for `subagent/end`,
 * which proves execution settlement, not delivery of a parent notice (alpha.2
 * delivery is best effort and caller-owned activations may omit it entirely).
 * It deliberately replaces shell sleeps and polling loops.
 *
 * @module dsh-trellis/wait-tool
 */
import { defineTool } from "@deepseek-ai/dsh-tools";

function createSettlementWaiter(parentCtx, subagentId, signal) {
  let disposeListener = () => {};
  let settled = false;
  let resolvePromise;
  let rejectPromise;
  let terminal;

  const cleanup = () => {
    disposeListener?.();
    signal?.removeEventListener("abort", onAbort);
  };
  const onAbort = () => {
    if (settled) return;
    settled = true;
    cleanup();
    rejectPromise(signal.reason ?? new Error("Trellis subagent wait cancelled."));
  };
  const promise = new Promise((resolve, reject) => {
    resolvePromise = resolve;
    rejectPromise = reject;
  });
  // Cancellation can precede completion of the catalog lookup below. Observe
  // the rejection immediately; the execute path still awaits the original.
  void promise.catch(() => {});

  disposeListener =
    parentCtx.on("subagent/end", (info) => {
      if (settled || info.id !== subagentId) return;
      settled = true;
      cleanup();
      resolvePromise(info);
      terminal = info;
    }) ?? (() => {});
  signal?.addEventListener("abort", onAbort, { once: true });
  if (signal?.aborted) onAbort();

  return {
    promise,
    result: () => terminal,
    cancel() {
      if (settled) return;
      settled = true;
      cleanup();
    },
  };
}

/** Map a DSH stop reason to a gate-safe Trellis outcome. */
export function settlementOutcome(stopReason) {
  if (stopReason === "completed") return "completed";
  if (stopReason === "aborted") return "aborted";
  if (stopReason === "unknown") return "unknown";
  return "failed";
}

function settledResult(subagentId, info) {
  const stopReason =
    typeof info?.stopReason === "string" ? info.stopReason : "unknown";
  return {
    subagentId,
    state: "settled",
    outcome: settlementOutcome(stopReason),
    stopReason,
    runId: typeof info?.runId === "string" ? info.runId : "",
    provider: typeof info?.provider === "string" ? info.provider : "",
    assistantOutputBlocks: Array.isArray(info?.lastAssistantMessage)
      ? info.lastAssistantMessage.length
      : 0,
    // Compatibility field: false means unverified, not proven non-delivery.
    settlementNoticeQueued: false,
  };
}

function inactiveResult(subagentId) {
  return {
    subagentId,
    state: "already-inactive",
    outcome: "unknown",
    stopReason: "unknown",
    runId: "",
    provider: "",
    assistantOutputBlocks: 0,
    settlementNoticeQueued: false,
  };
}

function timeoutResult(subagentId, timeoutMs) {
  return {
    subagentId,
    state: "timeout",
    outcome: "unknown",
    stopReason: "timeout",
    timeoutMs,
    runId: "",
    provider: "",
    assistantOutputBlocks: 0,
    settlementNoticeQueued: false,
  };
}

/**
 * Read the direct-child catalog of one parent Session.
 *
 * DSH 0.3 removed `ctx.subagents.listChildren()`. The public replacement is
 * the same durable `subagentCatalog` projection that the old service method
 * read: a live Session's data view serves it directly, and a Session that is
 * not live is observed through `ctx.sessionQuery`. Older releases keep the
 * service method, so both shapes are supported.
 *
 * @param {object} ctx
 * @param {object} parent - the calling Agent.
 * @param {AbortSignal | undefined} signal
 * @returns {Promise<Array<object>>} direct catalog entries.
 */
async function listDirectChildren(ctx, parent, signal) {
  const legacy = ctx.subagents?.listChildren;
  if (typeof legacy === "function") {
    return legacy.call(ctx.subagents, parent.id, signal);
  }

  const projections = ctx.sessionProjections;
  const readCatalog = (subject) => {
    if (typeof projections?.getProjections !== "function") return undefined;
    const snapshot = projections.getProjections(subject, ["subagentCatalog"]);
    if (snapshot === undefined) return undefined;
    if (snapshot.error !== undefined) throw snapshot.error;
    return snapshot.values?.subagentCatalog;
  };

  signal?.throwIfAborted();
  const live = parent?.session;
  if (live !== undefined) {
    const entries = readCatalog(live);
    if (entries !== undefined) {
      signal?.throwIfAborted();
      return entries;
    }
  }

  const query = typeof ctx.get === "function" ? ctx.get("sessionQuery") : undefined;
  if (query === undefined || typeof query.observeSession !== "function") {
    throw new Error(
      "trellis_wait requires the sessionQuery service (or a live parent Session) to read the subagent catalog.",
    );
  }
  const observation = await query.observeSession(
    parent.id,
    signal === undefined ? undefined : { signal },
  );
  try {
    const entries = observation.projections?.values?.subagentCatalog;
    if (entries === undefined) {
      throw new Error("trellis_wait requires the registered subagentCatalog projection.");
    }
    signal?.throwIfAborted();
    return entries;
  } finally {
    const dispose = observation[Symbol.dispose] ?? observation[Symbol.asyncDispose];
    if (typeof dispose === "function") await dispose.call(observation);
  }
}

/** Catalogs prove ownership, not residency or successful completion. */
function childActivity(ctx, parent, child) {
  if (child.kind === "child") {
    if (["running", "inactive"].includes(child.activity)) return child.activity;
    throw new Error("DSH returned an unsupported child activity.");
  }
  const sessions = ctx.get?.("sessions");
  if (typeof sessions?.get !== "function") {
    throw new Error("trellis_wait requires the session store to check catalog child residency.");
  }
  const live = sessions.get(child.id);
  if (live === undefined) return "inactive";
  const header = live.header;
  if (header.parentSession !== parent.id || header.origin !== "subagent" ||
      header.createdAt !== child.createdAt) {
    throw new Error("trellis_wait child lifecycle no longer matches its parent catalog.");
  }
  return "running";
}

/** Register the Trellis-only, event-driven subagent wait tool. */
export function registerWaitTool(ctx) {
  const lifetime = new AbortController();
  const unregister = ctx.tools.register(
    defineTool({
      name: "trellis_wait",
      description:
        "Wait efficiently for one direct background Trellis subagent after independent work is exhausted. This is an event-driven synchronization barrier over DSH's native settlement lifecycle. Use the subagent id returned by `subagent`; never replace this with shell sleep, polling, or job_output. On DSH rc.8+, an idle parent can instead yield and be woken by the native settlement notice.",
      parameters: {
        subagent_id: {
          type: "string",
          required: true,
          description:
            "Direct continuable subagent id returned by the `subagent` tool.",
        },
        timeout_ms: {
          type: "number",
          description:
            "Optional wait budget in milliseconds. 0 or omitted waits until settlement; a timeout returns state=timeout, outcome=unknown.",
        },
      },
      output: {
        schema: {
          type: "object",
          additionalProperties: false,
          properties: {
            subagentId: { type: "string", required: true },
            state: { type: "string", required: true },
            outcome: { type: "string", required: true },
            stopReason: { type: "string", required: true },
            runId: { type: "string", required: true },
            provider: { type: "string", required: true },
            assistantOutputBlocks: { type: "number", required: true },
            timeoutMs: { type: "number" },
            settlementNoticeQueued: {
              type: "boolean", required: true,
              description: "Compatibility field: false means notice delivery is unverified, not proven absent.",
            },
          },
        },
        render(_args, value) {
          if (value.state === "timeout") {
            return [
              {
                type: "text",
                text: `subagent ${value.subagentId} did not settle within ${value.timeoutMs} ms; no completion was proven. Inspect its transcript or wait again with a larger timeout_ms.`,
              },
            ];
          }
          if (value.state === "already-inactive") {
            return [
              {
                type: "text",
                text: `subagent ${value.subagentId} is already inactive; no stop reason can be proven from the catalog snapshot, so inspect its transcript or an already-visible settlement notice before passing a gate`,
              },
            ];
          }
          if (value.outcome !== "completed") {
            return [
              {
                type: "text",
                text: `subagent ${value.subagentId} settled with ${value.outcome} (${value.stopReason}); do not treat this gate as passed; settlement notice delivery is unverified`,
              },
            ];
          }
          return [
            {
              type: "text",
              text: `subagent ${value.subagentId} completed; settlement notice delivery is unverified; inspect its report or transcript before passing a dependent gate`,
            },
          ];
        },
      },
      async execute(args, exec) {
        lifetime.signal.throwIfAborted();
        const parent = exec.agent;
        if (!parent)
          throw new Error(
            "trellis_wait requires a calling agent (exec.agent was undefined)",
          );
        const timeoutMs =
          typeof args.timeout_ms === "number" && args.timeout_ms > 0
            ? args.timeout_ms
            : 0;
        const timeoutController = timeoutMs > 0 ? new AbortController() : null;
        const timer = timeoutController === null
          ? null
          : setTimeout(() => timeoutController.abort(new Error("trellis_wait timeout")), timeoutMs);
        const signals = [lifetime.signal];
        if (exec.signal) signals.push(exec.signal);
        if (timeoutController !== null) signals.push(timeoutController.signal);
        const signal = AbortSignal.any(signals);
        const onTimeout = () => timeoutController?.signal.aborted === true;

        // Install the listener before reading the durable catalog so settlement
        // cannot slip through the validation/read-to-wait window.
        const waiter = createSettlementWaiter(
          parent.ctx,
          args.subagent_id,
          signal,
        );
        try {
          signal.throwIfAborted();
          const entries = await listDirectChildren(ctx, parent, signal);
          signal.throwIfAborted();
          const child = entries.find(
            (entry) =>
              (entry.kind === "child" || entry.kind === undefined) &&
              entry.mode === "continuable" &&
              entry.id === args.subagent_id,
          );
          if (child === undefined) {
            throw new Error(
              `trellis_wait can only wait for a direct continuable subagent of this session: ${args.subagent_id}`,
            );
          }
          // Preserve a proven event captured during the asynchronous lookup.
          if (waiter.result()) return settledResult(args.subagent_id, waiter.result());
          if (childActivity(ctx, parent, child) === "inactive") {
            waiter.cancel();
            return inactiveResult(args.subagent_id);
          }

          const info = await waiter.promise;
          return settledResult(args.subagent_id, info);
        } catch (error) {
          waiter.cancel();
          if (onTimeout()) return timeoutResult(args.subagent_id, timeoutMs);
          throw error;
        } finally {
          if (timer !== null) clearTimeout(timer);
        }
      },
    }),
  );
  return () => {
    if (lifetime.signal.aborted) return;
    lifetime.abort(new Error("Trellis wait tool was unloaded; no child completion was proven."));
    unregister();
  };
}
