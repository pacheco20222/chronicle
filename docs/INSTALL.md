# Installing Chronicle

## Install once

With [uv](https://docs.astral.sh/uv/) installed, clone Chronicle and put it on
your PATH (run `uv tool update-shell` if needed):

```bash
git clone git@github.com:pacheco20222/chronicle.git
cd chronicle
uv tool install --editable .
chronicle setup --global
```

This configures every installed app at user level, skipping apps not found:

- **Claude Code:** `claude mcp add --scope user` plus a user-level recall hook
  in `~/.claude/settings.json`.
- **Cursor:** `~/.cursor/mcp.json`.
- **Codex:** `codex mcp add`.
- **GitHub Copilot CLI and app:** `~/.copilot/mcp-config.json` plus a
  recall hook in `~/.copilot/hooks/chronicle-recall.json` (`$COPILOT_HOME`
  overrides `~/.copilot`).
- **Claude Desktop:** one global `chronicle` entry in
  `claude_desktop_config.json`, serving all projects.

Use `chronicle setup --global --print` to preview without changing anything,
or `chronicle setup --global --no-hook` to skip Claude Code's and Copilot's
recall hooks.
Setup warns if a project-level `.mcp.json` also defines `chronicle`;
resolve that duplicate before relying on the global entry.

**In a git repo:** the first use automatically registers it as a project.
A one-time `[Chronicle] Registered ...` notice appears through Claude Code's
recall hook or the first tool result. Each repo keeps its own memories.
If the folder's name already exists as a project in storage, Chronicle does
not auto-register it: the agent asks whether this folder belongs to that
project or should use a different name.

**In other folders, including Obsidian vaults:** the agent asks once which
project to use, then calls `memory_register_project(name)`. When running
Claude Code inside Obsidian, the vault is the folder being registered.

**In Claude Desktop:** say which project you mean. The agent calls
`memory_list_scopes`, confirms the project, and passes `scope_path` on every
call for that chat. One entry serves all projects; Desktop has no working
directory to infer one from. To pin a single project instead, use
`chronicle setup claude-desktop --project NAME`.

## Agents with a shell: `chronicle-cli`

`chronicle-cli` gives an AI agent the same memories as MCP with much shorter
output. Search prints an ID, title and preview; the agent opens only what it
needs:

```
chronicle-cli                       this folder's project, latest checkpoint, commands
chronicle-cli search "deploy"       short results
chronicle-cli get 5ff7a4e8          full text (the first 8 characters are enough)
chronicle-cli latest checkpoint
chronicle-cli add decision --file note.md
```

If you installed Chronicle before this command existed, reinstall it once:
`uv tool install --editable . --force` in your clone (add `".[semantic]"` or
other extras you use). Then:

- **Claude Code:** `chronicle setup claude-code --cli` installs a user-level skill
  and the recall hook. If Chronicle MCP is also configured, it prints the command
  that removes it. It never removes it for you.
- **Cursor, Codex, Copilot:** `chronicle setup codex --cli` (or `cursor`, `copilot`)
  prints instructions to paste into the file that agent reads.
- **Claude Desktop** has no shell, so keep using MCP there.

Search is by keyword. `--semantic` also matches by meaning when semantic search
is on, and takes a few seconds longer because each run loads the model. Every
command stays in the current folder's project unless you pass `--project NAME`,
or `--all-projects` for `search` and `get`. Every command, with examples:
[USAGE.md](USAGE.md#chronicle-cli-reference).

## Prerequisites

1. **uv** installed ([docs.astral.sh/uv](https://docs.astral.sh/uv/)).
2. *Optional:* **Docker or OrbStack**, only for semantic (similarity) search.

By default Chronicle uses SQLite only: no Docker and no model download. Saving,
checkpoints, documents and keyword search (FTS5) work right away. To also find
memories by meaning and get the similarity graph, run once:

```bash
uv tool install --editable ".[semantic]" --force   # once, from your clone
chronicle semantic enable
```

The first line adds the optional `semantic` extra (`fastembed`, `qdrant-client`),
which the small base install leaves out. `enable` starts Qdrant in Docker, downloads the embedding model (~500MB, once) and
indexes your existing memories. `chronicle semantic disable` goes back to
keyword-only without deleting anything, and `chronicle reindex` rebuilds the
similarity index from your memories if it is ever lost (it embeds only what is
missing; `--full` re-embeds everything). No GPU and no separate
embedding service needed: `fastembed` runs locally on CPU.

**Where your data lives:** every registered project's memories live in
one SQLite file, `~/.chronicle/chronicle.db` — that's the canonical
store. Docker/Qdrant only holds a derived vector index used for
semantic search; deleting and rebuilding it loses nothing durable. The backup scripts
back up `~/.chronicle/chronicle.db` first (see
[docs/ARCHITECTURE.md § Backups](ARCHITECTURE.md#backups)); a plain copy of
that one file is also a complete backup.

## PDF and Office documents

Install the optional `documents` extra to read `.pdf`, `.docx`, `.xlsx` and
`.pptx` files. For semantic users, from your clone:

```bash
uv tool install --editable ".[semantic,documents]" --force
```

Use `".[documents]"` if you do not use semantic search. List every extra you
use, because reinstalling replaces the tool's extras.

From PyPI, semantic users can use either:

```bash
pip install "chronicle-memory[semantic,documents]"
uv tool install "chronicle-memory[semantic,documents]" --force
```

Use `"chronicle-memory[documents]"` if you do not use semantic search.

`chronicle import <path>` and dashboard **Add project** import document text
as chunked memories. Re-running `chronicle import <folder>` picks up edits;
unchanged files are skipped quickly without converting them again: Chronicle
checks the file's bytes hash and converter version.
Without the extra, documents are skipped with one installation hint. The CLI
prints `Scanned N files: X ingested, Y unchanged, Z skipped.` and reports each
failed file as `Skipped <path>: <message>` on stderr; dashboard jobs log these
messages to the server's stderr.

The MCP tool `memory_read_file(path, scope_path=None, offset=0, max_chars=20000)`
returns a project's file text in pages. Only files inside that project's
registered folders are allowed; nested projects' files and hidden or skipped
directories are refused.

Documents are limited to 50 MB each. Scanned (image-only) PDFs have no text:
there is no OCR. Conversion has no timeout and uses no LLM.

## Alternative: per-project install

### Option A: Plugin install (recommended for Claude Code)

Inside Claude Code, in whichever repo you want Chronicle available in:

```
/plugin marketplace add pacheco20222/chronicle
/plugin install chronicle --scope project
/chronicle:chronicle-register my-project-name
```

`--scope project` installs the plugin for this repo only — it will not
appear in any other project. This is the recommended default: each
repo you do this in gets its own isolated memory, and nothing connects
across repos unless you deliberately make it. `/chronicle:chronicle-register`
starts Qdrant (via the plugin's own bundled `docker-compose.yml`) if
it isn't already running, then registers this folder under that
project name in `~/.chronicle/projects.json` — a file outside any repo,
not `.mcp.json`. Nothing gets written into this repo at all. The first
`memory_add` you make afterward downloads the embedding model
automatically (~500MB, one-time). `memory_add`/`memory_search` work
immediately, same session, no restart.

Right after registering, it asks whether you want to add a core
memory — a project overview seeded from `CLAUDE.md`, `AGENTS.md`,
`PROJECT.md`, or `README.md` if one of those exists (condensed, not
pasted in full), or a short paragraph you provide if none do. It's
optional, only happens on a yes, and can be added or replaced later
with `memory_set_document` regardless.

Repeat both commands (with that repo's own project name) in any other
repo you want Chronicle in — no cloning or hand-edited config, ever, and by
default each repo's memory stays separate from every other repo's.

Already registered this folder some other way — via Codex, or `chronicle
register` run from a terminal? Skip `/chronicle:chronicle-register` and just
install the plugin:

```
/plugin marketplace add pacheco20222/chronicle
/plugin install chronicle --scope project
```

The plugin resolves the project the same way Codex does — an explicit
env var if one's set, otherwise a lookup of this folder in the shared
registry (`~/.chronicle/projects.json`) — so an existing registration is
picked up automatically. Nothing about registration is tool-specific;
it only ever needs doing once, by whichever tool you happen to be
using first.

If you'd rather have Chronicle available in *every* project without
installing it repo by repo, use `--scope user` instead (Claude Code's
default if `--scope` is omitted) — the plugin and its MCP server are
then present everywhere, but each repo still needs its own
`/chronicle:chronicle-register` before memory tools work there, so nothing is
silently connected just because the plugin is present. The only way
two repos end up sharing memories is registering both of them under
the *same* project name — a deliberate choice, never a default.

If `/plugin install chronicle --scope project` reports "already installed"
instead of enabling it, chronicle is already installed elsewhere on this
machine (e.g. at `user` scope from an earlier setup) — Claude Code
installs a plugin's code once, machine-wide. Use
`/plugin enable chronicle --scope project` instead, which toggles a scope
on for an already-installed plugin.

This covers the Claude Code side only; Codex still needs the one-time
server setup in [§6](#6-codex) below, since Codex has no
plugin/marketplace system of its own. Codex still needs each folder
registered too, same as Claude Code — but it reads the same shared
registry, so if you already registered a folder via
`/chronicle:chronicle-register`, Codex picks it up with no separate step.

The rest of this doc (Option B) is the manual path — read it if you're
not using Claude Code, want to see exactly what the plugin command
does under the hood, or ran into something `/chronicle:chronicle-register` didn't
handle.

#### Updating

The plugin isn't per-project — every project that has it enabled reads
from one shared cache (`~/.claude/plugins/cache/chronicle`), so you only
update once, not once per project:

```
./scripts/update.sh
```

(on native Windows: `.\scripts\update.ps1`), or by hand:

```
/plugin marketplace update chronicle
/plugin update chronicle
```

Restart any open Claude Code or Codex session afterward to pick up the
new version.

### Option B: Manual install

#### 1. Clone

```bash
git clone git@github.com:pacheco20222/chronicle.git
cd chronicle
```

Nothing else needs to run. If you want semantic search, `chronicle semantic enable`
(see Prerequisites) starts the one Qdrant container for you; you can verify it with:

```bash
curl -s http://127.0.0.1:6333/collections
```

#### 2. Get your install path

```bash
uv run chronicle setup
```

This prints a ready-to-paste `.mcp.json` block, an optional
`.claude/settings.json` hook block, and the equivalent `codex mcp add`
command, with your actual clone path already filled in — you don't
need to hand-edit any paths yourself. Re-run it with `--project NAME`
to have the project id filled in too, instead of a placeholder.

#### 3. Claude Code

Claude Code scopes MCP servers **per repository**, automatically —
whichever repo's `.mcp.json` is present is what's active for that
session, with zero manual switching.

Copy the block `chronicle setup` printed into a `.mcp.json` file at the
root of whichever repo you want Chronicle available in:

```json
{
  "mcpServers": {
    "chronicle": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/chronicle", "run", "chronicle"],
      "env": {
        "CHRONICLE_PROJECT": "your-project-name"
      }
    }
  }
}
```

`CHRONICLE_PROJECT` should be different per repo — it's what keeps one
project's memories from ever showing up in another's. Open (or
restart) a Claude Code session in that repo and `memory_add`/
`memory_search` will be available.

##### Optional: auto-loading checkpoints and documents

Chronicle can automatically surface your latest checkpoint and project
overview at the start of every session, via a Claude Code hook. Add a
`.claude/settings.json` in the same repo:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "startup|resume|clear",
        "hooks": [
          {
            "type": "command",
            "command": "CHRONICLE_PROJECT=your-project-name uv run --directory /absolute/path/to/chronicle chronicle-recall"
          }
        ]
      }
    ]
  }
}
```

If a `.claude/settings.json` already exists in that repo, add the
`"hooks"` key alongside whatever's already there rather than replacing
the file.

#### 4. Claude Desktop (the Chat tab)

The Claude Desktop app is not Claude Code, and setup differs in four ways:

- **No plugin, no `/chronicle:chronicle-register`.** You edit one JSON file by hand.
- **No session-start hook.** Nothing recalls your latest checkpoint
  automatically. You ask for it in the chat ("what's my latest chronicle
  checkpoint?").
- **Desktop has no working directory / registered folder concept at all**, so
  Chronicle cannot work out the project from where you are. You either pin
  one project in the config (step 3), or tell Claude which `scope_path` to
  use in each message.
- **It is a GUI app.** It does not read your shell profile, so a bare `uv`
  is often not found. Use the absolute path to `uv`.

This works in the Desktop app's **Chat** tab. It does not make Chronicle
work on claude.ai in a browser — see the
[README's known gap](../README.md#known-gap-local-clients-only-not-cloud-chat).

**Easiest: let Chronicle write the config.** With `chronicle` on your PATH
(see [Recommended: put `chronicle` on your PATH](#recommended-put-chronicle-on-your-path)):

```bash
chronicle setup claude-desktop --project your-project-name
```

It adds a `chronicle-your-project-name` entry to `claude_desktop_config.json`
(creating the file if needed), leaves every other key alone, saves the old
file as `claude_desktop_config.json.bak`, and refuses to touch a file that
isn't valid JSON. Re-running it is harmless. Add `--print` to see what it
would write without changing anything. Run it once per project (each gets
its own entry), then do step 4 below: fully quit and reopen Desktop.
The same command exists for the other agents, run from the repo folder:
`chronicle setup claude-code|cursor|codex|copilot --project NAME`. For
`claude-code` and `copilot` it also sets the session-start recall hook in
`.claude/settings.json` (skip with `--no-hook`; not needed if you use the plugin).

The manual steps below do the same thing by hand.

**Steps** (repo cloned as in Option B step 1; Docker is not needed):

1. Find the absolute path to `uv`:
   ```bash
   which uv
   ```
   (for example `/opt/homebrew/bin/uv`). On Windows, in PowerShell run
   `(Get-Command uv).Source`, or in cmd `where uv` (for example
   `C:\Users\you\.local\bin\uv.exe`). Your clone path is the one
   `uv run chronicle setup` prints. In the JSON below, write Windows paths
   with forward slashes (`C:/Users/you/.local/bin/uv.exe`) or doubled
   backslashes; a single backslash is invalid JSON.
2. Open the config file. In Claude Desktop: **Settings → Developer → Edit
   Config**. Or open it directly; on macOS it is
   `~/Library/Application Support/Claude/claude_desktop_config.json`, on
   Windows `%APPDATA%\Claude\claude_desktop_config.json`. If the file
   already has content, add `mcpServers` next to your existing keys; do
   not replace the file.
3. Add the server, with your two paths filled in:
   ```json
   {
     "mcpServers": {
       "chronicle": {
         "command": "/absolute/path/to/uv",
         "args": ["--directory", "/absolute/path/to/chronicle", "run", "chronicle"],
         "env": {
           "CHRONICLE_PROJECT": "your-project-name"
         }
       }
     }
   }
   ```
   If you put `chronicle` on your PATH (§7, `uv tool install --editable .`),
   you can instead point `command` straight at that executable, with no
   `args`: e.g. `"command": "C:/Users/you/.local/bin/chronicle.exe"` on
   Windows, or the output of `which chronicle` on macOS. Desktop launches
   it with stdin piped, so plain `chronicle` runs the MCP server.

   `CHRONICLE_PROJECT` pins every chat to one project. Use it for one
   ongoing topic. For a chat that ranges across several unrelated
   projects, leave `env` out and pass an explicit `scope_path` per message
   instead; every memory tool accepts one.
4. **Fully quit Claude Desktop (Cmd+Q on macOS, or Quit from the tray on
   Windows) and reopen it.** Closing the window is not enough; the config
   is only read at launch.
5. Open a **new chat**. `chronicle` should appear in the tools menu of the
   message box with its memory tools listed. If it is missing or shows an
   error, see the troubleshooting below.
6. Check it works. Send: "Save a chronicle note: Desktop install test."
   Then: "Search chronicle for Desktop install test." The first save
   downloads the embedding model (~500MB, once), so it can take a while.

**Troubleshooting**

- Server missing or failed: read `~/Library/Logs/Claude/mcp-server-chronicle.log`
  (Windows: `%APPDATA%\Claude\logs\`).
- `spawn uv ENOENT`: `command` is not an absolute path to `uv`.
- `CHRONICLE_PROJECT is not set and this folder isn't registered`: you left
  `env` out and did not pass a `scope_path` in the message.
- Invalid JSON: a trailing comma or missing bracket stops Desktop from
  loading any server. Paste the file into a JSON validator.

#### 5. Cursor

Cursor's MCP config is the same `mcpServers` JSON shape as Claude
Code's, just a different file: `.cursor/mcp.json` at the root of
whichever repo you want Chronicle in, instead of `.mcp.json`. Cursor scopes
it per-repo automatically the same way Claude Code does — a project's
`.cursor/mcp.json` only applies inside that project.

Copy the exact same block `chronicle setup` printed for Claude Code into
`.cursor/mcp.json` instead:

```json
{
  "mcpServers": {
    "chronicle": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/chronicle", "run", "chronicle"],
      "env": {
        "CHRONICLE_PROJECT": "your-project-name"
      }
    }
  }
}
```

Same rule as Claude Code: give each repo its own `CHRONICLE_PROJECT` value.
Then open **Settings → Tools & MCP** in Cursor and switch the
`chronicle` server **on**. Cursor detects a new or edited
`.cursor/mcp.json` but does not start a newly added project server by
itself: until you flip that toggle it shows as disconnected (its logs
show the server going `none → disconnected` with no process ever
spawned) and the agent has no chronicle tools at all — asking it to
"use chronicle" then fails with a "namespace not found"-style error,
which looks like a config problem but isn't. Wait for a connected
status (reload the window if it doesn't appear) before asking the
agent to use it. Do the same toggle again after editing the file.

Cursor has no plugin/marketplace system and no `SessionStart`-hook
equivalent, so there's no bundled-plugin install path and no automatic
checkpoint/document auto-load the way Claude Code's optional hook
gives you — `memory_add`/`memory_search`/`memory_get_document` work
once the server's connected, but recall at the start of a session is
manual: ask the agent to call `memory_get_document` for the project
overview, and `memory_get_latest(type="checkpoint")` — **not**
`memory_search`, which ranks by semantic similarity to whatever query
text gets used and can surface an older but more textually-relevant
checkpoint instead of the actual newest one. Wire up your own
equivalent of Cursor's session-start behavior, if it has one in your
version, to make this automatic instead of asked-for.

#### 6. Codex

Codex's MCP configuration is global (`~/.codex/config.toml`), not a
per-repo file like Claude Code's `.mcp.json` — but Codex *does* launch
the `chronicle` server with your actual current directory as its working
directory, and the server resolves the project the same way it does
for Claude Code's plugin: `CHRONICLE_PROJECT` if set, otherwise a lookup
of the current directory in the shared registry
(`~/.chronicle/projects.json`). So as long as you don't hardcode
`CHRONICLE_PROJECT`, Codex automatically picks up whichever project a
folder is registered as — using Claude Code's own registration
mechanism (`chronicle register` / `/chronicle:chronicle-register`), not a
Codex-specific one.

This is two separate steps, not one command per project — easy to
miss since the whole point is that step 1 never mentions a project at
all.

> **Common mistake: dropping the trailing `chronicle`.** Both commands
> below have the shape `uv run --project /path/to/chronicle chronicle
> <subcommand>` — that middle `--project /path/to/chronicle` tells `uv`
> *where to find chronicle's code*; the second, separate `chronicle` is
> the actual program being run. It's easy to type the path and stop,
> since `--project /path/to/chronicle` already has the word "chronicle"
> in it and looks complete. Drop it and `uv` tries to run your next
> word (`register`, or nothing at all) as if it were its own program,
> and fails with something like:
> ```
> error: Failed to spawn: `register`
>   Caused by: No such file or directory (os error 2)
> ```
> If you see that error, check for a missing `chronicle` right after
> `--project /path/to/chronicle` in the command you ran.

Prefer copy-pasting the exact commands `uv run chronicle setup` prints for
you (§2 above) over retyping them from memory or from this doc — that's
exactly how the mistake below happens.

**Step 1 — once, ever, on this machine.** Run the command `chronicle setup`
printed:

```bash
codex mcp add chronicle -- uv run --project /absolute/path/to/chronicle chronicle
```

Use `--project`, not `--directory` — `--directory` changes Codex's
own working directory before running `chronicle`, which breaks the
cwd-based lookup step 2 depends on. `--project` only tells `uv` where
to find chronicle's own code to run, without touching the working
directory. Never repeat this step for a new project; one server entry
serves all of them.

**Step 2 — once per folder you want memory in.** Register it, from
inside that folder:

```bash
cd /path/to/your-project
uv run --project /absolute/path/to/chronicle chronicle register --project your-project-name
```

(Already registered that folder via Claude Code's `/chronicle:chronicle-register`
instead? Same registry, so this step is already done — skip it.)

After that, any Codex session started in that folder resolves to
`your-project-name` automatically, with no further Codex-specific
step. Register a different folder for a different project the same
way, and Codex follows along. Git worktrees of a registered repo
resolve to that repo's project automatically — no separate
registration per worktree.

If you genuinely need two Codex sessions open in two different
projects to resolve differently *at the exact same time*, that still
works automatically too, since resolution happens per-invocation from
each session's own working directory — there's no shared state between
them beyond the registry file both read from.

#### GitHub Copilot CLI and app

The existing Claude Code plugin works unchanged in GitHub Copilot. Install it
from a terminal:

```bash
copilot plugin marketplace add pacheco20222/chronicle
copilot plugin install chronicle@chronicle
```

Plugin and repo recall hooks run only after you trust the folder. Copilot
asks on first interactive use.

For a global install from your Chronicle clone, use:

```bash
chronicle setup --global
```

Setup detects Copilot when `copilot` is on PATH or its home directory exists.
It writes `~/.copilot/mcp-config.json` and the session-start recall hook in
`~/.copilot/hooks/chronicle-recall.json`. If `$COPILOT_HOME` is set, both
files go under that directory instead. Recall detects Copilot hooks through
`COPILOT_HOOK_DIR` and uses `cwd` from hook stdin to resolve the session's
project folder.

For a project install, run this from the repo folder:

```bash
chronicle setup copilot --project NAME
```

This writes the same `.mcp.json` and `.claude/settings.json` recall hook as
`chronicle setup claude-code --project NAME`; Copilot reads both files.
Using a repo's per-project `.claude/settings.json` recall hook together with
the global Copilot hook runs recall twice under Copilot; use one or the other.

After setup, restart Copilot or run `/mcp`. The GitHub Copilot app uses the
same install; launch it with `copilot app`.

Step-by-step guide with a test checklist and troubleshooting:
[COPILOT.md](COPILOT.md).

#### 7. Running `chronicle`'s other commands (import, graph, dashboard, scope)

##### Recommended: put `chronicle` on your PATH

From inside your chronicle clone, once:

```bash
uv tool install --editable .
```

That installs `chronicle` (and `chronicle-recall`) as real executables in
uv's tool bin directory (`~/.local/bin`, or `%USERPROFILE%\.local\bin` on
Windows) — run `uv tool update-shell` once if that directory isn't on your
PATH yet. They work the same from bash, zsh, PowerShell, and cmd, from any
folder, and `--editable` means a `git pull` takes effect without
reinstalling (re-run the install only if dependencies change). Then:

```bash
chronicle --help                 # every command, grouped
chronicle start                  # start Qdrant if needed, then the dashboard
chronicle start --background     # same, but keep running after the terminal closes
chronicle stop                   # stop a backgrounded dashboard
chronicle update                 # pull the latest main, sync deps, rebuild the dashboard, reindex (semantic on)
chronicle register --project your-project-name
chronicle import notes.md --project your-project-name --type note
```

`chronicle update` switches your clone to `main` and fast-forwards it to
`origin/main` (it refuses if you have uncommitted changes, or local commits
on `main` that aren't upstream), then syncs dependencies into the
environment `chronicle` runs from and rebuilds the dashboard if it changed.
Restart open MCP client sessions afterwards. It's for git clones; a Claude
Code plugin install updates with `scripts/update.sh` / `scripts/update.ps1`
instead.

Typing plain `chronicle` in a terminal shows the same command list plus a
status line: whether Qdrant is up, and if not, whether Docker is missing
(install it) or just not running (open Docker Desktop). `chronicle start`
checks the same thing before starting anything, and memory tools called
from an MCP client return that same guidance instead of a raw connection
error. MCP
clients still launch plain `chronicle` (with stdin piped) to get the MCP
server, so existing `.mcp.json` / Codex configs keep working unchanged;
`chronicle serve` runs the server explicitly. Relative paths (like
`notes.md` above) resolve against wherever you are, so the `--directory`
gotcha below doesn't apply.

##### Without installing: `uv run`

`chronicle import`, `chronicle graph`, `chronicle dashboard`, and `chronicle
scope` aren't called by Claude Code or Codex — you run these yourself,
directly. Every one of them is a plain `uv run` invocation, and `uv` needs
to find chronicle's own code to run it, either by your current directory
or by `--directory`:

```bash
cd /path/to/chronicle   # wherever you cloned it
uv run chronicle graph --project your-project-name
uv run chronicle import notes.md --project your-project-name --type note
uv run chronicle dashboard start
uv run chronicle scope list
```

or, from anywhere else, with the full path spelled out instead of relying
on `cd`:

```bash
uv run --directory /path/to/chronicle chronicle graph --project your-project-name
uv run --directory /path/to/chronicle chronicle dashboard start
uv run --directory /path/to/chronicle chronicle scope list
```

Real gotcha with `--directory`: it changes the command's working
directory to wherever you cloned chronicle, not wherever you actually are
— so a relative file path passed to `chronicle import` (e.g. `notes.md`)
resolves against **chronicle's** folder, not yours, unless you `cd` into
chronicle first (first example above) or pass an absolute path to the
file instead.

`chronicle graph` defaults to the same project `memory_add`/`memory_search`
would resolve to from your current directory (env var, then the
registry) — same isolation as everything else. Pass `--project X` to
graph a specific project regardless of where you're standing, or
`--all` to deliberately graph every project's memories together (real
cross-project similarities can be genuinely useful to see, just ask
for it explicitly). It needs at least 2 memories in scope to draw
anything, writes a self-contained HTML file (`--out path.html` to
control where — defaults to your current directory), and opens it in
your default browser automatically.

`chronicle dashboard start` opens a persistent local 3D memory explorer at
`127.0.0.1:8765` by default (`--port` or `CHRONICLE_DASHBOARD_PORT` to
change it, `--background` to keep it running after the terminal closes,
`chronicle dashboard stop` to stop a backgrounded one). Unlike `graph`, it
isn't scoped to one project by your current directory — it always serves
every registered project at once, and you switch between them inside the
dashboard itself.

The dashboard's web frontend is not checked in (`dashboard/dist/` is
gitignored), so build it once after cloning, and again after pulling
changes to `dashboard/` — it needs [Node.js](https://nodejs.org/):

```bash
cd /path/to/chronicle/dashboard
npm ci
npm run build
```

Then (re)start `chronicle dashboard start`. Until it's built, the page
at `127.0.0.1:8765` only shows these build instructions; the `/mcp`
endpoint works either way.

##### Organizing projects into cores and sub-cores

A **core** is just a scope with nothing above it, and a **sub-core** is a
scope with a parent — there's no separate concept or command for either
one, only `chronicle scope`. Say you want `personal_projects` as a core
with a `heliofi` sub-core under it, holding both `heliofi_backend` and
`heliofi_frontend`, which already exist as their own registered projects:

```bash
cd /path/to/chronicle

# creates personal_projects and personal_projects/heliofi in one go —
# creating a nested path creates any missing ancestor scopes too
uv run chronicle scope create personal_projects/heliofi

# move each existing project's scope under the new sub-core
uv run chronicle scope move heliofi_backend --to personal_projects/heliofi
uv run chronicle scope move heliofi_frontend --to personal_projects/heliofi

# confirm the shape
uv run chronicle scope list
```
```
personal_projects
  personal_projects/heliofi
    personal_projects/heliofi/heliofi_backend
    personal_projects/heliofi/heliofi_frontend
```

`scope move <path>` requires that `<path>` already exist as a scope —
true automatically for any project that's had at least one memory or core
saved to it; run `chronicle scope create <project-name>` first if it
hasn't. Moving a project changes only where it's filed in the taxonomy:
its memories stay keyed to its bare project name, so nothing in Cursor,
Codex, or Claude Code needs reconfiguring afterward — the same tool
config that pointed at `heliofi_backend` before the move still resolves
to the same memories after it. `scope move <path>` with no `--to` puts a
scope back at the root.

None of this writes a core's actual text — a scope, including a brand
new parent like `personal_projects`, has no content until you explicitly
give it one. From an agent session (any of the three tools), ask it to
save a core memory for that scope path, or do it from the dashboard:
click the scope's body once it has children and use the "scope core"
editor there. See
[docs/ARCHITECTURE.md § Scope hierarchy](ARCHITECTURE.md#scope-hierarchy-and-project-isolation)
for how scopes, cores, and project isolation actually fit together.

**Writing core content is entirely optional — an empty core still has
real value, and costs nothing.** You can create `personal_projects` and
`personal_projects/heliofi` purely to group related repos together and
never write a word in either one. Two things still work without any
content: `chronicle scope list` (and `memory_list_scopes`) show the
grouping, so you or an agent can always see which projects belong
together; and an agent already knows to call `memory_list_scopes` to
discover sibling projects under the same sub-core when that's useful,
independent of whether either scope has a core document. And since the
`SessionStart` hook that auto-loads context at the start of every
session only ever reads a project's own overview and latest checkpoint
— never a parent scope, with or without content — an empty core adds
**zero** cost to every session under it, forever. If you're not sure
whether a core is worth writing anything into yet, that's fine:
organize first, decide later, or never decide at all. Plenty of people
will get real value from Chronicle without ever creating one.

**Recommended depth: one core, one optional layer of sub-cores under
it.** Chronicle doesn't enforce a depth limit — you can nest as many
levels as you want — but the dashboard's sun/planet/moon rendering and
your own ability to keep track of where things are both get harder to
read past two levels. A core for a related group of projects
(`personal_projects`), with a sub-core only where a subset of those
projects genuinely belong together (`personal_projects/heliofi` for
just the two heliofi repos), is the shape to reach for. Don't create a
sub-core for every project — a project with no siblings that need
grouping is fine sitting directly under the core, or even staying
unorganized at the root if you don't need a core at all yet.

**What to actually write in each one.** A core and a sub-core answer
different questions, so their content shouldn't be the same kind of
thing:

- **The core** (`personal_projects`) is *how you work*, not what any
  one project is — your general conventions and preferences across
  this whole group: commit message style, how much to ask before
  acting, testing habits, tone, whatever an agent should already know
  before it's even looked at a specific repo. Every session under this
  core reads it, so keep it to a handful of lines — a few genuine
  preferences, not a policy document. The MCP server itself already
  tells agents "core documents should stay a few lines, not an essay,"
  precisely so a big one doesn't eat into every session's context
  budget for no benefit.
- **A sub-core** (`personal_projects/heliofi`) is *what this group of
  projects is and why* — the shared context and objective that
  `heliofi_backend` and `heliofi_frontend` both need but neither one's
  own project overview should have to repeat: the product, the
  business goal, how the sibling repos relate to each other, anything
  a session in either repo benefits from knowing about the pair. Still
  short — a few lines, same rule as the core — it's a shared precursor
  to each project's own overview, not a replacement for it.
- **A project's own overview** (`heliofi_backend`) stays the primary,
  most detailed thing an agent reads — stack, architecture, gotchas,
  the specific facts that only apply to this one repo. The core and
  sub-core exist to avoid repeating the *shared* parts of that across
  sibling projects, not to replace it.

By default an agent reads only its own project's overview, and only
checks a parent's core when that doesn't answer the question or you
explicitly ask for bigger-picture context — it never walks the whole
ancestor chain automatically. That's also why a bloated core is a real
cost, not a theoretical one: every level you make an agent check is
memory it has to load before it gets to the part that's actually
specific to what it's working on.

**Inspecting the hierarchy.** `chronicle scope list` prints the whole
tree; narrow it with `--prefix`:

```bash
uv run chronicle scope list --prefix personal_projects/heliofi
```
```
personal_projects/heliofi
  personal_projects/heliofi/heliofi_backend
  personal_projects/heliofi/heliofi_frontend
```

The same filter is available to an agent as
`memory_list_scopes(prefix="personal_projects/heliofi")`, so you can ask
"what's under the heliofi sub-core?" in a session instead of switching to
a terminal.

**What `chronicle scope` does not do:** create, list, and move are the
complete set — there's no `delete` or `rename`. To get rid of an empty
organizational scope that was created by mistake, move everything back
out of it with `scope move`; an empty scope with nothing under it and no
core of its own is otherwise harmless to leave in place. There's
currently no way to remove it outright or rename it in place — moving a
project to a differently-named parent (`scope create` the new name,
`scope move` each project to it) is the only workaround for a rename.

#### 8. Windows

Two real options, same as always — pick one, don't mix them for the
same install:

**WSL2** — this is just Linux underneath. Everything above (Option A
or B, Claude Code or Codex) works completely unmodified inside a WSL2
distro. If you're already comfortable with WSL2, this is the easy path
and there's nothing else in this section for you.

**Native Windows (PowerShell/cmd, no WSL)** — Docker Desktop, `uv`,
and `docker compose` all work natively; nothing above needs to change
except two things:

- Paths in `.mcp.json`, `~/.codex/config.toml`, or the `codex mcp add`
  command need either forward slashes or doubled backslashes — both
  `C:/Users/you/chronicle` and `C:\\Users\\you\\chronicle` are valid; a single
  backslash isn't, in JSON or TOML.
- The backup and update scripts are PowerShell twins (`backup.ps1`,
  `export_json.ps1`, `daily_backup.ps1`, `update.ps1` in `scripts/`),
  compatible with both Windows PowerShell 5.1 and PowerShell 7 — same
  behavior as the `.sh` versions, same env vars
  (`CHRONICLE_QDRANT_URL`, `CHRONICLE_COLLECTION`). Run them directly:
  ```powershell
  .\scripts\daily_backup.ps1
  ```
  For the daily schedule (replaces `launchd` on macOS), one command —
  no separate task-definition file needed:
  ```
  schtasks /create /tn "ChronicleDailyBackup" /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"C:\path\to\chronicle\scripts\daily_backup.ps1\"" /sc daily /st 03:00
  ```
  `-ExecutionPolicy Bypass` is scoped to just this scheduled task —
  it doesn't change your system-wide PowerShell execution policy.

`chronicle import` and `chronicle graph` (§6 above) need nothing extra on
Windows — both are plain, cross-platform Python: `chronicle graph`'s
browser-opening and `chronicle import`'s file reading have no OS-specific
code path to work around. The same `cd` / `--directory` rule from §6
applies exactly as written.

##### MCP connects, but the first memory tool fails

Chronicle now waits until the first `memory_add` or `memory_search` call to
load FastEmbed and, on a new install, download the embedding model. This
keeps model setup out of the MCP initialization handshake. If that first
tool call fails or times out, while the MCP itself still shows as
connected, look for a FastEmbed, Hugging Face, ONNX, download, or model
cache error in the tool result. Check your network connection, available
disk space, and write access to `%USERPROFILE%\.chronicle\models`.

You can retry the model load directly in PowerShell and see the complete
error outside the MCP client:

```powershell
uv run --directory 'C:/path/to/chronicle' python -c "from chronicle.embeddings import embed_text; print(len(embed_text('warmup')))"
```

A successful run prints `768`. If the first MCP call merely timed out
while the download continued, let the download finish and retry the same
memory tool. If the command above reports an error, fix that error and
run it again; a failed initialization leaves the model uninitialized, so
the next call retries it.

#### 9. Verify it worked

This is just seeding one test memory so there's something to recall —
on a fresh install the collection is empty, so say anything you like.
In a Claude Code or Codex session in your configured repo:

> "Remember that we're using Chronicle to give you persistent memory."

Then in a later session:

> "What do you know about this project?"

If it recalls the note, it's working.

## Obsidian vault

Use an existing Obsidian vault as a read-only mirror of selected Chronicle
projects. With `chronicle` on your PATH, configure the vault and opt in each
project explicitly:

```bash
chronicle vault set <path>
chronicle vault add <project>   # or just `chronicle vault add` inside a registered project folder
chronicle vault status
chronicle vault sync
```

Replace `<path>` with your vault folder (quote paths containing spaces) and
`<project>` with an existing Chronicle project name. From a clone without
the PATH command, prefix each command with `uv run`. No projects are
mirrored until you opt them in. The dashboard's Projects tab also provides
**Show in Obsidian** per project; the Control tab shows the vault path,
last error, and **Sync vault**, with progress in the shared job strip.
`chronicle vault remove <project>` opts out and removes generated project
pages without deleting Chronicle memories.

Pages live under `<vault>/Chronicle/`: an index, a project page with its recent
memories, imported files and overview, a chronological log, a catalog of the
documents in registered folders, one page per memory (`memories/`) and one page
per imported file (`documents/`). Wikilinks connect memories, project pages, logs,
and related memories. File entries link to original files; the catalog
does not copy their contents. Links to projects you have not opted in do
not expose those projects' memory contents.
Characters such as `# ^ [ ] |` are removed from generated filenames for Obsidian-safe links.

SQLite remains the source of truth. This is a **read-only mirror**:
edits to generated pages are overwritten on the next update or sync.
Keep your own Obsidian notes outside generated pages. Memory changes
update the mirror automatically; use sync to rebuild pages and refresh
the file catalog.

A retracted memory's page, title and links are removed from the vault. Your vault
provider or backups may still keep older versions of that page. Replaced and
wrong memories keep their pages, marked at the top.

**Upgrading from one page per piece:** run `chronicle vault sync` once to remove
the old `note-…` pages of imported files. Canvas cards and your own links that
point to those pages stop working; point them to the new page in `documents/`.

**Privacy warning:** vault sync services such as Obsidian Sync, iCloud,
and Dropbox will upload mirrored projects if the vault is synced. Do not
opt in client projects you cannot share. Choose projects deliberately;
Chronicle's local storage does not prevent your vault provider from
uploading these generated pages.

To “note this file in Chronicle,” ask your agent to call, for example:

```python
memory_add(content="Design notes for the next release", type="note",
           source="/absolute/path/to/design.md")
```

`source` preserves the file reference on the memory and its mirrored
page; it does not import the file's contents.
