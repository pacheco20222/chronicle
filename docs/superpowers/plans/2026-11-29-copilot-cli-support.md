# GitHub Copilot CLI Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Chronicle works in GitHub Copilot CLI / app like it does in Claude Code: MCP tools plus session-start recall, via the existing plugin, `chronicle setup --global`, and `chronicle setup copilot --project NAME`.

**Architecture:** Recall learns the session folder from the hook's stdin `cwd` and prints Copilot's JSON shape when a Copilot hook runs it; everything else reuses existing setup code. Global setup adds a Copilot branch (user `mcp-config.json` + a Chronicle-owned user hook file); per-project setup reuses the claude-code files, which Copilot reads.

**Tech Stack:** Python 3, argparse, pytest, existing `setup_cli` / `setup_global` helpers.

**Spec:** `docs/superpowers/specs/2026-11-29-copilot-cli-support-design.md` (read "Spike findings" and "Design (revised after spike)"; the earlier `.github/plugin/` and `--format` ideas are dropped).

## Global Constraints

- Claude Code behavior unchanged: without a Copilot hook environment, recall prints exactly today's plain text.
- Copilot detection = `COPILOT_HOOK_DIR` present in the environment (set only for hook processes; `COPILOT_CLI` is also inherited by commands Copilot's shell tool runs, e.g. a nested `claude`, so it is not used).
- Copilot output: exactly one JSON document on stdout, `{"additionalContext": "<text>"}`, or `{}` when there is no text. Nothing else on stdout.
- Recall always fails open: exit 0, never a traceback on stdout.
- Stdin is untrusted: read at most 1 MiB, `json.loads`, use only a top-level string `cwd`, accept it only if `Path(cwd).is_absolute()` and `.is_dir()`; never pass it to a shell. If stdin is a TTY, unreadable, empty or invalid, use `Path.cwd()`.
- Copilot home = `$COPILOT_HOME` if set and non-empty, else `Path.home() / ".copilot"`.
- Chronicle's Copilot hook file name: `chronicle-recall.json`; content `{"version": 1, "hooks": {"sessionStart": [{"type": "command", "command": <cmd>, "timeoutSec": 10}]}}`.
- No version bump, no new plugin manifests, never `git add -A` (owner's `scope_project.md`, `.mcp.json`, `GraphScene.tsx` must stay out of commits).
- Files ~300 lines max; `setup_cli.py` is already 339 — add at most a few lines there.

## Review Focus

1. Recall run by hand in a terminal (stdin is a TTY) must not hang waiting for input — owned by Task 1 (`test_recall_ignores_tty_stdin`).
2. Claude Code launched from inside a Copilot shell inherits `COPILOT_CLI=1`; its recall must still print plain text — Task 1 (`test_recall_plain_text_when_only_copilot_cli_set`).
3. Stdin `cwd` pointing at a different registered repo than the process cwd: stdin wins (that is the session folder) — Task 1 (`test_recall_prefers_stdin_cwd`).
4. Hostile stdin (`cwd` relative, a file, non-string, huge, non-object JSON) falls back to process cwd without error — Task 1 (`test_recall_rejects_bad_stdin_cwd`, parametrized).
5. Existing user `mcp-config.json` with other servers / a `chronicle` entry pinned to a project: other servers kept, pinned entry skipped with guidance — Task 2 (`test_global_copilot_keeps_other_servers`, `test_global_copilot_skips_pinned_entry`).

---

## Setup (orchestrator, before Task 1)

- Create worktree `.worktrees/copilot-cli` on new branch `feat/copilot-cli` from `main` (cac34d2); confirm `.worktrees/` is ignored (add to `.gitignore` in Task 3 if not).
- Copy the spec and this plan from the main checkout into the worktree and commit them there:
  `git add docs/superpowers/specs/2026-11-29-copilot-cli-support-design.md docs/superpowers/plans/2026-11-29-copilot-cli-support.md && git commit -m "docs: Copilot CLI support design and plan"`.
- Then delete the untracked copies from the main checkout so they are not duplicated.
- `uv sync --all-extras` in the worktree; baseline `uv run pytest -q` must pass.

### Task 1: Recall reads stdin `cwd` and speaks Copilot's format

**Files:**
- Modify: `src/chronicle/recall.py` (`main`, plus two new helpers)
- Test: `tests/test_recall.py`

**Interfaces:**
- Produces: `recall.session_folder(stdin: TextIO) -> Path` and `recall.main() -> None` (unchanged signature). Hook commands stay `chronicle-recall` with no flags, so Task 2 and the plugin's `hooks/hooks.json` need no change.

- [ ] **Step 1: Write the failing tests** (use the existing `git_repo` helper, `registry`, `service` fixture; feed stdin with `monkeypatch.setattr("sys.stdin", io.StringIO(...))`)

```python
def test_recall_prefers_stdin_cwd(tmp_path, monkeypatch, capsys, service):
    session = git_repo(tmp_path / "dolphin"); registry.register(session, "dolphin")
    other = git_repo(tmp_path / "whale"); registry.register(other, "whale")
    service.add_memory([0.1] * 768, "dolphin checkpoint", "dolphin", "checkpoint")
    monkeypatch.delenv("CHRONICLE_PROJECT", raising=False)
    monkeypatch.chdir(other)
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"cwd": str(session)})))
    recall.main()
    assert "dolphin checkpoint" in capsys.readouterr().out

@pytest.mark.parametrize("payload", ['{"cwd": "relative/dir"}', '{"cwd": 5}', '[1]', 'not json', '', '{"cwd": "<FILE>"}'])
def test_recall_rejects_bad_stdin_cwd(payload, tmp_path, monkeypatch, capsys, service):
    # process cwd = registered repo with a checkpoint; bad stdin -> still that repo's checkpoint
    # "<FILE>" is replaced with the path of an existing regular file
    ...
    assert "dolphin checkpoint" in capsys.readouterr().out

def test_recall_ignores_tty_stdin(...):
    # stdin object whose isatty() returns True and whose read() calls pytest.fail
    ...

def test_recall_prints_copilot_json_in_copilot_hook(...):
    # COPILOT_HOOK_DIR set; checkpoint + overview saved
    out = capsys.readouterr().out
    payload = json.loads(out)               # exactly one JSON document
    assert set(payload) == {"additionalContext"}
    assert payload["additionalContext"].index("saved checkpoint") < payload["additionalContext"].index("saved overview")
    assert "<<<CHRONICLE-SAVED-DATA" in payload["additionalContext"]

def test_recall_prints_empty_object_in_copilot_hook_when_nothing_saved(...):
    assert json.loads(capsys.readouterr().out) == {}

def test_recall_prints_empty_object_in_copilot_hook_when_resolution_fails(...):
    # cwd = a non-git, unregistered folder; COPILOT_HOOK_DIR set
    assert json.loads(capsys.readouterr().out) == {}

def test_recall_plain_text_when_only_copilot_cli_set(...):
    # COPILOT_CLI=1, no COPILOT_HOOK_DIR -> today's plain text, not JSON
    assert out.startswith("[Chronicle] LATEST CHECKPOINT")
```

Existing tests call `recall.main()` under pytest's stdin; they must keep passing unchanged (pytest's stdin raises on read — treat as "unreadable").

- [ ] **Step 2: Run** `uv run pytest tests/test_recall.py -q` — expected: new tests FAIL, old ones PASS.

- [ ] **Step 3: Implement in `src/chronicle/recall.py`**
  - `session_folder(stdin) -> Path`: rules from Global Constraints (TTY check first, `read(1024 * 1024)` inside `try/except (OSError, ValueError)`), returns `Path.cwd()` on any rejection.
  - `main()`: collect the lines it prints today into a list instead of printing directly; resolve from `session_folder(sys.stdin)`; at the end, if `"COPILOT_HOOK_DIR" in os.environ`, print `json.dumps({"additionalContext": "\n".join(lines)} if lines else {})`, else print each line as today. Resolution failure path prints `{}` under Copilot, nothing otherwise.

- [ ] **Step 4: Run** `uv run pytest tests/test_recall.py -q` — expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/chronicle/recall.py tests/test_recall.py
git commit -m "feat: recall reads the hook's session folder and speaks Copilot's hook format"
```

### Task 2: `chronicle setup` for Copilot (global + per-project)

**Files:**
- Create: `src/chronicle/setup_copilot.py`
- Modify: `src/chronicle/setup_global.py` (Copilot branch after Codex), `src/chronicle/setup_cli.py` (`AGENTS`, `_setup_agent`, `--no-hook` help, printed-options block)
- Test: `tests/test_setup_copilot.py` (new), `tests/test_setup_global.py`, `tests/test_setup_cli.py`

**Interfaces:**
- Consumes: `setup_cli._recall_hook_command(project, install_dir) -> str`, `setup_cli._write_json_atomic`, `setup_cli._backup`, `setup_global._merge_global_server(path, entry, dry_run) -> str`.
- Produces (`setup_copilot.py`):
  - `copilot_home() -> Path`
  - `copilot_installed() -> bool` — `shutil.which("copilot")` (via `setup_cli.shutil`, so existing test monkeypatching applies) or `copilot_home().is_dir()`
  - `write_hook_file(path: Path, command: str, dry_run: bool) -> str` — writes the Global Constraints JSON atomically, `.bak` when replacing, creates parent dir; dry run returns `"Would write {path}:\n{json}"`; success returns `"Set the session-start recall hook in {path}."`

- [ ] **Step 1: Write the failing tests**
  - `tests/test_setup_global.py`: add `monkeypatch.delenv("COPILOT_HOME", raising=False)` to the `isolated_apps` fixture. New tests:
    - `test_global_configures_copilot_when_home_exists`: create `home/.copilot`; run `setup_global(False, True)`; assert `home/.copilot/mcp-config.json` `["mcpServers"]["chronicle"]` equals the Cursor entry, and `home/.copilot/hooks/chronicle-recall.json` == `{"version": 1, "hooks": {"sessionStart": [{"type": "command", "command": _recall_hook_command(None, install_dir), "timeoutSec": 10}]}}`.
    - `test_global_copilot_honors_copilot_home`: `COPILOT_HOME=tmp/elsewhere` (existing dir) -> files land there, nothing under `home/.copilot`.
    - `test_global_copilot_no_hook`: `hook=False` -> `mcp-config.json` written, no `hooks/` dir.
    - `test_global_copilot_print_changes_nothing`: `dry_run=True` -> no files created; output contains `chronicle-recall.json`.
    - `test_global_copilot_keeps_other_servers`: pre-existing `mcp-config.json` with server `"other"` -> still present after.
    - `test_global_copilot_skips_pinned_entry`: existing `chronicle` entry with `env.CHRONICLE_PROJECT` -> unchanged, output line starts `Skipped`.
    - `test_global_skips_copilot_when_absent`: no `.copilot`, no binary -> `"skipped: GitHub Copilot not found"` in lines, no files.
    - Existing `test_claude_code_uses_user_scope_and_user_hook` call list stays as is (Copilot setup runs no subprocess).
  - `tests/test_setup_copilot.py`: `test_hook_file_replaced_with_backup` (second write keeps `.bak` with the old content), `test_copilot_home_ignores_empty_env` (`COPILOT_HOME=""` -> `~/.copilot`).
  - `tests/test_setup_cli.py`: `test_copilot_agent_writes_claude_code_project_files` — `main(["copilot", "--project", "dolphin"])` in tmp cwd writes `.mcp.json` (`chronicle` entry with `env.CHRONICLE_PROJECT == "dolphin"`) and `.claude/settings.json` SessionStart recall hook, prints a line containing `Copilot reads`; `--no-hook` variant writes no settings; `test_setup_prints_copilot_block` — no-agent output contains `chronicle setup copilot --project`.

- [ ] **Step 2: Run** `uv run pytest tests/test_setup_global.py tests/test_setup_cli.py tests/test_setup_copilot.py -q` — expected: new tests FAIL.

- [ ] **Step 3: Implement**
  - `setup_copilot.py` with the three functions above (module docstring: "GitHub Copilot CLI/app setup helpers").
  - `setup_global.setup_global`: after the Codex block, if `copilot_installed()`: append `_merge_global_server(copilot_home() / "mcp-config.json", entry, dry_run)` and, when `hook`, `write_hook_file(copilot_home() / "hooks" / "chronicle-recall.json", setup_cli._recall_hook_command(None, install_dir), dry_run)`; else append `"skipped: GitHub Copilot not found"`. Compute the hook command independently of `claude` being installed.
  - `setup_cli`: `AGENTS` gains `"copilot"`; in `_setup_agent`, treat `copilot` like `claude-code` (same `.mcp.json` + hook) and, after writing, print `"GitHub Copilot reads these Claude Code project files (.mcp.json, .claude/settings.json), so one setup serves both."`; `--no-hook` help -> `"claude-code/copilot: skip the session-start recall hook"`; printed-options block gains one short paragraph: Copilot reads the same `.mcp.json` and `.claude/settings.json`, or run `chronicle setup copilot --project NAME` / `chronicle setup --global`.

- [ ] **Step 4: Run** the three test files, then `uv run pytest -q` — expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add src/chronicle/setup_copilot.py src/chronicle/setup_global.py src/chronicle/setup_cli.py tests/test_setup_copilot.py tests/test_setup_global.py tests/test_setup_cli.py
git commit -m "feat: chronicle setup configures GitHub Copilot CLI"
```

### Task 3: Docs

**Files:**
- Modify: `docs/INSTALL.md`, `README.md` (line 3 client list + install section), `CHANGELOG.md` ("Unreleased" -> new `### Added` entry), `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (descriptions name GitHub Copilot; versions untouched), `.gitignore` only if `.worktrees/` is missing.

- [ ] **Step 1:** INSTALL.md: new section "GitHub Copilot CLI and app" after the Codex material, covering exactly: (a) plugin — `copilot plugin marketplace add pacheco20222/chronicle` then `copilot plugin install chronicle@chronicle`; recall needs the folder trusted (Copilot asks on first interactive use); (b) `chronicle setup --global` writes `~/.copilot/mcp-config.json` and `~/.copilot/hooks/chronicle-recall.json` (`$COPILOT_HOME` respected); (c) `chronicle setup copilot --project NAME` = the Claude Code project files, which Copilot reads; (d) restart Copilot or run `/mcp` after setup; (e) the GitHub Copilot app uses the same install (`copilot app`). Add `copilot` to the agent list where `chronicle setup claude-code|cursor|codex` is documented.
- [ ] **Step 2:** README + CHANGELOG + plugin descriptions as listed.
- [ ] **Step 3:** `uv run pytest -q` (docs-only, sanity) and `python -m json.tool` on both plugin JSON files — expected: pass / valid.
- [ ] **Step 4: Commit**

```bash
git add docs/INSTALL.md README.md CHANGELOG.md .claude-plugin/plugin.json .claude-plugin/marketplace.json
git commit -m "docs: GitHub Copilot CLI and app setup"
```

### Task 4: Real-machine verification (orchestrator, not a subagent)

- [ ] Back up `~/.copilot` and `~/.chronicle/projects.json` to the scratchpad.
- [ ] Global: from the worktree's `.venv`, run `chronicle setup --global --print`, check the Copilot lines; then for real, but only the Copilot part matters — restore `~/.claude.json`/Cursor/Desktop/Codex edits afterwards from their `.bak` or skip by running the Copilot helpers directly (`uv run python -c` calling `setup_copilot.write_hook_file` + `_merge_global_server`) to avoid touching other apps. Start `copilot --trust-folder -p "…list text starting with [Chronicle]…"` in the main checkout (registered `chronicle`): expect the latest checkpoint text and `memory_*` tools.
- [ ] Plugin: remove the global Copilot files; `copilot plugin marketplace add <worktree>`; `copilot plugin install chronicle@chronicle`; same prompt in a registered repo -> checkpoint in context, tools present. Note: the repo's own `.mcp.json` overrides plugin MCP inside this repo — run the plugin check in another registered repo.
- [ ] Claude Code regression: `echo '{"cwd": "<main checkout>"}' | .venv/bin/chronicle-recall` prints plain text.
- [ ] Restore `~/.copilot`, registry; uninstall plugin + marketplace; `cmp` registry with backup.
- [ ] Final: `uv run pytest -q`, push branch only with owner approval; Windows/Ubuntu CI run on the PR.
