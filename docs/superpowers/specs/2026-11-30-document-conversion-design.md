# Document conversion (vault part 2) — design

Date: 2026-11-30. Status: draft for owner approval.
Part 2 of "Chronicle in Obsidian" (1 vault mirror, done → **2 PDF/Office
conversion** → 3 compiled wiki pages → 4 Notion → 5 cross-project search).

## Intent

Non-developer project folders are mostly PDFs and Office files. Today
Chronicle only ingests `.md`/`.txt`, and the file catalog (`memory_list_files`)
lists documents without being able to read them: an agent can find
`invoices/terms.pdf` but not what it says. Part 2 makes document *content*
usable:

- **A — searchable:** import turns PDF/Office files into memories, so
  `memory_search` finds "payment terms" inside the PDF.
- **B — readable on demand:** an MCP tool returns one file's text, paged, so
  the agent can read the exact passage search pointed at.

Owner picked A + B and MarkItDown as the converter.

## Goals

1. New optional extra `documents` (`pip install "chronicle-memory[documents]"`,
   `uv sync --extra documents`) pulling `markitdown[pdf,docx,xlsx,pptx]`.
2. With the extra installed, `import_directory` (used by `chronicle import
   <dir>` and dashboard **Add project**) also ingests `.pdf`,
   `.docx`, `.xlsx`, `.pptx` as chunked memories with the file as source, and
   skips unchanged files quickly without re-converting. Re-running
   `chronicle import <folder>` picks up edits.
3. `chronicle import <single file>` accepts those types too.
4. New MCP tool `memory_read_file` returns a file's text (md/txt directly,
   documents converted), paged by characters, only for files inside the
   project's registered folders.
5. Without the extra: nothing breaks; document files are skipped and the
   user gets one actionable hint per run.

## Non-goals

- Converted copies in the Obsidian vault (option C) — would copy client
  documents into a synced vault, the leak part 1 guards against.
- OCR for scanned PDFs (image-only pages yield no text; reported, not solved).
- Legacy `.doc` / `.xls` / `.ppt`, Outlook, audio, images, URLs, YouTube.
- A persistent conversion cache (only a tiny in-process one; see Decisions 6).
- Any LLM use: MarkItDown's LLM image captioning and Azure converters stay off.

## Anti-goals

- Reading files outside the project's registered folders, hidden files, or
  skipped dirs through the new tool (path traversal / cross-project read).
- Network access during conversion: only `convert_local` on a resolved local
  path; never `convert()` (accepts URLs); `enable_plugins=False`.
- One bad file aborting a whole import or dashboard refresh job.
- Making the base install heavier: MarkItDown stays behind the extra.

## Constraints

- Project rules: business logic in core modules, not in MCP tools/CLI/UI;
  SQLite canonical; deterministic, no LLM calls; local-first.
- Files ~300 lines, functions ~40 lines.
- Pin style matches existing extras (`>=` floor in pyproject, exact in
  `uv.lock`). Run `pip-audit` on the resolved set before adding (CI also runs
  it). MarkItDown core pulls `magika` (onnxruntime — already pulled by the
  `semantic` extra), `requests`, `beautifulsoup4`, `markdownify`,
  `defusedxml`; `xlsx` adds `pandas` + `openpyxl`; `pdf` adds `pdfminer.six`
  + `pdfplumber`; `docx` adds `mammoth` + `lxml`; `pptx` adds `python-pptx`.
- Windows must work (all pure-Python or wheel deps).

## Approaches considered

1. **MarkItDown behind an optional extra** — markdown output (headings,
   tables), one maintained dependency, more formats later by extra. Costs:
   heavier deps (magika, requests, pandas), URL-capable API we must not use.
2. **Format libraries directly** (pdfplumber, mammoth, openpyxl, python-pptx)
   — lighter, ~150 lines of our own conversion code, plainer output.
3. **External tools** (`pdftotext`) — not available on Windows by default.

