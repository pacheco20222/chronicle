# Chronicle with GitHub Copilot

Chronicle works in GitHub Copilot CLI and in the GitHub Copilot app, which is
the same install (`copilot app` opens it). You get the same things as in
Claude Code:

- the `memory_*` MCP tools (save, search, checkpoints, documents, file reading)
- session-start recall: every new Copilot session starts with the project's
  latest checkpoint and overview already in context

This page covers setup, the PDF/Office document features, a test checklist,
and troubleshooting. General install steps are in [INSTALL.md](INSTALL.md).

## 1. Prerequisites

- GitHub Copilot CLI installed and signed in. See GitHub's install guide for
  your platform (macOS: `brew install copilot-cli`). Check with
  `copilot --version`.
- Chronicle installed: a clone with `uv tool install --editable .`, or the
  PyPI package. See [INSTALL.md § Install once](INSTALL.md#install-once).
- Optional, for PDF/Office files: the `documents` extra (section 3).

## 2. Connect Chronicle to Copilot

Pick **one** of these. Using both a global hook and a per-project hook in the
same repo makes recall run twice.

### Option A: plugin (one command, no clone needed)

```bash
copilot plugin marketplace add pacheco20222/chronicle
copilot plugin install chronicle@chronicle
```

This is the same plugin Claude Code uses; Copilot installs it unchanged
(MCP server, recall hook, and the `chronicle-memory` skill).

Plugin hooks only run in a **trusted folder**. The first time you start
`copilot` interactively in a repo it asks whether to trust it; say yes, or
recall stays silent there (the tools still work).

### Option B: global setup (every repo, from your clone or PyPI install)

```bash
chronicle setup --global --print   # preview, changes nothing
chronicle setup --global
```

Setup configures every client it finds. For Copilot it writes:

- `~/.copilot/mcp-config.json` — the `chronicle` MCP server
- `~/.copilot/hooks/chronicle-recall.json` — the recall hook (Chronicle owns
  this file; a re-run replaces it and keeps a `.bak`)

If `COPILOT_HOME` is set, both go under that folder instead. User-level hooks
run in any folder, trusted or not. Add `--no-hook` to skip the hook.

### Option C: one repo only

From inside the repo:

```bash
chronicle setup copilot --project NAME
```

This writes the same files as `chronicle setup claude-code`: `.mcp.json` and
the recall hook in `.claude/settings.json`. Copilot reads both, so one setup
serves Claude Code and Copilot in that repo. These files contain local paths
and a pinned project: keep them out of git (add them to `.gitignore`).
Repo hooks, like plugin hooks, need a trusted folder.

After any option: restart `copilot` (or run `/mcp` in a session) so it loads
the server.

### Which project does Copilot use?

The same rules as everywhere else: a pinned project, then the registry
(`~/.chronicle/projects.json`), then automatic registration of a git repo
under its folder name. A folder that is none of these gets no project: run
`chronicle register NAME` there (or ask Copilot to call
`memory_register_project`).

## 3. PDF and Office documents (new)

Install the `documents` extra so Chronicle can read `.pdf`, `.docx`, `.xlsx`
and `.pptx`. List every extra you use, because reinstalling replaces them:

```bash
# from your clone
uv tool install --editable ".[semantic,documents]" --force   # or ".[documents]"
# from PyPI
uv tool install "chronicle-memory[semantic,documents]" --force
```

Then:

- **Make documents searchable:**
  `chronicle import /path/to/folder --project NAME --type note`, or **Add
  project** in the dashboard. Each document becomes chunked memories with the
  file as source. Re-running the import picks up edited files and skips
  unchanged ones without converting them again. The summary line reads
  `Scanned N files: X ingested, Y unchanged, Z skipped.`; each skipped file is
  explained on stderr (encrypted, corrupt, too large, or no text).
- **Read a document on demand:** in Copilot, ask for it — the agent calls
  `memory_read_file`, which returns the file's text in pages (`offset`,
  `max_chars`, `next_offset`). It reads only files inside the project's
  registered folders. `memory_list_files` finds files by name first.

Typical flow: "what do our contracts say about late fees?" → `memory_search`
finds the chunk from `contracts/terms.pdf` → `memory_read_file` reads the
surrounding pages.

Limits: 50 MB per document; scanned (image-only) PDFs have no text (no OCR);
no LLM is involved; legacy `.doc/.xls/.ppt` are not supported.

## 4. Test checklist

Run these in a registered repo (for example a work repo with a saved
checkpoint).

1. **Tools load.** Start `copilot`, run `/mcp`: a `chronicle` server with
   `memory_*` tools is listed.
2. **Recall works.** In a new session ask: "What is the latest checkpoint in
   your context?" without letting it call tools. It should quote the start of
   your newest checkpoint. Non-interactive check:
   ```bash
   copilot -p "Without calling tools, quote the first line after 'LATEST CHECKPOINT' in your context, or reply NONE."
   ```
   (Plugin or repo hooks: add `--trust-folder` for a one-off run in an
   untrusted folder.)
3. **Saving works.** "Checkpoint this" → a `memory_add` call with
   `type=checkpoint`; a new session recalls it.
4. **Documents.** Import a folder with a PDF and a Word file (section 3), ask
   about a phrase from the PDF, then ask Copilot to read the next page of it.
5. **App.** `copilot app` and repeat step 2 there.

Verified so far: macOS (CLI 1.0.117), global setup and plugin. Not yet tried
on real Linux or Windows machines — please report what you see there.

## 5. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Tools work but no checkpoint at session start | Plugin/repo hook in an untrusted folder: trust it (or use the global setup, whose hook runs anywhere). Also check the folder resolves to a project (`chronicle register NAME`). |
| Checkpoint appears twice | Global hook plus a repo `.claude/settings.json` hook. Keep one. |
| `chronicle` server missing in `/mcp` | Restart Copilot after setup. A repo `.mcp.json` overrides the user entry of the same name. |
| Setup said `skipped: GitHub Copilot not found` | Neither `copilot` on PATH nor `~/.copilot` (or `$COPILOT_HOME`) exists. Run Copilot once, then re-run setup. |
| `Skipped <file>: ... documents extra` | Install the `documents` extra (section 3). |
| `Skipped <file>: ... no extractable text` | Scanned PDF; Chronicle has no OCR. |
| Windows: no recall | The global hook runs `chronicle-recall` through PowerShell. Run `chronicle setup --global --print` to see the command, and try it in PowerShell. Please report the result — Windows is untested with Copilot. |

How it works, briefly: Copilot runs hooks with `COPILOT_HOOK_DIR` set and
passes the session folder as JSON on stdin; `chronicle-recall` uses that
folder to find the project and answers with `{"additionalContext": ...}`.
Under Claude Code the same command prints plain text as before. Details:
[the design doc](superpowers/specs/2026-11-29-copilot-cli-support-design.md).
