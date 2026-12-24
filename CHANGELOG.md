# Changelog

## Unreleased

### Fixed
- Chronicle starts fast with semantic search on: it connects to Qdrant only when
  a command needs similarity, and defaults to `127.0.0.1` instead of
  `localhost`, which cost about 2 seconds per connection on Windows. Checkpoint
  recall at session start no longer needs Qdrant or overruns its 10s limit.
  If Qdrant is down, the error now appears on the first save or semantic search
  instead of at startup. Collections that already exist no longer get missing
  payload indexes added at startup.
- A folder import cut off halfway (for example, Qdrant stops) no longer loses the
  rest of a file. Each file is saved whole or not at all, so running the import
  again finishes it. Before, the next import could report the file as unchanged.
  PDF/Office files and the dashboard's Add project get the same fix; importing a
  single `.md`/`.txt` file by its own path still saves piece by piece.
- Adding a project while Qdrant is down no longer registers the folder.
- Obsidian: an imported file is one page named after the file, in `documents/`,
  instead of one page per 6,000-character piece. The project page lists memories
  and files before the overview, and `files.md` lists documents only. Run
  `chronicle vault sync` once to remove the old pages; canvas cards that point to
  them stop working.
- Obsidian: retracting a memory removes its page, title and text from the vault.
- The Obsidian project page and index show a project's overview even when it was
  saved without a document name.
- Several memory calls arriving at once right after the MCP server starts no
  longer fail with errors like `KeyError: 'config'`, also when they are the
  first calls in a new project.
- Semantic calls arriving at once right after a start load the model once, not
  once per call (8 calls: 16s and 2.8GB before).
- Imports and the vault file list skip `graphify-out` folders.
- Re-indexing and the dashboard no longer crawl on Windows. `chronicle reindex`
  (and Update all, dashboard start) now embeds only memories missing from the
  similarity index, caps embedded text at 2000 characters and uses at most 8
  ONNX threads; `chronicle reindex --full` re-embeds everything, as do
  `chronicle semantic enable` (edits made while it was off left stale vectors)
  and `chronicle update` (the model may have changed). Previously every run re-embedded all memories, using
  gigabytes of RAM.
- The dashboard snapshot no longer takes minutes: similarity edges are computed
  with numpy (when installed with the semantic extra) and once, not once per
  project, and Docker/process readouts are cached for 30 seconds
  (**Refresh sample** bypasses the cache). This was the cause of the browser's
  "NetworkError when attempting to fetch resource"; a stopped server now shows
  a clear "Can't reach the Chronicle server" message instead.
- Dashboard header: **Add project** and **Update all** stay in the top-right
  instead of drifting to the middle while a job runs.
- A git repo at the filesystem root is no longer auto-registered on Windows.
- `chronicle vault add` / `remove` default to the current folder's project.
- Windows test suite: symlink-, umask-, `tzset`- and filename-dependent tests
  skip where the platform cannot run them.

### Added
- `chronicle-cli`: memories for AI agents that have a shell, with short output.
  Search prints an ID, title and preview per result, and `chronicle-cli get ID`
  prints the full text. `chronicle setup claude-code --cli` installs a skill that
  teaches it instead of adding the MCP server. MCP tools are unchanged. See
  docs/INSTALL.md.
- Optional `documents` extra for PDF and Office imports through `chronicle import`
  and dashboard Add project. Re-running `chronicle import <folder>` picks up
  edits and skips unchanged files quickly, with per-file skip messages;
  `memory_read_file` reads project files in pages.
- GitHub Copilot CLI and app support: the existing Claude Code plugin,
  `chronicle setup --global` (respecting `$COPILOT_HOME`), and
  `chronicle setup copilot --project NAME`, with session-start recall.
- `docs/COPILOT.md`: Copilot setup, PDF/Office documents, test checklist and
  troubleshooting.
- Opt-in Obsidian vault mirror with linked project pages, chronological logs,
  one page per memory, and a file catalog of registered project folders.
- `chronicle vault` CLI (`set`, `add`, `remove`, `sync`, `status`), dashboard
  **Show in Obsidian** toggles, and **Sync vault** using shared job progress.
