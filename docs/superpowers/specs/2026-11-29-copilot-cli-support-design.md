# GitHub Copilot CLI support — design

Date: 2026-11-29. Status: approved 2026-11-29; revised after spike (pending owner OK).

## Intent

Chronicle should work in GitHub Copilot CLI (and the GitHub Copilot desktop
app, which runs on the CLI runtime) exactly the way it works in Claude Code:
the MCP tools are available, and every session starts with the project's
latest checkpoint and overview injected. The owner now gets Copilot CLI at
work; public users who live in Copilot need the same. "Make it work like we
do with Claude Code, simple as that."

## Goals

1. **Setup path** (parity with `chronicle setup claude-code` and
   `chronicle setup --global`):
   - `chronicle setup --global` also configures Copilot when present.
   - `chronicle setup copilot --project NAME` configures one repo.
2. **Plugin path** (parity with the Claude Code plugin):
   `copilot plugin marketplace add pacheco20222/chronicle` +
   `copilot plugin install chronicle@chronicle` gives MCP tools + recall
   hook + the `chronicle-memory` skill, from this same repo (the existing
   Claude plugin — see spike findings).
3. Session-start recall in Copilot, same content and same untrusted-data
   fencing as Claude Code.
4. Linux and Windows work — the owner's work machines run Copilot CLI there
   (bash hook on Linux/macOS, powershell hook on Windows). macOS works too.

## Non-goals

- VS Code Copilot Chat (different config: `servers` key in VS Code
  `mcp.json`). Possible later; not now.
