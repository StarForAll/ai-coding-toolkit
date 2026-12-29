# Validation record — dsh-trellis 0.3.0 (DSH 0.4.0-rc.2 runtime baseline)

- Date: 2026-12-29
- Version: `0.2.0` → `0.3.0`
- Round type: runtime-compatibility upgrade. Declared Host floor moved to
  `0.4.0-rc.2`; no Trellis-facing behavior or settings field changed.

## Scope and origin

The installed DSH runtime is now `0.4.0-rc.2`. The profile still loads the
previously installed `dsh-trellis@0.2.0` snapshot until the user commits,
pushes, and reinstalls the git dependency. This round updates the source tree
only: the declared Host floor, toolchain pins, tests, client bundle, and
documentation. No git commit or profile reinstall was performed here.

## Design decisions

- **Narrow the claim, not only the range.** `engines.dsh` and every Host peer
  now name `^0.4.0-rc.2` alone. Widening the previous range would have admitted
  the new host while leaving the old host matrix untested.
- **Follow the host's Node floor.** `engines.node` is now
  `^24.22.3 || >=26.13.1`, matching DSH 0.4.
- **Keep the integration paths.** The 0.4 upgrade guides from `v0.3.0-rc.3`
  through `v0.4.0-rc.2` do not rename or remove the Session, projection,
  subagent, settings, shell-env, command, web-route, tool, or client-slot
  surfaces this plugin uses. The only fixture adjustment is removing the
  retired `SubagentCapabilities.outputSchema` field from two test providers.
- **Rebuild the committed client bundle.** The client registration form
  `window.__ModuleLoader__.load({ id, factory })` is still accepted by the
  0.4 client module loader; `pnpm run build:client` restamps
  `PLUGIN_VERSION = "0.3.0"`.

## Changed files

| File | Change |
| --- | --- |
| `package.json`, `pnpm-lock.yaml` | Version `0.3.0`; `engines.dsh`/Host peers `^0.4.0-rc.2`; `engines.node` `^24.22.3 \|\| >=26.13.1`; Cordis 4.3.0, Schemastery 3.21.0, Loader/Include 1.3.0; DSH dev dependencies on `0.4.0-rc.2`. |
| `scripts/compat-hosts.mjs`, `test/client-bundle.test.js`, `test/compat-hosts.test.js` | Matrix reduced to `0.4.0-rc.2` with exact toolchain pins; Host range assertion updated. |
| `test/native-catalog.test.js`, `test/native-activation.test.js` | Removed `outputSchema: false` from test provider capability fixtures. |
| `lib/client.js`, `lib/client.js.map` | Rebuilt; `PLUGIN_VERSION = "0.3.0"`. |
| `README.md`, `LOCAL_CHANGES.md`, `.trellis/spec/platforms/dsh-workflow-behavior.md` | 0.3.0 changelog, compatibility paragraph, and current host notes. |
| `docs/validation-dsh-0.4.0-rc.2.md` | Host-upgrade record: guide items reviewed/applied and surfaces checked. |

## Verification

- Full suite: `node --test "test/*.test.js"` → **361 tests, 361 pass, 0 fail,
  0 skipped**.
- Isolated host fixture: `pnpm run test:compat` → **361 tests, 361 pass, 0 fail,
  0 skipped**.
- Client build: `pnpm run build:client` → `lib/client.js` 79.58 kB, map
  33.55 kB, `PLUGIN_VERSION = "0.3.0"`.
- Package resolution: Cordis 4.3.0, Schemastery 3.21.0, Loader/Include 1.3.0,
  React/React DOM 19.3.1, all DSH packages `0.4.0-rc.2`; `pnpm-lock.yaml`
  contains no `0.3.0-rc.2` entries.
- Admission: `evaluatePluginCompatibility(package.json, {}, "0.4.0-rc.2")` from
  the installed `@deepseek-ai/dsh-app-boot` returns `undefined`; the same call
  with `"0.3.0-rc.2"` returns the expected `engines.dsh: ^0.4.0-rc.2` refusal.
- `engines.dsh` equals the single Host peer range, and
  `test/client-bundle.test.js` pins that agreement.

## Boundaries and not covered

- The running Web profile still loads the `0.2.0` snapshot. The user will
  commit, push, reinstall the git dependency, and restart DSH; live profile
  activation and the settings page remain to be checked after that reinstall.
- `test:compat` validates an isolated registry fixture, not the live profile
  composition.
- Hosts before 0.4 are not claimed. Code paths for older hosts remain but were
  not verified here; users needing them should stay on `0.2.0`.
- The version monitor's upstream lookups and desktop notification path were
  not exercised against the network; their unit coverage is unchanged.
