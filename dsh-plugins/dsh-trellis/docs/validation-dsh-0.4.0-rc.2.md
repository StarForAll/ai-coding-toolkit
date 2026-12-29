# DSH 0.4.0-rc.2 compatibility validation

Validated locally on Linux / Node 26.15.0 / pnpm 12.31.0 on 2026-12-29, using
the working tree that became dsh-trellis `0.3.0`. This records local checks,
not a remote CI or publication result. The running DSH installation is
`0.4.0-rc.2`.

## Why the floor moved instead of widening a range

The upgrade guides from `v0.3.0-rc.3` through `v0.4.0-rc.2` were checked
against every DSH surface this carrier names. No guide item requires changing
the plugin's Host or Client integration paths; the runtime toolchain and Node
floor moved, and one test fixture still carried the retired
`SubagentCapabilities.outputSchema` field. Widening `engines.dsh` alone would
claim compatibility with the retired 0.3 matrix without verifying it, so this
release keeps only `^0.4.0-rc.2` in `engines.dsh` and every Host peer, and the
compat matrix was reduced to that host/toolchain.

Exact fixture: DSH packages `0.4.0-rc.2`, Cordis `4.3.0`, Schemastery `3.21.0`,
Loader/Include `1.3.0`, React/React DOM `19.3.1`, Node
`^24.22.3 || >=26.13.1` (validated on `26.15.0`).

## Guide items applied

| Guide item | What changed here |
| --- | --- |
| `v0.3.0-rc.4/subagent-results` | Removed `outputSchema: false` from the two test subagent provider capability fixtures; the production plugin never declared `outputSchema` and does not read `SubagentResult.structured`. |
| `v0.4.0-alpha.2/agent-loop-create` | No production change: the plugin does not create agents. Test helpers already create agents through `ctx.agents.create()` and mount the default factory via `dsh-agent-loop`. |

## Guides reviewed but not applied

| Guide item(s) | Reason |
| --- | --- |
| `v0.3.0-rc.3/exec-host-allowed-hosts`, `exec-host-policy-rename`, `exec-host-workspaces`; `v0.3.0-rc.4/ssh-connect-timeout`, `forge-worktree-split`; `v0.4.0-alpha.1/workspace-client-environments`, `workspace-environment`, `workspace-identity-by-id`; `v0.4.0-alpha.2/explicit-hostid-workspace-files`, `workspace-session-stop-session-ids` | The plugin does not use execution-host configuration, forge panels, or workspace storage/UI services. |
| `v0.3.0-rc.3/session-history-events`, `v0.4.0-alpha.2/session-search-remote-stream`, `session-search-service` | The plugin does not use `session/page`, the `session/search` Remote endpoint, or the sidebar/model search tools. `trellis_wait` still uses `ctx.sessionQuery.observeSession()`, which the 0.4 package still exports. |
| `v0.3.0-rc.3/workflow-ralph-removal` | The plugin never registered or called the `workflow`/`ralph` tools, `workflowEngine`, or the retired Ralph bundle. |
| `v0.3.0-rc.4/agent-factory-start`, `agent-request-finish-event`, `session-persistence-deletion-members`, `tool-registry-selector` | The plugin registers no agent factory and listens to no `agent/request-error`; it does not implement a persistence backend. Verification harnesses already mount the native tool root registry, and the plugin's `defineTool`/`ctx.tools.register` usage is unchanged. |
| `v0.3.0-rc.4/credentials-required-at-startup`, `compaction-basic-retain-keys`, `compaction-summary-output-room`, `cua-normalized-coordinates`, `cua-system-input-requests`; `v0.4.0-alpha.1/compaction-pressure-trigger`; `v0.4.0-alpha.2/cua-helper-build`; `pi-ai-*` catalog items | Profile-level or unrelated features; the plugin does not configure compaction, Computer Use, credentials, or pi-ai models. |
| `v0.3.0-rc.4/session-directory-readers` | The client bundle does not import the removed `/client/directories` entry point. |
| `v0.4.0-alpha.1/agent-carrier`, `auxiliary-models`, `cordis-associate-colon`, `cordis-event-options`, `job-registry-detach`, `new-file-preview-removal`, `subagent-parent-options` | The plugin does not use `agentCarrier`, auxiliary-model settings, associated service keys, boolean `ctx.on` listener options, `JobRegistry`, `newFilePreview`, or `parentAgentOptionsForDelegation`. All `ctx.on` calls use two arguments. |
| `v0.4.0-alpha.2/client-commands`, `conversation-scroll-marks`, `cordis-std-timer`, `forge-service-domains`, `input-trigger`, `ptc-remove-execution-mode`, `subagent-fork-step`, `team-menu-default`, `transcript-width-variables` | The plugin has no custom Web composition, conversation scrollport, timer service, forge calls, input-trigger menu, PTC runtime configuration, fork preset selection, team default, or chat transcript renderer. |
| `v0.4.0-alpha.3/llm-type-map-declarations` | This is a JavaScript plugin with no `declare module '@deepseek-ai/dsh-llm'` augmentation; message content, session logs, and runtime exports are unchanged. |
| `v0.4.0-rc.2/new-text-file-permissions` | The plugin's file writes use its own explicit atomic-write path and do not depend on the `write`/`apply_patch` tool permission default. |

## Surface checks

- `dsh-llm` `createUserMessage` remains exported and accepts the plugin's message sources.
- `dsh-settings` still exposes `SettingsForms`; `settings.configure({ auto: false }, fiber)` is unchanged.
- `dsh-commands`, `dsh-shell-env`, `dsh-tools`, and `dsh-host-webserver` keep the `register()` contracts used by the plugin; `defineTool` is unchanged.
- `dsh-session-projection` still registers the plugin's host-only units; state reads use `session.readonlyView().getState(key)` and the `meta.registered`/`meta.error` handling unchanged.
- `dsh-subagent` still publishes `subagent/end` with `stopReason`, `runId`, `provider`, and optional `lastAssistantMessage`; `subagentCatalog` is still registered.
- The Web client still provides `configForms` and accepts `settings.section` / `shell.overlay` registrations; the `__ModuleLoader__.load({ id, factory })` bundle form is still accepted.

## Checks run

- `node --test "test/*.test.js"` → 361 tests, 361 pass, 0 fail, 0 skipped.
- `pnpm run test:compat` (isolated copy installed from the registry for the
  single supported host) → 361 tests, 361 pass, 0 fail, 0 skipped.
- `pnpm run build:client` → `lib/client.js` 79.58 kB, map 33.55 kB,
  `PLUGIN_VERSION = "0.3.0"`.
- Admission: `evaluatePluginCompatibility(manifest, {}, "0.4.0-rc.2")` from the
  installed `@deepseek-ai/dsh-app-boot` returns `undefined`; the same manifest
  against `0.3.0-rc.2` returns the expected `engines.dsh` refusal.

## Boundaries

- The running Web profile still loads the previously installed `0.2.0`
  snapshot; this round changed the source tree only. The plugin takes effect
  after the user commits/pushes and reinstalls the git dependency.
- `test:compat` proves the isolated fixture, not a live profile composition. The
  live check still needs the profile reinstall and a DSH restart.
- Older hosts (`0.3.x` and earlier) are no longer claimed or verified. Their
  compatibility branches remain in the code for readability but are not part of
  this release's validation.
