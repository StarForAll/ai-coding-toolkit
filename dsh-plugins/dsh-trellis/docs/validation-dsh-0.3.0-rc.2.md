# DSH 0.3.0-rc.2 compatibility validation

Validated locally on Linux / Node 26.15.0 / pnpm 10.33.0 on 2026-12-15, using the
working tree that became dsh-trellis `0.2.0`. This records local checks, not a
remote CI or publication result. The running DSH installation is `0.3.0-rc.2`.

## Why the floor moved instead of widening a range

The carrier's code used several DSH surfaces that 0.3 renamed, moved, or
removed: Session state now lives on `ctx.sessionData`, Session creation goes
through Session data plus store entry/announcement, tool execution requires an
explicit root registry, and `ctx.subagents.listChildren()` no longer exists.
Widening `engines.dsh` alone would claim compatibility the code did not have, so
this release keeps only `^0.3.0-rc.2` in `engines.dsh` and every Host peer, and
the compat matrix was reduced to that host/toolchain.

Exact fixture: DSH packages `0.3.0-rc.2`, Cordis `4.2.0`, Schemastery `3.20.0`,
Loader `1.2.0`, Include `1.2.0`, React/React DOM `19.3.1`, Node `>=24.22.3`.

## Guide items applied

| Guide item | What changed here |
| --- | --- |
| `v0.2.1-rc.2/session-projection-handles` | Registration still uses the callable-returning `ctx.sessionProjections.register()` (release path), but reads now use the Session data view (`session.readonlyView().getState(key)`) instead of the deprecated registry-level `stateOf`. A released unit reports `meta.registered === false` and is treated as unregistered, so a frozen cell cannot suppress a new message. |
| `v0.2.1-rc.2/subagent-service-methods` | `trellis_wait` no longer calls `ctx.subagents.listChildren()`. It reads the durable `subagentCatalog` projection from a live parent Session, falling back to one `ctx.sessionQuery.observeSession()` for a non-live parent, and keeps `ctx.sessions` for residency. |
| `v0.2.3-alpha.2/tool-registry-roots` | Verification harnesses mount `@deepseek-ai/dsh-tool-registry-native`; the plugin's `defineTool`/`ctx.tools.register` usage and `tools/pre-execute`/`tools/post-execute` contracts needed no change. |
| `v0.2.3-alpha.2/react-19-client-runtime` | `react` / `react-dom` dev dependencies moved to `19.3.1`; the client bundle still keeps React external and was rebuilt. |
| `v0.2.3-alpha.2/theme-standard-prop`, `responsive-standard-props` | The client components do not build Slot props by hand (they consume the injected `t`/`scope` shares), so no `useTheme`/`useMediaQuery`/`useMobile` additions were needed. |
| `v0.2.3-alpha.2/client-module-metadata` | The bundle keeps the `__ModuleLoader__.load({ id, factory })` registration form the 0.3 loader still accepts. It injects its stylesheet itself through its own `<style data-plugin data-plugin-css>` element; the renderer's newer metadata stylesheet installation only applies to compiled CSS imports, which this plugin does not use. |
| `v0.2.3-alpha.3/session-store-package`, `session-data-package`, `session-construction-data` | Tests create Sessions with `ctx.sessionData.create(id, meta, { seed, inheritedEventCount })`, then `ctx.sessions.prepare/enter/announce`; forks go through `data.fork()`. |
| `v0.2.3-alpha.4/session-state-map` | Host state registration/read follows `ctx.sessionData`; checkpoint/restore tests were replaced by data-view state reads plus explicit fold replay. |
| `v0.2.3-alpha.4/agent-creation-registry`, `declarative-agent-config` | Agents are created through `ctx.agents.create({ sessionId, parentSession, origin, delegationDepth })`; `AgentLoop` is mounted without the removed `agents` config. |
| `v0.2.3-alpha.4/subagent-continuable-provider` | The local test provider declares `continuable: true` with `inheritsParentContext: false`; activations pass task options directly (`parent`, `prompt`, `maxDepth`) instead of a nested `request`. |
| `v0.2.3-alpha.4/session-projection-publication`, `session-projection-stopped-units` | Read paths accept `meta.error` by rethrowing the stopped unit's error; the plugin does not depend on frame counts. |
| `v0.2.3-alpha.1/node-24-22-3` | `engines.node` raised to `>=24.22.3` to match the host's supported Node floor. |
| `v0.2.2-rc.2/connection-page-peer` | The two same-origin Host routes keep the default `required` authentication; the authenticated browser page fetches them same-origin, and the cross-site guard is unchanged. |
| `v0.2.2-rc.3/settings-section-plugins-page` | `@deepseek-ai/dsh-client-ui-settings-plugins` was removed from `dsh.client.inject` and dev dependencies; the page still registers `settings.section`. |