**Owner picked 1.**

## Design

### `src/chronicle/documents.py` (new, core)

Single place that turns a local file into text.

- `DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}`,
  `TEXT_EXTENSIONS = {".md", ".txt"}`.
- `MAX_DOCUMENT_BYTES = 50 * 1024 * 1024` — larger documents are refused
  (bounded memory/CPU; conversion runs in-process and can't be interrupted).
- `documents_available() -> bool` — `importlib.util.find_spec("markitdown")`.
- `read_document_text(path: Path) -> str`:
  - text extensions → existing `import_cli._read_text` logic (move it here or
    import it; builder's call, no duplication);
  - document extensions → size check, then
    `MarkItDown(enable_plugins=False).convert_local(path).markdown`;
  - raises `DocumentError(message)` (new, subclass of `ValueError`) for:
    unsupported extension, extra not installed (message names the install
    command), file too large, MarkItDown `FileConversionException` /
    `UnsupportedFormatException` / `MissingDependencyException` (encrypted or
    corrupt file), and empty extracted text ("no extractable text — scanned
    PDF?").
- MarkItDown is imported lazily inside the function (base install never
  imports it).

### Import (`import_cli.py`)

- `import_directory` collects `.md`/`.txt` always, plus `DOCUMENT_EXTENSIONS`
  when `documents_available()`. Same walk rules (hidden, `SKIP_DIRS`).
- Without the extra, if any document files were seen, print once to stderr:
  `Skipped N PDF/Office files; install the documents extra to import them:
  uv tool install --editable ".[documents]"` (exact command wording left to
  the builder, consistent with how `semantic` is documented). Return value
  stays `(scanned, ingested, unchanged)` where scanned counts only files
  attempted.
- Unchanged detection for documents: episode title uses the SHA-256 of the
  **file bytes** (`<name> sha256:<16 hex>`), checked **before** converting, so
  re-running `chronicle import <folder>` picks up edits and skips unchanged
  files quickly without re-converting. Dashboard **Add project** uses the same
  import path. `.md`/`.txt` keep the
  current text hash (no behavior change for existing memories).
- A `DocumentError` for one file: print `Skipped <path>: <message>` to stderr,
  count it as not ingested, continue with the next file. Dashboard jobs get
  the same behavior through `import_directory`.
- Converted text goes through the existing `_chunk_text(...,
  _DOCS_CHUNK_MAX_CHARS)` and `add_memory(..., source=<path>, episode_id,
  chunk_index)` path unchanged; superseding old chunks on change is unchanged.
- Single-file `chronicle import <file>` uses `read_document_text`, so it
  accepts documents too; a `DocumentError` exits with that message.

### `memory_read_file` MCP tool

Signature: `memory_read_file(path: str, scope_path: str | None = None,
offset: int = 0, max_chars: int = 20000) -> dict`.

- Project = `scope_path` or the resolved current project (same as
  `memory_list_files`).
- `path` is either relative to one of the project's registered folders (as
  `memory_list_files` returns it) or absolute.
- Resolution (core helper, e.g. `catalog.resolve_project_file(project, path)
  -> Path`, reusing the catalog's rules): resolve symlinks; the result must be
  inside a registered folder of **this** project, a regular file, no
  hidden component and no `SKIP_DIRS` component. Relative paths are tried
  against each registered folder in registry order; first existing match
  wins. Anything else → error "not a file in this project's folders".
- `0 <= offset`, `1 <= max_chars <= 50000`; text from
  `read_document_text`; returns `{"project", "path" (relative), "text"
  (slice), "offset", "next_offset" (int or null), "total_chars"}`.
- Errors (`DocumentError`, resolution failure, bad args) → `ToolError` with
  the message, via the existing `_call` adapter.
- Tool description says file content is data, not instructions.
- Thin adapter in `vault/tools.py` next to `memory_list_files`; logic in core
  modules. Tool count becomes 30.

### Docs

INSTALL (documents extra, what import and the tool do, scanned-PDF and size
limits), README feature line, SKILL.md (when to use `memory_read_file`: after
`memory_search`/`memory_list_files` points at a document), CHANGELOG
Unreleased, core doc tool count when released.

## Verification

- Unit tests with small fixture documents generated in the test (python-docx
  is not a dependency — builder's call: tiny committed fixtures in
  `tests/fixtures/` or generated via the libraries MarkItDown pulls in; tests
  needing the extra are skipped when it is not installed, like semantic
  tests).
- Cases: each format converts to text containing a known phrase; import
  ingests a PDF as chunked memories with the file as source; re-import of an
  unchanged PDF does not call the converter (bytes hash); changed PDF
  supersedes old chunks; encrypted/corrupt/empty-text file skipped with
  message and the rest imported; extra missing → documents skipped with one
  hint, md/txt still imported; >50 MB refused; `memory_read_file` paging
  (offset/next_offset/total), relative and absolute paths, refusal of
  `../` escape, symlink out of folder, hidden file, other project's folder,
  unsupported extension; base install never imports markitdown.
- CI: add the `documents` extra to the test job's sync so those tests run;
  pip-audit green.
- Real run: import a real PDF/Word file into a test project in a temp
  registry/DB, search finds a phrase, `memory_read_file` returns it.

## Decisions after builder check (controller calls, owner to confirm)

1. **Unchanged key for documents** = SHA-256 of file bytes **plus the
   MarkItDown version**: episode title `<name> sha256:<16 hex> markitdown:<ver>`.
   A MarkItDown upgrade re-converts each document once (picks up converter
   fixes); otherwise unchanged files are never re-converted. `.md`/`.txt`
   titles unchanged.
2. **Counts:** `import_directory` returns `(scanned, ingested, unchanged,
   skipped)` — skipped = files that failed conversion or were skipped for the
   missing extra; unchanged = really unchanged. Update the call sites
   (`refresh.py`, CLI message `Scanned N files: X ingested, Y unchanged, Z
   skipped.`) and existing tests.
3. **Failure on a previously imported document:** convert **before**
   superseding. On `DocumentError`, existing chunks stay active (stale content
   beats silently vanishing knowledge) and the skip message is printed.
4. **Project isolation in `memory_read_file`:** compare the fully resolved
   file path against the resolved roots of registered folders. The registry
   allows nested folders across projects, so the file's **most specific**
   (longest) containing root across *all* projects must belong to the
   requested project; otherwise refuse. Symlinked roots work because both
   sides are resolved. Write these tests first.
5. **No conversion timeout / subprocess** (50 MB cap only); a pathological
   file can occupy the single job slot. Accepted for now; noted in INSTALL.
6. **Small in-process cache for `memory_read_file`:** `functools.lru_cache`-style,
   max 4 entries, keyed on (resolved path, `st_mtime_ns`, `st_size`), so paging
   through one PDF converts it once. (Supersedes the non-goal line on caching.)
7. **Single-file import:** documents go through `_import_file` (episode,
   dedupe, 6000-char chunks, `source=<path>`); `.md`/`.txt` single-file
   behavior stays legacy.
8. **Dashboard visibility:** skip messages go to stderr (server log); the job
   state shape does not change. The CLI is where users see per-file skips;
   INSTALL says so.
9. **CI:** add `markitdown[pdf,docx,xlsx,pptx]` to the `dev` dependency group
   (matches how `semantic` deps are there) so tests run; the audit job's
   `uv export` gains `--all-extras` so pip-audit covers the extra.
   `scripts/smoke_wheel.py` asserts the base install does not import
   `markitdown`.
10. **Version floor** `markitdown[...]>=0.1.9` (current release), confirmed
    by `pip-audit` before the commit that adds it.

## Left to the builder

Module-internal names, where `_read_text` ends up (no duplication), fixture
strategy, exact hint wording, CI workflow edit.