- Copilot coding agent (runs on GitHub's servers; cannot reach local SQLite).
- Separate Copilot plugin manifests (`.github/plugin/`, Agent Plugins 1.0):
  the spike showed Copilot installs the Claude plugin as it is.
- Porting `commands/chronicle-register.md` as a Copilot slash command.
  Auto-registration of git repos already covers most cases; the
  `memory_register_project` MCP tool covers the rest.

## Anti-goals

- Breaking or changing Claude Code behavior (recall default output, Claude
  plugin files, `~/.claude/settings.json` handling).
- Editing a user's own Copilot hook files or `settings.json`. Chronicle owns
  only its own files.
- Any cross-project leak: Copilot entries follow the same project-resolution
  rules (env -> registry -> auto-register git root -> fail closed).

## Facts this design rests on (GitHub docs, verified 2026-11-29)

- User MCP config: `$COPILOT_HOME/mcp-config.json` (default `~/.copilot`),
  top-level `mcpServers`, entries `{command, args, env?, tools?}`. Repo
  `.mcp.json` / `.github/mcp.json` are also read and override user entries
  with the same name. `COPILOT_HOME` replaces the whole `~/.copilot` path.
- Hooks: JSON files `{ "version": 1, "hooks": { "sessionStart": [ ... ] } }`
  loaded from repo `.github/hooks/*.json`, user `$COPILOT_HOME/hooks/*.json`,
  inline `hooks` in `~/.copilot/settings.json`, and plugins. Entry fields:
  `type: "command"`, `bash`, `powershell`, `command` (fallback), `cwd`, `env`,
  `timeoutSec` (default 30).
- `sessionStart` stdin: `{sessionId, timestamp, cwd, source, initialPrompt?}`.
  Stdout must be exactly one JSON document; only `additionalContext` is used.
  Plain text output is not accepted.
- Plugins (legacy format): manifest looked up at `.plugin/plugin.json`,
  `plugin.json`, `.github/plugin/plugin.json`, `.claude-plugin/plugin.json`
  in that order. Manifest may set `mcpServers` and `hooks` (paths or inline);
  `skills/` is the default skills dir. `${PLUGIN_ROOT}` is expanded in MCP
  `args`/`env`/`cwd`. Marketplace file is also read from
  `.claude-plugin/marketplace.json`.
- Copilot app picks up MCP servers configured for Copilot CLI and has its own
  plugin UI that installs from marketplaces.

Sources: docs.github.com — cli-config-dir-reference, hooks-reference,
cli-plugin-reference, plugins-creating, customize-github-copilot-app.

## Approaches considered

1. **Setup command, following the existing pattern** — new `copilot` agent and
   a Copilot branch in `--global`. Matches Cursor/Codex/Claude Code setup.
2. **Copilot plugin from this repo** — one install command; mirrors the Claude
   plugin.
3. **Print instructions only** — rejected: not "works like Claude Code".

**Owner picked 1 and 2, both.** Rationale: the setup command serves people
running from a clone or PyPI install and `--global` users; the plugin is the
one-command path, the same split Claude Code has today.

## Spike findings (Copilot CLI 1.0.117, macOS, 2026-11-29)

Measured with throwaway plugins and hooks; these override the docs above
where they differ.

1. Copilot installs **Claude Code plugins as they are**:
   `copilot plugin marketplace add <repo>` reads `.claude-plugin/marketplace.json`,
   `copilot plugin install chronicle@chronicle` loads `.claude-plugin/plugin.json`,
   `.mcp.json` (with `${CLAUDE_PLUGIN_ROOT}` expanded), `skills/`, and
   `hooks/hooks.json` (Claude `SessionStart` format). Verified end to end: a
   HEAD copy of this repo installed as a plugin gave Copilot the Chronicle MCP
   tools and the `chronicle-memory` skill; `memory_get_latest` returned the real
   checkpoint.
2. **Plugin hooks run with the process cwd = the plugin root**, not the user's
   repo. The session folder is only in stdin `cwd`. Today's recall resolves
   `Path.cwd()`, so under Copilot it would resolve the wrong folder.
3. **Plain-text stdout is ignored** by Copilot, even from a Claude-format hook.
   Copilot injects only flat `{"additionalContext": "..."}`; Claude's
   `{"hookSpecificOutput": {...}}` is ignored. Claude Code wants plain text (or
   `hookSpecificOutput`), so one output cannot serve both.
4. Copilot hooks get `COPILOT_CLI=1`, `COPILOT_HOOK_DIR`, `COPILOT_PROJECT_DIR`;
   plugin hooks also get `PLUGIN_ROOT` / `CLAUDE_PLUGIN_ROOT` /
   `COPILOT_PLUGIN_ROOT`. So recall can tell which host runs it.
5. Stdin: `sessionStart` (camelCase hooks) sends `{sessionId, timestamp, cwd,
   source, initialPrompt}`; `SessionStart` (Claude names) sends
   `{hook_event_name, session_id, timestamp, cwd, source, initial_prompt}`.
   Both carry `cwd`. `source` seen: `new`.
6. User hooks (`~/.copilot/hooks/*.json`) run anywhere. Plugin and repo hooks
   run only in a **trusted folder** (Copilot asks on first interactive use).
7. Copilot reads a repo's `.claude/settings.json` hooks and `.mcp.json`, but
   **not** `~/.claude/settings.json`.
8. Direct `copilot plugin install OWNER/REPO` is deprecated; marketplace
   installs are the supported path.
9. `copilot app` opens the GitHub Copilot app from the CLI, i.e. same install.

## Design (revised after spike)

Consequence of findings 1 and 7: no separate Copilot plugin files and no
separate per-project hook file are needed. The work concentrates in recall
and in the global setup.

### A. Recall works under both hosts (`recall.py`)

- **Folder:** read stdin; if it is a JSON object with a `cwd` that is an
  existing absolute directory, resolve the project from it; otherwise use
  `Path.cwd()` (today's behavior). Applies to both hosts — Claude Code also
  sends `cwd`. Stdin is untrusted: bounded read, `json` parse, only that one
  field used, never passed to a shell; empty/invalid stdin -> process cwd.
  Resolution rules unchanged (env pin -> registry -> auto-register -> fail
  closed).
- **Output:** if `COPILOT_HOOK_DIR` is set in the environment (only hook
  processes get it; `COPILOT_CLI` is also inherited by commands Copilot's
  shell tool runs, e.g. a nested `claude`), print exactly one
  JSON object `{"additionalContext": "<same text as today>"}`, or `{}` when
  there is nothing. Otherwise print today's plain text (Claude Code
  unchanged). Fail open in both modes (any error -> `{}` / nothing, exit 0).
- No `--format` flag (dropped from the earlier draft): detection is
  automatic, so the same hook command serves both hosts and the existing
  plugin `hooks/hooks.json` needs no change.

### B. Plugin (approach 2) — the existing plugin, documented

- No new manifest files. Users run
  `copilot plugin marketplace add pacheco20222/chronicle` then
  `copilot plugin install chronicle@chronicle`. MCP tools + skill work today;
  recall works once A lands.
- Update plugin/marketplace descriptions to name GitHub Copilot.
- `commands/chronicle-register.md`: Copilot reads plugin commands; no change,
  verify it shows up, mention only if it works.

### C. Setup command (approach 1)

New small module `src/chronicle/setup_copilot.py` (keeps `setup_cli.py` from
growing); `setup_cli` adds `"copilot"` to `AGENTS` and dispatches.

- `copilot_home()` -> `$COPILOT_HOME` if set, else `~/.copilot`.
- **Global** (`chronicle setup --global`): detect Copilot when `copilot` is on
  PATH or `copilot_home()` is a directory. Then merge `chronicle` into
  `copilot_home()/mcp-config.json` via `_merge_global_server` (same
  pinned-project skip as Cursor/Desktop), and unless `--no-hook`, write
  Chronicle's own `copilot_home()/hooks/chronicle-recall.json`:
  `{"version": 1, "hooks": {"sessionStart": [{"type": "command",
  "command": <existing _recall_hook_command(None, ...)>, "timeoutSec": 10}]}}`.
  `command` covers bash and PowerShell; on Windows the existing
  `powershell.exe -NoProfile -EncodedCommand ...` string runs fine from
  PowerShell, so the builder is reused unchanged. Whole file is Chronicle's:
  atomic write, `.bak` on replace, no merging. Otherwise print
  `skipped: GitHub Copilot not found`.
- **Per-project** (`chronicle setup copilot --project NAME`): writes exactly
  what `claude-code` writes — `./.mcp.json` server entry and the
  `.claude/settings.json` recall hook — because Copilot reads both (finding 7).
  One hook then serves both tools in that repo, so recall never fires twice.
  Prints a line saying Copilot reads these Claude Code project files. Same
  `--no-hook`, `--print`, `_inside_cwd` behavior. Implemented by delegating
  to the claude-code path, not duplicating it.
- The no-agent "print every option" output gains a short Copilot block.
- Known, accepted: a repo set up per-project **and** a global Copilot hook ->
  two recalls in that repo (same as Claude Code with project + user hooks
  today). Not solved here.

### D. Docs

- `docs/INSTALL.md`: "GitHub Copilot CLI / app" section — plugin install
  (marketplace), `chronicle setup --global`, `chronicle setup copilot
  --project NAME`, trust-folder note (plugin/repo hooks need a trusted
  folder), restart / `/mcp`, `COPILOT_HOME`.
- README client list; plugin/marketplace descriptions.
- CHANGELOG "Unreleased". No version bump (release is owner-only). No new
  manifest, so `RELEASING.md` is unchanged.

## Verification

- Unit tests: recall picks stdin `cwd` (valid / missing / relative / not a
  dir / garbage stdin), prints flat JSON under `COPILOT_CLI` and plain text
  without it, `{}` when empty, fails open; global writes `mcp-config.json` +
  hook file, honors `COPILOT_HOME`, `--no-hook`, `--print`, pinned skip,
  not-found skip; `setup copilot` writes the claude-code files.
- Full suite + Windows CI + Ubuntu CI green.
- Real run on this Mac (Copilot CLI installed, owner-approved): (1) global
  setup -> `copilot` session in a registered repo shows tools and the
  checkpoint in context; (2) plugin path via local marketplace of the branch
  -> same; (3) Claude Code recall still prints plain text. Back up and restore
  `~/.copilot` and `~/.chronicle/projects.json`. Linux / Windows not
  live-verified (bash path same as macOS; Windows via CI + unit tests).

## Left to the builder

Module/function names, test layout, exact INSTALL wording, stdin read bound.