## Guides reviewed but not applied

| Guide item | Reason |
| --- | --- |
| `v0.3.0-alpha.1/client-ui-rewind-removed`, `v0.3.0-rc.1/cua-bundle-retired`, `v0.3.0-rc.2/cua-native-cleanup` | The plugin never used rewind or Computer Use. |
| `v0.2.3-alpha.4/exec-host-rename`, `exec-host-ssh-*` | The plugin reads `ctx.workingDirectory` and shell-env contributors, not execution-host configuration. |
| `v0.2.3-alpha.4/working-directory-context-plugin` | The plugin reads the working-directory service directly; it does not consume the model-visible `Current working directory` line. |
| `v0.2.3-alpha.3/tool-call-parent`, `models-remote`, `chat-node-presentation-hook` | No use of `ToolExecutionInput.parent`, model remotes, or chat node renderers. |
| `v0.2.3-alpha.2/general-settings-group-slots`, `session-panel-*`, `slot-class-name-props`, `factory-content-roots` | The plugin registers its own `settings.section` page and a `shell.overlay` banner; it does not replace built-in settings rows or depend on slot DOM roots. |
| `v0.2.2-alpha.2/projection-event-frames`, `projection-snapshot-scope` | The plugin registers host-only units and reads them through the data view; it does not consume projection frames. |
| `v0.2.1-rc.3/subagent-runtime-ownership`, `v0.2.2-alpha.3/subagent-names` | No direct Agent-factory ownership parameters or name-addressed control calls are used. |

## Checks run

- `node --test "test/*.test.js"` → 361 tests, 361 pass, 0 fail, 0 skipped.
- `pnpm run test:compat` (isolated copy installed from the registry for the
  single supported host) → 361 tests, 361 pass, 0 fail, 0 skipped.
- `pnpm run build:client` → `lib/client.js` 79.58 kB, map 33.55 kB,
  `PLUGIN_VERSION = "0.2.0"`.
- Admission: `evaluatePluginCompatibility(manifest, {}, "0.3.0-rc.2")` from the
  installed `dsh-app-boot` returns `undefined`; the retired `0.1.9` manifest
  returns the `engines.dsh` refusal, confirming the toolchain compares the new
  requirement.
- Real-service activation: `lib/index.js` mounts in a Cordis composition with
  the real commands, shell-env, tools, native tool root, subagent, session-data
  provider, store, and projection registry, reaches the active state, and
  registers `trellis_wait`.

## Boundaries

- The running Web profile still loads the previously installed `0.1.9` snapshot;
  this round changed the source tree only. The plugin takes effect after the
  user commits/pushes and reinstalls the git dependency (see the carrier spec).
- `test:compat` proves the isolated fixture, not a live profile composition. The
  live check still needs the profile reinstall and a DSH restart.
- Older hosts (`0.2.x` and earlier) are no longer claimed or verified. Their
  compatibility branches remain in the code for readability but are not part of
  this release's validation.
