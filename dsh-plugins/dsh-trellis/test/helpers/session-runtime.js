import { Context } from "@deepseek-ai/cordis";
import PersistedSessionDataService from "@deepseek-ai/dsh-session-data-persisted";
import SessionStore from "@deepseek-ai/dsh-session-store";
import { SessionProjectionRegistry } from "@deepseek-ai/dsh-session-projection";

/**
 * Real host services: Session data and replay, checkpointing, committed-event
 * drive, and the store that publishes live Sessions.
 *
 * DSH 0.3 moved writable Session data behind `ctx.sessionData` and turned
 * `@deepseek-ai/dsh-session` into a non-plugin package; the store now owns
 * entry and announcement. The persisted data provider without a mounted
 * persistence backend keeps every event in memory, which is exactly what a
 * unit-test host needs.
 */
export async function sessionRuntime(t) {
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  await ctx.plugin(PersistedSessionDataService).await();
  await ctx.plugin(SessionProjectionRegistry).await();
  await ctx.plugin(SessionStore).await();
  return ctx;
}

/**
 * Create, enter, and announce one live Session, disposing it with the context.
 *
 * @param {import("@deepseek-ai/cordis").Context} ctx
 * @param {string} id
 * @param {{meta?: object, seed?: unknown[], inheritedEventCount?: number}} [options]
 * @returns {Promise<any>} the live Session.
 */
export async function createSession(ctx, id, options = {}) {
  const data = await ctx.sessionData.create(id, options.meta, {
    ...(options.seed === undefined ? {} : { seed: options.seed }),
    ...(options.inheritedEventCount === undefined
      ? {}
      : { inheritedEventCount: options.inheritedEventCount }),
  });
  const session = ctx.sessions.prepare(data, { mode: "create" });
  await data.flush();
  const detach = ctx.sessions.enter(session);
  ctx.effect(() => detach, `test.session.${String(id)}`);
  ctx.sessions.announce(session);
  return session;
}

/**
 * Fork one live Session through its data (DSH 0.3 replaced store forks).
 *
 * @param {import("@deepseek-ai/cordis").Context} ctx
 * @param {{id: string, readonlyView?: Function}} parent
 * @param {string} childId
 * @param {{at?: number, meta?: object}} [options]
 * @returns {Promise<any>}
 */
export async function forkSession(ctx, parent, childId, options = {}) {
  const at = options.at ?? parent.seq - 1;
  const data = await parent.readonlyView().fork(childId, {
    at,
    ...(options.meta === undefined ? {} : { meta: options.meta }),
  });
  const session = ctx.sessions.prepare(data, { mode: "create" });
  await data.flush();
  const detach = ctx.sessions.enter(session);
  ctx.effect(() => detach, `test.session.${String(childId)}`);
  ctx.sessions.announce(session);
  return session;
}