- MCP tools `memory_vault_status`, `memory_vault_add_project`,
  `memory_vault_remove_project`, `memory_vault_sync`, and `memory_list_files`.
- `memory_add(source=...)` records a source file or URL, linking a note back
  to its origin in the mirror.
- `chronicle setup --global` installs once for every installed app at user
  level. Git repos register automatically on first use with a one-time
  notice; other folders, including Obsidian vaults, ask first. If a folder's
  name already exists as a project in storage, the agent asks whether to
  connect it or use a different name instead of auto-registering it.
  Claude Desktop uses a single global `chronicle` entry with `scope_path`
  per call after `memory_list_scopes`.
- With semantic search on, `chronicle update` and the dashboard's startup
  re-embed every project's memories, so the similarity index is current
  without a manual `chronicle reindex`.
- The dashboard's top-right has **Add project** and **Update all** buttons.
  Add project opens a folder picker (browse or type a path), reads the
  folder's `.md`/`.txt` files into memory and registers it as a project;
  adding the same folder again picks up only changed files. Update all
  re-embeds every memory (semantic search on). A progress bar under the top
  bar shows what is running, memories done, percent and seconds elapsed, and
  also covers the refresh that starts with the dashboard. New MCP tools:
  `memory_add_project`, `memory_list_folders`, `memory_refresh_all`,
  `memory_refresh_status`.
- Importing a folder now skips `node_modules`, `dist`, `build`, `venv`,
  `site-packages` and `__pycache__`.

### Fixed
- A project's core document saved under a slug other than the project name
  (e.g. `core`) is now found by core lookups and the session-start hook, which
  fall back to the project's newest visible `overview` document.
- Add project no longer registers a folder and silently skips its import when
  another job (e.g. the startup refresh) is running; it now refuses with
  "another refresh is already running".

### Security
- Dependency upgrades for published advisories: pillow 13.0.0 (via fastembed
  0.9.1), fastmcp 4.2.4, authlib, certifi, dnspython, filelock 4, joserfc,
  opentelemetry-api.

## 3.2.0 — 2026-10-19

### Changed (read this if you upgrade)
- **Search is keyword-only by default; Docker and the embedding model are now
  optional.** A fresh install needs only `uv`: no Qdrant, no ~500MB download.
  Existing installs that used similarity search should run
  `chronicle semantic enable` once (it starts Qdrant, downloads the model if
  needed, and indexes your memories). `chronicle semantic disable` goes back
  to keyword-only without deleting anything.
- Keyword search matches free-text questions: words are prefix-matched, OR-ed
  and ranked by bm25, instead of requiring the exact phrase.

### Packaging
- The distribution is now named `chronicle-memory` (the command is still
  `chronicle`). Migrations, `docker-compose.yml` and the built dashboard ship
  inside the package, so a wheel works without a git clone; see
  `docs/RELEASING.md`. If you installed the old tool with
  `uv tool install --editable .`, run `uv tool uninstall chronicle` once and
  reinstall (`uv tool install --editable .`), otherwise uv reports that the
  `chronicle` executable already exists.

### Added
- `fastembed` and `qdrant-client` moved to the optional `semantic` extra: the
  base install is much smaller. `chronicle semantic enable` tells you to run
  `uv tool install --editable ".[semantic]" --force` if they are missing.
- `chronicle semantic enable|disable|status` and `chronicle reindex` (rebuild
  the similarity index from SQLite).
- Native Windows support (PowerShell 7/5.1, cmd, Git Bash), a `chronicle`
  command on PATH (`start`, `stop`, `serve`, `update`, ...), Docker/Qdrant
  guidance when the vector store is down, `chronicle update`.
- `chronicle setup <claude-desktop|claude-code|cursor|codex> --project NAME`
  writes the agent's MCP config (and, for Claude Code, the session-start
  recall hook) safely; `--print` previews.
- `chronicle register NAME` positional form.
- Full test suite CI on Linux and macOS, plus a `pip-audit` job.
- `SECURITY.md`.

### Also changed
- `chronicle register` and `memory_register_project` refuse to re-point a
  folder that is registered to another project unless forced.
- Session-start recall output now fences saved text and labels it as
  untrusted data, not instructions.
