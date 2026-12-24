# chronicle-cli Implementation Plan

> **For agentic workers:** executed natively in one session (superpowers:executing-plans). Steps use checkbox syntax.

**Goal:** Give AI agents a short-output shell command for Chronicle memories.

**Architecture:** Logic inside the MCP tools moves to `application.py`, called by both `server.py` and the new `agent_cli.py`. Text formatting lives in `agent_format.py`. Setup installs a packaged skill.

**Tech Stack:** Python 3.12, argparse, SQLAlchemy, SQLite FTS5. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-12-22-chronicle-cli-design.md`

## Global Constraints

- A 5-result search prints at most 400 tokens (4 characters each).
- `agent_cli` never imports `server.py` or `fastmcp`.
- Keyword search never loads the model or opens Qdrant.
- MCP tool names, parameters and results do not change.
- Exit codes: 0 success, 1 failure or ID not found, 2 bad usage.
- Branch `GMO-cli`, stacked on `GMO`. Never `main`.

## Review Focus

- Piped text with accents or a BOM on Windows: saved exactly, without the BOM.
- `--project` with a typo on a write: refused, no new project created.
- Empty or missing stdin: an error, not an empty memory or a hang.
- An ID prefix containing `%` or `_`: matched literally.
- Saved text containing the end marker: cannot escape its block.

## Tasks

- [x] **1. Shared operations.** Create `src/chronicle/application.py` and `src/chronicle/saved_text.py`; modify `server.py`, `vault/tools.py`, `recall.py`, `services.py`, `core/service.py`, `core/repository.py`; test `tests/test_application.py`.
  Produces: `current_project`, `add_memory`, `edit_memory`, `search`, `search_all_projects`, `set_document`, `get_document`, `get_latest`, `find_memory`, `list_files`, `read_file`, `saved_text.quote`, `services.is_connection_failure`, `repository.query_words`.
  Proof: existing server tests pass unchanged; keyword search works with an index that raises.
- [x] **2. Commands and output.** Create `agent_cli.py`, `agent_format.py`, the `chronicle-cli` script entry; test `tests/test_agent_cli.py` covering every command, the constraints and the review focus.
- [x] **3. Agent setup.** Create `setup_agent_cli.py` and `agent_skill/SKILL.md`; add `chronicle setup AGENT --cli`; test `tests/test_setup_agent_cli.py`: skill installed, hook kept, MCP config unchanged, dry run writes nothing.
- [x] **4. Whole-project fit.** Wheel smoke test runs the installed command; Windows CI runs the new tests; README, INSTALL, ARCHITECTURE and CHANGELOG updated.
- [x] **5. Proof.** Full suite, CI on Linux, macOS and Windows, then tokens and time measured against MCP on a copy of real data.
