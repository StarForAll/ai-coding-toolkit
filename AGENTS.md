# AGENTS.md

This file provides project-level instructions for AI assistants working in this repository.

## Repository Scope

This repository is a **meta-project** for authoring, validating, and distributing AI-assisted development workflow assets. It is not a runnable application.

Primary asset types:

- **Markdown** specs, templates, checklists, examples, and workflow docs
- **YAML/TOML** configuration and metadata
- **Python** and **Shell** automation
- **Skill**, **agent**, and **command** assets for multiple AI tools

## Current Repository Shape

- `trellis-library/`: reusable source library plus validation, assembly, and sync tooling
- `.trellis/`: project-local Trellis workflow runtime and maintenance layer: `workflow.md`, `spec/`, `tasks/`, `workspace/`, `scripts/`, runtime state, library sync metadata, and managed-file hash tracking
- `skills/`: skill source assets maintained in this repo
- `.agents/`: shared deployment layer scanned by compatible skill loaders; in this repository it is currently populated by shared Trellis skills under `.agents/skills/`
- `.claude/`, `.codex/`: current platform integration and deployment layer for this repository (the Trellis 0.7.0 upgrade retired `.opencode/` and `.qoder/`; `.kiro/` is not deployed here either). `.agents/skills/` above is the shared skill layer Codex consumes.
- `agents/`: source agent asset layer with real repo-authored agent directories plus authoring templates; it is not the live source of truth for the managed Trellis native agent trio
- `commands/`: repo-root command/source-helper layer; currently still mostly scaffold docs, but it already includes shared shell helper assets and should not be confused with the workflow-local command product source
- **wf version number is human-driven only**: `wf` is not yet usable; its current version is whichever `docs/workflows/wf/README.md` declares as the target version (that row is the single fact). Commits, rounds and reviews must not bump it. Only a human request changes it, in the same batch as the README target version, the build `--version` and the release tag.
- current workflow product source tree: `docs/workflows/wf/` is the module-source path for the `wf` module (`payload/`, `skills/`, `dev-manifest.json`); the legacy module that used to live there was retired on 2026-10-28, and the current source tree is a full module source. `docs/workflows/wf-release/` is its generated release tree (never hand-edited). `docs/workflows/wf-cli/` is the system-level `wf` command distribution package; it is installed from the registered Forgejo release tag and is never deployed into a target project
- `.trellis/.template-hashes.json`: drift-tracking record for Trellis-managed deployment files across platform directories

## Common Commands

```bash
# Validate trellis-library manifest and asset sync
/softwares/python/bin/python3 trellis-library/cli.py validate --strict-warnings

# Validate wf docs/help consistency
python3 scripts/validate-wf-docs.py

# Validate skills structure
./scripts/validate-skills.sh

# Run CLI unit tests
/softwares/python/bin/python3 -m unittest trellis-library/tests/test_cli.py

# Run the wf public-entry acceptance suite (real project + deployed CLI, not a unit test)
python3 scripts/tests/wf_acceptance/run.py

# Install the tracked git hooks (pre-push verifies pushed plugin bundles)
./scripts/install-git-hooks.sh

# Get session context and active task inventory
/softwares/python/bin/python3 ./.trellis/scripts/get_context.py
/softwares/python/bin/python3 ./.trellis/scripts/task.py list
```

## Working Rules

- Read the relevant `.trellis/spec/` guidance before editing. For documentation and instruction changes, start with `.trellis/spec/docs/index.md` and `.trellis/spec/guides/index.md`.
- Treat this repository as the workflow authoring source project, not a target project that consumes installed workflow assets.
- Distinguish source assets, deployed tool copies, task-local runtime artifacts, and target-project outputs. Do not describe one layer as another.
- `AGENTS.md` carries long-lived project rules. Session/task context comes from `.trellis/` plus platform hooks/plugins, not from this file alone.
- For sub-agents, context may be pushed by platform-specific `inject-subagent-context` hooks/plugins or pulled by the agent definition itself, depending on the platform. When dispatching Trellis sub-agents from the main session, follow `.trellis/workflow.md`'s required `Active task: <task path>` prompt prelude so hookless or self-loading platforms resolve the correct task context.
- This repository authors workflow assets; consuming target projects receive extra install-time surfaces. One example is the installer-managed `workflow-nl-routing` AGENTS block, which belongs to installed target projects rather than this source authoring repository unless the authoring contract changes.
- If you edit the project root README, update `README.md` and `README.en.md` together.
- Keep `.trellis/workspace/` journal files under 2000 lines.
- Run the relevant validation commands before claiming completion.
- `dsh-trellis` is installed from git in some environments, and git dependencies never run
  `prepack`: `dsh-plugins/dsh-trellis/lib/client.js` must be built and committed before pushing.
  The tracked pre-push hook (`.git/hooks/pre-push` -> `scripts/git-hooks/pre-push`, installed by
  `./scripts/install-git-hooks.sh`) runs for any pushed plugin under `dsh-plugins/`: it rebuilds
  every plugin that declares a `build:client` script (today only `dsh-trellis`) and then requires
  that plugin's worktree to be clean. Plugins that commit their client bundle as source (today
  `dsh-default-prompt`) are not rebuilt; the hook requires their worktree to be clean already, so
  an edited-but-uncommitted bundle cannot be pushed as the old file. Do not bypass it with
  `--no-verify` unless you have rebuilt and committed the bundle yourself.