- `docker-compose.yml` publishes Qdrant on `127.0.0.1` only (run
  `docker compose up -d` again to recreate an existing container).
- Dependencies re-locked: clears all known advisories (pyjwt, urllib3, mcp).

### Fixed
- Windows: UTF-8 hook output, plugin paths with spaces, dashboard
  background start/stop, PowerShell 5.1 backup scripts.
- Docs wrongly said the backup scripts skip the SQLite database.

## 3.1.1 — 2026-09-28

### Fixed
- Dashboard: a scope hierarchy where every level had exactly one child
  (the common shape right after creating a first core/sub-core — one
  core, one sub-core, one project) collapsed onto a single point
  instead of rendering as separated bodies. Two independent zero-offset
  paths in the layout code both needed fixing.
- Dashboard: a lone root scope (the common single-core case) was
  incorrectly offset away from world origin, inflating the computed
  scene extent and pushing the initial camera so far out the whole
  hierarchy was invisible on load.
- Dashboard: scope bodies simplified to flat, low-shine per-depth
  colors (sun/planet/moon) instead of a bright granulated texture that
  spiked the bloom pass; background star density reduced; sibling/
  child spacing tightened to prevent near-collisions, with extra room
  for two-child rings specifically.
- `scripts/backup.sh` and `scripts/backup.ps1` now back up the
  canonical SQLite database (`~/.chronicle/chronicle.db`) before
  snapshotting Qdrant — previously only the derived vector index and a
  JSON export were covered, not the actual source of truth.

### Documentation
- README/INSTALL brought up to date with the 3.0/3.1 rearchitecture
  (SQLite canonical store, hierarchical scopes, the dashboard's actual
  rendering) — they still described the pre-3.0 Qdrant-only design.
- Cursor's setup instructions given the same explicit treatment as
  Claude Code and Codex (full JSON example, not "same as above").
- Added a full "organizing projects into cores and sub-cores"
  walkthrough: exact commands, recommended depth, what content
  belongs in a core vs. a sub-core vs. a project's own overview, and
  that writing any content at all is optional — an empty core used
  purely for grouping costs nothing at every session start.
- Added a Graphiti/Zep comparison and an honest note on the current
  gap for cloud-hosted chat clients (claude.ai, ChatGPT) versus local
  MCP clients (Claude Code, Cursor, Codex, Claude Desktop).

## 3.1.0 — 2026-09-27

### Added
- **Hierarchical scopes**: a materialized-path scope tree above the
  existing project-only isolation (`memory_list_scopes`,
  `memory_scope_reparent`, `chronicle scope create/list/move` CLI). Core
  documents (`memory_set_document`/`memory_get_document`) can now target
  any scope path, not just a registered project.
- **Docs chunking**: large files in `chronicle import <directory>` are
  now split into chunks sharing one Source, with neighbor-context
  bundling on search hits instead of returning a chunk with no context.
- **`relates_to_project` linking + `include_linked` search**: a doc
  living outside a project's own scope can be explicitly linked to it
  and pulled into that project's search results on request.
- **`scope_path` override** on `memory_add`, `memory_search`,
  `memory_get_latest`, and `memory_merge` (already existed on the
  document tools) — lets a client with no filesystem/cwd concept at all
  (e.g. Claude Desktop chat) target any scope explicitly.
- **`memory_get_by_source`** tool to fetch every chunk of a source in
  order.
- Dashboard: the memory graph now visualizes the scope hierarchy
  (scope nodes with children render as their own body in the 3D scene,
  joined to their children by an explicit connector), with inline core
  editing and reparenting from the graph itself.
- Claude Desktop install instructions in `docs/INSTALL.md`.

### Changed
- Project renamed from `mnemo` to `chronicle`.

## 3.0.0 — 2026-09-26

### Changed
- **Storage rearchitecture**: SQLite (SQLAlchemy 2 + Alembic) is now the
  canonical source of truth for all memory data. Qdrant is reduced to a
  `VectorIndex` adapter used only for semantic similarity search — no
  other module imports `qdrant_client`. Lexical retrieval is now real
  SQLite FTS5 (was a Qdrant text-match filter).
