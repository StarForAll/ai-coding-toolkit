# Validation record — dsh-trellis 0.2.0 (DSH 0.3.0-rc.2 runtime baseline)

- Date: 2026-12-15
- Version: `0.1.9` → `0.2.0`
- Round type: runtime-compatibility upgrade. Declared Host floor moved to
  `0.3.0-rc.2`; no Trellis-facing behavior or settings field changed.

## Scope and origin

The installed DSH runtime is now `0.3.0-rc.2`, and the profile refused
`dsh-trellis@0.1.9` because `engines.dsh` excluded it. The refusal was correct:
the plugin used surfaces that 0.3 removed or moved, so this round applies the
upgrade guides to the code and tests instead of granting a version exemption.
The source tree was changed only; the user will commit, push, and reinstall the
git dependency, then restart DSH.

## Design decisions

- **Narrow the claim, not only the range.** `engines.dsh` and every Host peer now
  name `^0.3.0-rc.2` alone. Widening the previous union would have admitted the
  new host while leaving the old host matrix untested and the code split across
  two state models.
- **Read state from its new owner.** DSH 0.3 moved registered Session state to
  `ctx.sessionData`; the plugin reads it through the Session data view and
  treats a released generation (`meta.registered === false`) as unregistered.
  The registry-level `stateOf` remains only as a fallback for older code paths.
- **Replace the removed subagent lookup with its durable source.**
  `ctx.subagents.listChildren()` is gone; the wait tool reads the
  `subagentCatalog` projection (live parent first, `ctx.sessionQuery` on a cold
  parent) and still verifies residency through `ctx.sessions`.
- **Keep the client registration form.** The 0.3 loader still accepts the
  `__ModuleLoader__.load({ id, factory })` bundle form; the new stylesheet
  metadata only affects compiled CSS imports, which this plugin does not use, so
  a rebuild plus the removed-package cleanup was sufficient.

## Changed files

| File | Change |
| --- | --- |
| `package.json`, `pnpm-lock.yaml` | `0.2.0`; `^0.3.0-rc.2` Host ranges; `engines.node >=24.22.3`; optional peers for `dsh-session-data`/`dsh-session-query`; Cordis 4.2.0, Schemastery 3.20.0; DSH dev deps on `0.3.0-rc.2`; test-only `dsh-session-data-persisted`, `dsh-session-store`, `dsh-session-query-sqlite`, `dsh-tool-registry-native`, `dsh-working-directory`, `dsh-fs-local`; removed `dsh-client-ui-settings-plugins`. |
| `lib/message-projection.js` | `projectionStateOf()` data-view read; released-generation handling; registry read kept as fallback. |
| `lib/subagent-identity.js` | Label lookup through the same data-view read. |
| `lib/wait-tool.js` | `listDirectChildren()`: live `subagentCatalog` read, `ctx.sessionQuery` fallback, legacy service method only as a fallback. |
| `lib/client.js`, `lib/client.js.map` | Rebuilt; `PLUGIN_VERSION = "0.2.0"`. |
| `test/helpers/session-runtime.js` | Session-data provider, store, projection registry; `createSession`/`forkSession`. |
| `test/helpers/agent-runtime.js` | Native tool registry, persisted Session data, store; `createAgent`. |
| `test/*.test.js` | Session/agent construction, projection reads, checkpoint assertions, tool-update projection, subagent activation/provider shape, and the old DSH-0.2 recovery test updated to the 0.3 contracts. |
| `scripts/compat-hosts.mjs`, `test/compat-hosts.test.js` | Matrix reduced to `0.3.0-rc.2` with exact toolchain pins. |
| `README.md`, `LOCAL_CHANGES.md`, `docs/validation-dsh-0.3.0-rc.2.md` | 0.2.0 documentation and host-upgrade record. |

## Verification

- Full suite: `node --test "test/*.test.js"` → **361 tests, 361 pass, 0 fail,
  0 skipped**.
- Isolated host fixture: `pnpm run test:compat` → **361 tests, 361 pass, 0 fail,
  0 skipped** in `/tmp/dsh-trellis-compat-0.3.0-rc.2-*`.
- Client build: `pnpm run build:client` → `lib/client.js` 79.58 kB, map
  33.55 kB, `PLUGIN_VERSION = "0.2.0"`.
- Package resolution: Cordis 4.2.0, Schemastery 3.20.0, Loader/Include 1.2.0,
  React/React DOM 19.3.1, all DSH packages `0.3.0-rc.2`.
- `engines.dsh` now equals the single Host peer range, and
  `test/client-bundle.test.js` pins that agreement.
- Startup admission: `evaluatePluginCompatibility(package.json, {},
  "0.3.0-rc.2")` from the installed `@deepseek-ai/dsh-app-boot` returns
  `undefined` (no unmet requirement); the same call on the `0.1.9` manifest
  returns the expected `engines.dsh` refusal.

## Boundaries and not covered

- The running Web profile still loads the `0.1.9` snapshot. No live profile
  reinstall or DSH restart was performed in this round by design; startup
  admission and the real settings page remain to be checked after the reinstall.
- `test:compat` validates an isolated registry fixture, not the live profile
  composition.
- Historical host compatibility (`0.1.x` / `0.2.x`) is not claimed. Code paths
  for those hosts remain but were not verified here; users needing them should
  stay on `0.1.9`.
- The version monitor's upstream lookups and the desktop notification path were
  not exercised against the network in this round; their unit coverage is
  unchanged.