- When this repository's Trellis workflow or platform-integration behavior changes, use the same change/review to manually re-check the guidance outside this file's `TRELLIS:START` / `TRELLIS:END` block against `.trellis/workflow.md`, `.codex/config.toml`, and the relevant `trellis-*` skills so local summary text does not drift from the managed workflow.
- The official Trellis upstream checkout (for example `~/projects/other/Trellis`) is a **read-only reference**: this environment has no permission to modify it. Design and fix Trellis plugins/workflows only inside this repository's own assets; record upstream behavior differences as observations/boundaries, not as issues to fix, and do not propose upstream patches.

## Language Policy

- `trellis-library/` assets: **English** (enforced by manifest `default_language`)
- Project documentation: Chinese or English per context

## Platform Notes

- In this repository, project-local Trellis skills, agents, and command-like entrypoints are typically referenced with the `trellis-...` form, for example `trellis-check`, `trellis-before-dev`, and `trellis-continue`.
- Some workflow product docs may describe target-project CLI entrypoints such as `/trellis:...` or `trellis/...`; treat those as installed target-project surfaces, not the default invocation form for this repository.
- Trellis 0.5+ provides native `trellis-research`, `trellis-implement`, and `trellis-check` agents directly. The workflow no longer deploys or manages its own agent overlay; it only migrates legacy bare-name files (e.g. `research.md`) to the Trellis-native `trellis-*` naming convention during install/upgrade.
- Platform agent formats differ: Claude Code uses Markdown wrappers, Codex uses TOML. (Upstream also supports OpenCode/Qoder Markdown wrappers and Kiro JSON+hooks, but this repository does not deploy those platforms.)
- For workflow maintenance, compare rendered agent copies against the shared source plus renderer contract, not only by cross-platform string equality; small platform-localized wording or path examples may differ. Only the Claude Code and Codex renderings still exist in this repository.
- Claude Code pushes sub-agent context via its `.claude/hooks/inject-subagent-context.py` PreToolUse hook. Codex consumes the same shared script through `.codex/hooks/inject-subagent-context.py` on its native `SubagentStart` event, and its agent `.toml` files keep a child-side self-loading fallback.
- Codex relies on `AGENTS.md`, `.codex/config.toml`, `.codex/hooks.json`, `.agents/skills/`, and `.codex/agents/`; do not assume a project-level `/trellis:...` command directory exists there. The `.codex/` project layer only becomes effective when the repo is trusted, the user-level hooks feature is enabled, and installed hooks pass Codex's one-time `/hooks` approval.
- When `.trellis/config.yaml` keeps `codex.dispatch_mode: inline` (the current default in this repository), the main Codex session must not use agents at all. This is an absolute rule: do not call generic platform agents such as `spawn_agent`, `explorer`, or `worker`, and do not manually invoke `.codex/agents/trellis-*`. Stay inline in the main session unless the project explicitly switches Codex to `sub-agent`.
- Use Trellis native `finish-work` as the normal close-out path in this repository after the workflow's required code-commit step. `add_session.py` is the underlying session-recording step used by that flow and a manual fallback when explicitly needed; do not introduce repo-local helper-based close-out flows unless the platform contract is explicitly changed.
- On ZCode, keep the session cwd exactly at the repository root: never run a bare `cd <subdir>` (use absolute paths or `(cd <subdir> && <cmd>)` subshells, and `cd` back before ending a turn if drifted). Hook commands are locally hardened against cwd drift (see the hardening record in `.trellis/spec/platforms/zcode-workflow-behavior.md`), so drift no longer deadlocks the session, but it still silently degrades Trellis context injection and misresolves relative-path commands.

<!-- TRELLIS:START -->
# Trellis Instructions

These instructions are for AI assistants working in this project.

This project is managed by Trellis. The working knowledge you need lives under `.trellis/`:

- `.trellis/workflow.md` — development phases, when to create tasks, skill routing
- `.trellis/spec/` — package- and layer-scoped coding guidelines (read before writing code in a given layer)
- `.trellis/workspace/` — per-developer journals and session traces
- `.trellis/tasks/` — active and archived tasks (PRDs, research, jsonl context)

If a Trellis command is available on your platform (e.g. `/trellis:finish-work`, `/trellis:continue`), prefer it over manual steps. Not every platform exposes every command.

If you're using Codex or another agent-capable tool, additional project-scoped helpers may live in:
- `.agents/skills/` — reusable Trellis skills
- `.codex/agents/` — optional custom subagents

Managed by Trellis. Edits outside this block are preserved; edits inside may be overwritten by a future `trellis update`.

<!-- TRELLIS:END -->