- `memory_add`/`memory_set_document` accept optional `confidence` and
  `extraction_method`; results now include `episode_title` alongside
  existing provenance fields.
- Memory lifecycle now populates `valid_at`/`invalid_at` automatically
  on every transition to superseded/expired/wrong.
- Project-scoped operations (`memory_search`, `memory_get_latest`, etc.)
  now reject an empty/missing project instead of silently searching
  everything; `memory_search_global` remains the explicit global path.
- `memory_search`/`memory_search_global` accept an optional `max_tokens`
  budget, packing whole results by rank rather than returning a raw
  top-k dump.
- `mnemo import` accepts a directory: recursively ingests `.md`/`.txt`
  files, one memory per file, idempotent via content-hash change
  detection; unchanged files are skipped on rescan, changed files
  supersede the prior memory for that path.
- Dashboard graph is now a context explorer: clicking a memory node
  reaches its provenance, temporal history, supersede chain, and
  explicit relations without leaving the page; project "core" memories
  are editable inline.

### Added
- Human correction workflow: `memory_confirm`, `memory_edit`,
  `memory_retract`, `memory_mark_wrong`, `memory_merge`, `memory_split`
  (alongside the existing supersede-via-add/link).
- `mnemo eval --project X`: an evaluation harness reporting
  self-retrieval recall, stale-memory rate, near-duplicate/contradiction
  proxy, duplicate rate, token cost, latency, and provenance coverage
  against real stored data.

## 2.9.2 — 2026-09-25

### Changed
- Dashboard graph: denser starfield (far/near star counts 2600/900 →
  9000/3200) for a more visible Milky Way effect.

## 2.9.1 — 2026-09-23

### Changed
- Dashboard graph: per-project name labels, near-black background, denser
  parallax starfield, and a colored nebula halo per project cluster so each
  project reads as its own constellation at a glance.

## 2.9.0 — 2026-09-22

### Added
- `mnemo graph`: type, status, and created_at date-range filters; a live
  similarity slider for semantic edges; semantic/explicit edge-kind
  toggles. View now defaults to the current project instead of showing
  every project at once when graphing with `--all`.

## 2.8.0 — 2026-09-22

### Added
- Hybrid search: `memory_search`/`memory_search_global` now fuse vector
  similarity with an exact full-text match on content (RRF), so exact
  code symbols, ticket IDs, paths, API routes, and error strings surface
  reliably even when semantically distant from the query wording.

## 2.7.0 — 2026-09-22

### Added
- Typed relationships: `memory_link(source_id, relation_type, target_id)`
  records an explicit link between two memories (`related_to`,
  `supersedes`, `caused_by`, `blocked_by`, `implements`). `mnemo graph`
  draws these as dashed red arrows, distinct from the solid semantic
  (nearest-neighbor) edges.

## 2.6.0 — 2026-09-22

### Added
- Memory lifecycle: every memory has a `status` (`active`, `resolved`,
  `superseded`; default `active`). `memory_add` accepts `supersedes=<old
  memory id>`, which marks the old memory superseded automatically. New
  `memory_set_status(memory_id, status)` tool marks a memory resolved or
  superseded directly. Default retrieval (`memory_search`,
  `memory_search_global`, `memory_get_latest`) hides superseded
  memories.

## 2.5.0 — 2026-09-22

### Changed
- `mnemo graph`: KNN edges now default to same-project only, even in
  `--all` view. New `--cross-project` opts back into edges across
  projects. New `--min-similarity` (default 0.3) drops an edge entirely
  when the best match is too weak, instead of always wiring up k
  neighbors regardless of similarity.

## 2.4.0 — 2026-09-20

### Added
- `mnemo graph`: core memory (project overview) drawn as a gold ring, the
  latest checkpoint per project as a pulsing diamond, both labeled. Project
  chips isolate one project; "core + latest checkpoint only" hides
  everything else; search box dims non-matching memories. Projects cluster
  in their own region of the 3D space in `--all` view; view auto-fits on
  filter change.

## 2.3.2 — 2026-09-20

### Fixed
- `memory_search(type="checkpoint")` now returns checkpoints newest-first
  (query ignored). Semantic ranking could put an old checkpoint ahead of
  the latest for any agent that searched instead of calling
  `memory_get_latest` — the wrong-checkpoint bug is now impossible via
  either tool.

## 2.3.1 — 2026-09-20

### Fixed
- Git worktrees resolve to their main repo's registered project. Registry
  lookup matched exact folder only, so a session inside
  `<repo>/.worktrees/x` failed with "not registered". A worktree's own
  registration still wins if present.
- `register` refuses the home directory and filesystem root (a stray
  `~` registration silently bound any session run from home to a project).

## 2.3.0 — 2026-09-20

### Added
- `mnemo graph` renders a glowing 3D network you can orbit (drag) and
  zoom (scroll), with depth fading and light pulses along edges.
  Node dragging removed in favor of orbit.

### Fixed
- Session-start recall now prints the latest checkpoint FIRST, labeled
  "LATEST CHECKPOINT", and labels the project overview "NOT a
  checkpoint". Previously overview came first and an agent asked for
  "the latest checkpoint" answered from the (older) overview instead.
  Server instructions also state the overview is not a checkpoint.
- Graph HTML declares UTF-8 (fixed `Â·` mojibake over HTTP).

## 2.2.0 — 2026-09-15

### Added
- Cursor support: `.cursor/mcp.json` documented alongside `.mcp.json`,
  and `mnemo setup` now prints that block too.
- `memory_get_latest(type)` tool — the chronological "newest by
  `created_at`" lookup that already backed the Claude Code
  `SessionStart` hook's checkpoint auto-load is now callable directly.
  Previously the only tool available for "what's the latest
  checkpoint" was `memory_search`, which ranks by semantic similarity
  and can return an older, more textually-relevant memory instead of
  the actual newest one.
- `/mnemo:mnemo-register` now offers to seed a project overview
  ("core memory") right after registering, from `CLAUDE.md`/
  `AGENTS.md`/`PROJECT.md`/`README.md` if one exists, or a short
  paragraph otherwise. `overview` added as a first-class memory type
  instead of overloading `architecture` for it.
- `mnemo graph --all` — explicit opt-in for graphing every project's
  memories together.

### Changed
- Plugin install quick start now recommends `--scope project` by
  default instead of the implicit `user` (global) scope, so installing
  the plugin doesn't silently attach it to every repo you open.
- `mnemo graph` with no `--project` now defaults to the current
  directory's registered project, matching `memory_add`/
  `memory_search`'s existing isolation — previously it defaulted to
  graphing every project together, which read as project data
  leaking when it wasn't.
- Codex's documented setup no longer pins `MNEMO_PROJECT` per
  `codex mcp add`. Codex genuinely resolves the project from the
  current working directory against the same shared registry Claude
  Code's plugin uses — this was never actually verified before and
  the docs claimed the opposite, recommending a per-project server or
  profile workaround that was never necessary.

### Fixed
- Qdrant's data now lives in a named Docker volume instead of a bind
  mount inside the plugin's own install directory. The old bind mount
  path (`~/.claude/plugins/cache/mnemo/mnemo/<version>/qdrant_storage`)
  is deleted on every plugin uninstall and replaced on every version
  update — silently destroying all stored memories in the process,
  while the still-running Qdrant container kept answering requests
  with an orphaned storage path, making the failure confusing to
  diagnose.

## 2.1.1 — 2026-09-07

### Fixed
- FastEmbed's eager construction at module import (blocking the MCP stdio
  handshake past the client's startup timeout) is now deferred universally,
  not just on Windows — matching the same lazy-init pattern already used
  for the Qdrant client. Guarded with a lock against the first two
  concurrent tool calls racing to construct the model twice.
- `mnemo setup`'s generated Windows commands no longer corrupt project
  names or paths containing `` ` ``, `$`, or `"` — the SessionStart hook
  command is now passed via PowerShell's `-EncodedCommand` (base64)
  instead of hand-escaped nested quoting, which also sidesteps `cmd.exe`
  metacharacters entirely. The printed Codex command now states it must
  be run from PowerShell, not `cmd.exe`.
- Windows CI job now has a 15-minute timeout, so a stalled model download
  fails the run instead of hanging silently.

## 2.1.0 — 2026-09-06

### Added
- Native Windows support: `scripts/backup.ps1`, `export_json.ps1`, and
  `daily_backup.ps1` as PowerShell twins of the existing bash scripts
  (same behavior, no shared code). Documented `schtasks` command as
  the `launchd`-plist equivalent for the daily schedule. WSL2 needs no
  code changes — it's Linux underneath, and is now called out in the
  README/docs as a supported path.

## 2.0.1 — 2026-09-05

### Fixed
- Qdrant client connection deferred to first actual tool use instead of at
  module import — a fresh install (Qdrant not started yet) used to crash
  the MCP server before it could even start, surfacing only as a generic
  connection failure with no indication why.
- `/mnemo:mnemo-register` no longer prints a Codex command unconditionally
  — only relevant if you actually use Codex, and Codex has no way to
  invoke this command in the first place.
- README.md and docs/INSTALL.md corrected: the register command's real
  invocable name is `/mnemo:mnemo-register` (plugin-namespaced), not
  `/mnemo-register`.

### Added
- The server now asks before updating the project overview document when
  it notices a relevant change, and periodically asks about saving a note
  — both opt-in, never automatic.

## 2.0.0 — 2026-09-03

### Changed
- **Breaking:** embeddings now run locally via `fastembed` (`nomic-embed-text-v1.5`, ONNX Runtime, CPU-only) instead of Ollama. No GPU, no background service, no separate app to install — `fastembed` installs like any other Python dependency. Existing memories remain valid Qdrant points but are no longer in the same embedding space as anything newly written; no automatic migration is performed.
- `mnemo import`'s chunk size widened from ~1500 to ~6000 tokens (6000→24000 chars), taking advantage of the new backend's 8192-token context window (vs. Ollama's configured 2048).

### Removed
- Ollama and `httpx` as dependencies.

## 1.2.0 — 2026-09-02

### Added
- Local folder-to-project registry (`~/.mnemo/projects.json`) and `memory_register_project` tool / `mnemo register --project X` CLI — lets a repo register itself without writing any file into that repo.
- `.mcp.json` and `hooks/hooks.json` now bundled directly in the plugin — installing it once makes the MCP server and the checkpoint/resume hook available in every session, everywhere. `MNEMO_PROJECT` no longer needs to be baked into either.
- `/mnemo-register <project>` replaces `/mnemo-setup` — same Qdrant/Ollama checks, but registers the folder instead of writing `.mcp.json` into it.

### Fixed
- `server.py` no longer resolves the project once at import time — it's now resolved per tool call, so the server always starts even in a brand-new, unregistered folder (previously it would crash before a registration tool could ever run there).

## 1.1.0 — 2026-09-02

### Added
- Claude Code plugin packaging (`.claude-plugin/plugin.json` + `marketplace.json`) — installable via `/plugin marketplace add pacheco20222/mnemo` then `/plugin install mnemo`, no cloning required for the Claude Code side.
- `/mnemo-setup <project>` command — starts Qdrant if it isn't running, checks for the `nomic-embed-text` model, and writes/merges this repo's `.mcp.json` and (optionally) the checkpoint/resume `SessionStart` hook. Replaces copy-pasting `mnemo setup`'s terminal output by hand.
- `mnemo setup` now also prints the `SessionStart` hook block (previously only documented manually in INSTALL.md, not printed).

## 1.0.0 — 2026-09-02

First packaged release. Everything below was built and proven across
five real repositories before this release was cut.

### Added
- Core memory: `memory_add`, `memory_search`, hard project isolation via `MNEMO_PROJECT`.
- `memory_search_global` — explicit cross-project search.
- `mnemo import` — bulk-load a file into a project's memory, with paragraph-aware chunking to stay under the embedding model's context window.
- Checkpoint/resume — `memory_add(type="checkpoint")` + automatic recall via a `SessionStart` hook.
- Named documents — `memory_set_document`/`memory_get_document`, replace-in-place by slug, with the project overview auto-loading every session.
- `mnemo graph` — a real embedding-similarity graph of your memories, rendered locally.
- `mnemo setup` — prints ready-to-paste Claude Code and Codex configuration with the real install path filled in.
- Scheduled backups (`launchd`) with retention, plus a flat JSON export.
